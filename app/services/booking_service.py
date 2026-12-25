"""Booking lifecycle service with transactional overlap re-check and strict transitions."""

from __future__ import annotations

import threading
from datetime import date

from sqlalchemy import select, text
from sqlalchemy.orm import Session, joinedload

from app.models.booking import ALLOWED_STATUS_TRANSITIONS, Booking, BookingStatus
from app.models.booking_event import BookingEvent
from app.models.listing import Listing
from app.models.user import User
from app.services.availability_service import (
    DateValidationError,
    calculate_rental_price,
    find_conflicting_confirmed_bookings,
    validate_date_range,
)

# Process-level guard to complement DB locking on SQLite during concurrent approval tests.
_APPROVAL_LOCK = threading.Lock()


class BookingRuleError(Exception):
    """Domain rule violation raised during booking creation or state transitions."""

    def __init__(self, message: str, field_errors: dict[str, str] | None = None):
        super().__init__(message)
        self.message = message
        self.field_errors = field_errors or {}


def _record_event(db: Session, booking: Booking, event_type: str, actor_id: int | None, notes: str | None = None) -> None:
    event = BookingEvent(
        booking_id=booking.id,
        event_type=event_type,
        changed_by=actor_id,
        notes=(notes.strip()[:500] if notes and notes.strip() else None),
    )
    db.add(event)


def create_booking_request(
    db: Session,
    *,
    listing: Listing,
    renter: User,
    start_date: date | None,
    end_date: date | None,
    renter_notes: str = "",
) -> Booking:
    """Create a pending booking request after validating ownership, status, dates, and confirmed conflicts."""
    if not listing.is_available_for_booking:
        raise BookingRuleError("This listing is currently not available for booking.")

    if listing.owner_id == renter.id:
        raise BookingRuleError("You cannot rent your own listing.")

    try:
        valid_start, valid_end = validate_date_range(start_date, end_date)
    except DateValidationError as exc:
        raise BookingRuleError(exc.message, exc.field_errors) from exc

    # Block immediately if dates collide with an already confirmed booking (approved / handed_over).
    # Competing pending requests are ALLOWED per spec rule #3 and re-checked at approval time.
    confirmed_conflicts = find_conflicting_confirmed_bookings(db, listing.id, valid_start, valid_end)
    if confirmed_conflicts:
        conflict = confirmed_conflicts[0]
        raise BookingRuleError(
            f"The item is already booked from {conflict.start_date.strftime('%d %b %Y')} "
            f"to {conflict.end_date.strftime('%d %b %Y')}. Please choose different dates.",
            {"start_date": "Selected dates overlap an existing confirmed booking."},
        )

    calc = calculate_rental_price(listing, valid_start, valid_end)

    booking = Booking(
        listing_id=listing.id,
        renter_id=renter.id,
        start_date=calc.start_date,
        end_date=calc.end_date,
        rental_duration=calc.duration_days,
        unit_rate_snapshot=calc.unit_rate,
        total_price=calc.total_price,
        status=BookingStatus.PENDING.value,
        renter_notes=(renter_notes.strip()[:500] if renter_notes and renter_notes.strip() else None),
    )
    db.add(booking)
    db.flush()
    _record_event(
        db,
        booking,
        "requested",
        renter.id,
        f"Requested for {calc.duration_days} day(s) at estimated total ₹{calc.total_price:,.2f}.",
    )
    db.commit()
    db.refresh(booking)
    return booking


def _ensure_transition_allowed(booking: Booking, target_status: BookingStatus) -> None:
    allowed = ALLOWED_STATUS_TRANSITIONS.get(booking.status, ())
    if target_status.value not in allowed:
        raise BookingRuleError(
            f"Invalid status transition: cannot move a '{booking.status_label}' booking to '{target_status.value.replace('_', ' ').title()}'."
        )


def approve_booking(db: Session, booking_id: int, owner: User, owner_notes: str = "") -> Booking:
    """Atomically re-check availability and approve a pending booking inside a safe transaction."""
    with _APPROVAL_LOCK:
        # Close any prior read transaction so we can open a fresh serialized write transaction.
        db.commit()
        is_sqlite = db.bind is not None and db.bind.dialect.name == "sqlite"
        if is_sqlite:
            db.execute(text("BEGIN IMMEDIATE"))

        try:
            booking = db.scalar(
                select(Booking)
                .options(joinedload(Booking.listing))
                .where(Booking.id == booking_id)
            )
            if booking is None:
                raise BookingRuleError("Booking request not found.")

            # Lock parent listing row on PostgreSQL/MySQL to serialize concurrent approvals.
            if not is_sqlite:
                db.scalar(select(Listing).where(Listing.id == booking.listing_id).with_for_update())

            if booking.listing.owner_id != owner.id:
                raise BookingRuleError("You are not authorized to approve this booking.")

            if booking.renter_id == owner.id:
                raise BookingRuleError("Owners cannot approve bookings on their own products for themselves.")

            _ensure_transition_allowed(booking, BookingStatus.APPROVED)

            if not booking.listing.is_available_for_booking:
                raise BookingRuleError("Cannot approve a booking for an inactive or moderated listing.")

            # Mandatory availability re-check before committing approval.
            conflicts = find_conflicting_confirmed_bookings(
                db,
                booking.listing_id,
                booking.start_date,
                booking.end_date,
                exclude_booking_id=booking.id,
            )
            if conflicts:
                conflict = conflicts[0]
                raise BookingRuleError(
                    f"Cannot approve: dates overlap with confirmed booking #{conflict.id} "
                    f"({conflict.start_date.strftime('%d %b %Y')} – {conflict.end_date.strftime('%d %b %Y')})."
                )

            booking.status = BookingStatus.APPROVED.value
            if owner_notes.strip():
                booking.owner_notes = owner_notes.strip()[:500]
            db.add(booking)
            _record_event(
                db,
                booking,
                BookingStatus.APPROVED.value,
                owner.id,
                owner_notes or "Availability verified and booking approved.",
            )
            db.commit()
            db.refresh(booking)
            return booking
        except Exception:
            db.rollback()
            raise


def reject_booking(db: Session, booking: Booking, owner: User, owner_notes: str = "") -> Booking:
    """Reject a pending booking request."""
    if booking.listing.owner_id != owner.id:
        raise BookingRuleError("You are not authorized to reject this booking.")
    _ensure_transition_allowed(booking, BookingStatus.REJECTED)

    booking.status = BookingStatus.REJECTED.value
    if owner_notes.strip():
        booking.owner_notes = owner_notes.strip()[:500]
    db.add(booking)
    _record_event(
        db,
        booking,
        BookingStatus.REJECTED.value,
        owner.id,
        owner_notes or "Request declined by owner.",
    )
    db.commit()
    db.refresh(booking)
    return booking


def handover_booking(db: Session, booking: Booking, owner: User, notes: str = "") -> Booking:
    """Record handover of an approved rental item."""
    if booking.listing.owner_id != owner.id:
        raise BookingRuleError("You are not authorized to update handover status for this booking.")
    _ensure_transition_allowed(booking, BookingStatus.HANDED_OVER)

    booking.status = BookingStatus.HANDED_OVER.value
    if notes.strip():
        booking.owner_notes = notes.strip()[:500]
    db.add(booking)
    _record_event(
        db,
        booking,
        BookingStatus.HANDED_OVER.value,
        owner.id,
        notes or "Item handed over to renter.",
    )
    db.commit()
    db.refresh(booking)
    return booking


def return_booking(db: Session, booking: Booking, owner: User, notes: str = "") -> Booking:
    """Record return of a handed-over rental item and close the rental."""
    if booking.listing.owner_id != owner.id:
        raise BookingRuleError("You are not authorized to record return for this booking.")
    _ensure_transition_allowed(booking, BookingStatus.RETURNED)

    booking.status = BookingStatus.RETURNED.value
    if notes.strip():
        booking.owner_notes = notes.strip()[:500]
    db.add(booking)
    _record_event(
        db,
        booking,
        BookingStatus.RETURNED.value,
        owner.id,
        notes or "Item returned by renter and rental completed.",
    )
    db.commit()
    db.refresh(booking)
    return booking


def get_booking_with_details(db: Session, booking_id: int) -> Booking | None:
    stmt = (
        select(Booking)
        .options(
            joinedload(Booking.listing).joinedload(Listing.owner).joinedload(User.owner_profile),
            joinedload(Booking.renter).joinedload(User.renter_profile),
            joinedload(Booking.events).joinedload(BookingEvent.actor),
        )
        .where(Booking.id == booking_id)
    )
    return db.scalar(stmt)


def get_owner_bookings(db: Session, owner_id: int, status_filter: str = "") -> list[Booking]:
    stmt = (
        select(Booking)
        .join(Listing, Booking.listing_id == Listing.id)
        .options(joinedload(Booking.listing), joinedload(Booking.renter))
        .where(Listing.owner_id == owner_id)
    )
    valid_statuses = {s.value for s in BookingStatus}
    if status_filter in valid_statuses:
        stmt = stmt.where(Booking.status == status_filter)
    stmt = stmt.order_by(Booking.requested_at.desc(), Booking.id.desc())
    return list(db.scalars(stmt).all())


def get_owner_booking_counts(db: Session, owner_id: int) -> dict[str, int]:
    rows = get_owner_bookings(db, owner_id)
    counts = {
        "all": len(rows),
        "pending": 0,
        "approved": 0,
        "handed_over": 0,
        "returned": 0,
        "rejected": 0,
    }
    for b in rows:
        if b.status in counts:
            counts[b.status] += 1
    return counts


def get_renter_bookings(db: Session, renter_id: int, status_filter: str = "") -> list[Booking]:
    stmt = (
        select(Booking)
        .options(joinedload(Booking.listing).joinedload(Listing.owner))
        .where(Booking.renter_id == renter_id)
    )
    valid_statuses = {s.value for s in BookingStatus}
    if status_filter in valid_statuses:
        stmt = stmt.where(Booking.status == status_filter)
    stmt = stmt.order_by(Booking.requested_at.desc(), Booking.id.desc())
    return list(db.scalars(stmt).all())


def get_renter_booking_counts(db: Session, renter_id: int) -> dict[str, int]:
    rows = get_renter_bookings(db, renter_id)
    counts = {
        "all": len(rows),
        "pending": 0,
        "approved": 0,
        "handed_over": 0,
        "returned": 0,
        "rejected": 0,
    }
    for b in rows:
        if b.status in counts:
            counts[b.status] += 1
    return counts


def get_renter_bookings_for_listing(db: Session, renter_id: int, listing_id: int) -> list[Booking]:
    stmt = (
        select(Booking)
        .where(Booking.renter_id == renter_id, Booking.listing_id == listing_id)
        .order_by(Booking.requested_at.desc(), Booking.id.desc())
    )
    return list(db.scalars(stmt).all())
