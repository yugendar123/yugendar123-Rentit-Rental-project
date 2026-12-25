"""Renter booking request and dashboard routes."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import (
    build_template_context,
    get_current_session,
    require_user,
    verify_csrf_or_403,
)
from app.dependencies.templates import templates
from app.models.session import UserSession
from app.models.user import User, UserRole
from app.services.auth_service import add_flash
from app.services.availability_service import (
    DateValidationError,
    calculate_rental_price,
    find_conflicting_confirmed_bookings,
    get_booked_date_ranges,
    validate_date_range,
)
from app.services.booking_service import (
    BookingRuleError,
    create_booking_request,
    get_booking_with_details,
    get_renter_booking_counts,
    get_renter_bookings,
    get_renter_bookings_for_listing,
)
from app.services.listing_service import get_listing_for_detail

router = APIRouter(tags=["renter"])


def _parse_iso_date(raw: str) -> date | None:
    cleaned = raw.strip()
    if not cleaned:
        return None
    try:
        return date.fromisoformat(cleaned)
    except ValueError:
        return None


def _render_booking_page(
    request: Request,
    db: Session,
    sess: UserSession,
    user: User,
    listing_id: int,
    start_raw: str,
    end_raw: str,
    renter_notes: str,
    *,
    error_message: str | None = None,
    field_errors: dict[str, str] | None = None,
    http_status: int = status.HTTP_200_OK,
):
    listing = get_listing_for_detail(db, listing_id)
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Listing not found.")

    booked_ranges = get_booked_date_ranges(db, listing.id)
    user_listing_bookings = get_renter_bookings_for_listing(db, user.id, listing.id)

    calc = None
    conflict_warning = None
    local_errors = dict(field_errors or {})
    local_error_msg = error_message

    if start_raw and end_raw:
        parsed_start = _parse_iso_date(start_raw)
        parsed_end = _parse_iso_date(end_raw)
        try:
            valid_start, valid_end = validate_date_range(parsed_start, parsed_end)
            calc = calculate_rental_price(listing, valid_start, valid_end)
            conflicts = find_conflicting_confirmed_bookings(db, listing.id, valid_start, valid_end)
            if conflicts:
                c = conflicts[0]
                conflict_warning = (
                    f"These dates overlap with an existing confirmed booking "
                    f"({c.start_date.strftime('%d %b %Y')} – {c.end_date.strftime('%d %b %Y')})."
                )
        except DateValidationError as exc:
            if not local_error_msg:
                local_error_msg = exc.message
            for k, v in exc.field_errors.items():
                local_errors.setdefault(k, v)

    ctx = build_template_context(
        request,
        db,
        sess,
        user,
        listing=listing,
        booked_ranges=booked_ranges,
        user_listing_bookings=user_listing_bookings,
        start_date_value=start_raw,
        end_date_value=end_raw,
        renter_notes=renter_notes,
        min_date=date.today().isoformat(),
        calc=calc,
        conflict_warning=conflict_warning,
        error_message=local_error_msg,
        field_errors=local_errors,
        is_own_listing=(listing.owner_id == user.id),
    )
    return templates.TemplateResponse(request, "renter/book.html", ctx, status_code=http_status)


@router.get("/listings/{listing_id}/book", response_class=HTMLResponse)
def booking_form_page(
    listing_id: int,
    request: Request,
    start_date: str = Query(default=""),
    end_date: str = Query(default=""),
    renter_notes: str = Query(default=""),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    user: User = Depends(require_user),
):
    listing = get_listing_for_detail(db, listing_id)
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Listing not found.")

    if listing.owner_id == user.id:
        add_flash(db, sess, "error", "You cannot rent your own listing.")
        return RedirectResponse(url=f"/listings/{listing_id}", status_code=status.HTTP_303_SEE_OTHER)

    if user.role != UserRole.RENTER.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Renter accounts can submit booking requests.",
        )

    if not listing.is_available_for_booking:
        add_flash(db, sess, "error", "This listing is inactive and not accepting new bookings.")
        return RedirectResponse(url="/listings", status_code=status.HTTP_303_SEE_OTHER)

    # Pre-fill sensible upcoming dates so the user sees an instant server-calculated estimate.
    if not start_date and not end_date:
        default_start = date.today() + timedelta(days=1)
        default_end = default_start + timedelta(days=3)
        start_date = default_start.isoformat()
        end_date = default_end.isoformat()

    return _render_booking_page(request, db, sess, user, listing_id, start_date, end_date, renter_notes)


@router.post("/listings/{listing_id}/book", response_class=HTMLResponse)
def submit_booking_request(
    listing_id: int,
    request: Request,
    start_date: str = Form(default=""),
    end_date: str = Form(default=""),
    renter_notes: str = Form(default=""),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    user: User = Depends(require_user),
):
    verify_csrf_or_403(sess, csrf_token)

    listing = get_listing_for_detail(db, listing_id)
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Listing not found.")

    if listing.owner_id == user.id:
        return _render_booking_page(
            request,
            db,
            sess,
            user,
            listing_id,
            start_date,
            end_date,
            renter_notes,
            error_message="You cannot rent your own listing.",
            http_status=status.HTTP_400_BAD_REQUEST,
        )

    if user.role != UserRole.RENTER.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Renter accounts can submit booking requests.",
        )

    parsed_start = _parse_iso_date(start_date)
    parsed_end = _parse_iso_date(end_date)

    try:
        booking = create_booking_request(
            db,
            listing=listing,
            renter=user,
            start_date=parsed_start,
            end_date=parsed_end,
            renter_notes=renter_notes,
        )
    except BookingRuleError as exc:
        return _render_booking_page(
            request,
            db,
            sess,
            user,
            listing_id,
            start_date,
            end_date,
            renter_notes,
            error_message=exc.message,
            field_errors=exc.field_errors,
            http_status=status.HTTP_400_BAD_REQUEST,
        )

    add_flash(
        db,
        sess,
        "success",
        f"Booking request #{booking.id} submitted! Estimated total: ₹{booking.total_price:,.2f}. Awaiting owner approval.",
    )
    return RedirectResponse(url=f"/renter/bookings/{booking.id}", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/renter/bookings", response_class=HTMLResponse)
def renter_bookings_dashboard(
    request: Request,
    status_filter: str = Query(default="", alias="status"),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    user: User = Depends(require_user),
):
    if user.role != UserRole.RENTER.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This dashboard is restricted to Renter accounts.",
        )

    counts = get_renter_booking_counts(db, user.id)
    all_renter_bookings = get_renter_bookings(db, user.id)
    bookings = (
        [b for b in all_renter_bookings if b.status == status_filter]
        if status_filter
        else all_renter_bookings
    )
    spotlight_booking = next(
        (b for b in all_renter_bookings if b.status == "handed_over"),
        next((b for b in all_renter_bookings if b.status == "approved"), None),
    )

    ctx = build_template_context(
        request,
        db,
        sess,
        user,
        counts=counts,
        bookings=bookings,
        spotlight_booking=spotlight_booking,
        status_filter=status_filter,
    )
    return templates.TemplateResponse(request, "renter/bookings.html", ctx)


@router.get("/renter/bookings/{booking_id}", response_class=HTMLResponse)
def renter_booking_detail(
    booking_id: int,
    request: Request,
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    user: User = Depends(require_user),
):
    if user.role != UserRole.RENTER.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This page is restricted to Renter accounts.",
        )

    booking = get_booking_with_details(db, booking_id)
    if booking is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found.")
    if booking.renter_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view another renter's booking.",
        )

    ctx = build_template_context(request, db, sess, user, booking=booking)
    return templates.TemplateResponse(request, "renter/booking_detail.html", ctx)
