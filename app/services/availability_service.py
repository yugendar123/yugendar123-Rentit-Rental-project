"""Availability, date validation, overlap detection, and server-side price calculation.

Policy: **Exclusive End-Date Policy**
- A booking from `start_date` to `end_date` reserves nights/days `[start_date, end_date)`.
- Two bookings overlap iff `existing.start_date < requested.end_date` AND `existing.end_date > requested.start_date`.
- Rental duration = `(end_date - start_date).days` (minimum 1 day).
- Only confirmed blocking bookings (`approved`, `handed_over`) prevent overlap.
- `pending`, `rejected`, and `returned` bookings do NOT block confirmed dates.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.models.booking import BLOCKING_BOOKING_STATUSES, Booking, BookingStatus
from app.models.listing import Listing


class DateValidationError(Exception):
    """Raised when requested start/end dates violate booking rules."""

    def __init__(self, message: str, field_errors: dict[str, str] | None = None):
        super().__init__(message)
        self.message = message
        self.field_errors = field_errors or {}


@dataclass(frozen=True)
class PriceCalculation:
    start_date: date
    end_date: date
    duration_days: int
    billable_units: Decimal
    unit_rate: Decimal
    rate_unit: str
    total_price: Decimal


def validate_date_range(start_date: date | None, end_date: date | None, *, allow_past: bool = False) -> tuple[date, date]:
    """Validate that both dates exist, end follows start, and range respects policy."""
    errors: dict[str, str] = {}
    if start_date is None:
        errors["start_date"] = "Please select a start date."
    if end_date is None:
        errors["end_date"] = "Please select an end date."
    if errors:
        raise DateValidationError("Please provide both start and end dates.", errors)

    assert start_date is not None and end_date is not None
    today = date.today()
    if not allow_past and start_date < today:
        errors["start_date"] = "Start date cannot be in the past."
    if end_date <= start_date:
        errors["end_date"] = "End date must be after the start date."
    if (end_date - start_date).days > 180:
        errors["end_date"] = "Maximum booking duration is 180 days."

    if errors:
        primary = next(iter(errors.values()))
        raise DateValidationError(primary, errors)
    return start_date, end_date


def calculate_rental_price(listing: Listing, start_date: date, end_date: date) -> PriceCalculation:
    """Calculate rental duration and authoritative total price strictly on the server."""
    duration_days = (end_date - start_date).days
    if duration_days < 1:
        raise DateValidationError("End date must be after the start date.", {"end_date": "End date must be after the start date."})

    unit_rate = Decimal(str(listing.rental_rate)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    if listing.rate_unit == "week":
        # Prorate daily equivalents cleanly for weekly-rate listings: ceil/exact?
        # Keep exact proportional rate rounded to 2 decimal places for transparent billing.
        billable_units = (Decimal(duration_days) / Decimal(7)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        total_price = (unit_rate * Decimal(duration_days) / Decimal(7)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
    else:
        billable_units = Decimal(duration_days)
        total_price = (unit_rate * Decimal(duration_days)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

    return PriceCalculation(
        start_date=start_date,
        end_date=end_date,
        duration_days=duration_days,
        billable_units=billable_units,
        unit_rate=unit_rate,
        rate_unit=listing.rate_unit,
        total_price=total_price,
    )


def find_conflicting_confirmed_bookings(
    db: Session,
    listing_id: int,
    start_date: date,
    end_date: date,
    *,
    exclude_booking_id: int | None = None,
) -> list[Booking]:
    """Return confirmed (approved or handed_over) bookings overlapping [start_date, end_date)."""
    conditions = [
        Booking.listing_id == listing_id,
        Booking.status.in_(BLOCKING_BOOKING_STATUSES),
        Booking.start_date < end_date,
        Booking.end_date > start_date,
    ]
    if exclude_booking_id is not None:
        conditions.append(Booking.id != exclude_booking_id)

    stmt = select(Booking).where(and_(*conditions)).order_by(Booking.start_date.asc())
    return list(db.scalars(stmt).all())


def has_confirmed_conflict(
    db: Session,
    listing_id: int,
    start_date: date,
    end_date: date,
    *,
    exclude_booking_id: int | None = None,
) -> bool:
    """Boolean helper checking whether [start_date, end_date) conflicts with any confirmed booking."""
    return len(
        find_conflicting_confirmed_bookings(
            db, listing_id, start_date, end_date, exclude_booking_id=exclude_booking_id
        )
    ) > 0


def find_overlapping_pending_bookings(
    db: Session,
    listing_id: int,
    start_date: date,
    end_date: date,
    *,
    exclude_booking_id: int | None = None,
) -> list[Booking]:
    """Return competing pending requests overlapping [start_date, end_date)."""
    conditions = [
        Booking.listing_id == listing_id,
        Booking.status == BookingStatus.PENDING.value,
        Booking.start_date < end_date,
        Booking.end_date > start_date,
    ]
    if exclude_booking_id is not None:
        conditions.append(Booking.id != exclude_booking_id)
    stmt = select(Booking).where(and_(*conditions)).order_by(Booking.requested_at.asc())
    return list(db.scalars(stmt).all())


def get_booked_date_ranges(db: Session, listing_id: int) -> list[Booking]:
    """Return upcoming and active confirmed bookings for display on listing & booking pages."""
    today = date.today()
    stmt = (
        select(Booking)
        .where(
            Booking.listing_id == listing_id,
            Booking.status.in_(BLOCKING_BOOKING_STATUSES),
            Booking.end_date >= today,
        )
        .order_by(Booking.start_date.asc())
    )
    return list(db.scalars(stmt).all())


def is_listing_booked_today(db: Session, listing_id: int) -> bool:
    """Check if the listing currently has an active confirmed booking covering today."""
    today = date.today()
    stmt = select(Booking.id).where(
        Booking.listing_id == listing_id,
        Booking.status.in_(BLOCKING_BOOKING_STATUSES),
        Booking.start_date <= today,
        Booking.end_date > today,
    )
    return db.scalar(stmt) is not None
