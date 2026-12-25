"""Owner dashboard, listing CRUD, booking decisions, and handover/return lifecycle routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.dependencies.auth import (
    build_template_context,
    get_current_session,
    require_owner,
    verify_csrf_or_403,
)
from app.dependencies.templates import templates
from app.models.listing import Listing
from app.models.session import UserSession
from app.models.user import User
from app.services.auth_service import add_flash
from app.services.availability_service import (
    find_conflicting_confirmed_bookings,
    find_overlapping_pending_bookings,
)
from app.services.booking_service import (
    BookingRuleError,
    approve_booking,
    get_booking_with_details,
    get_owner_booking_counts,
    get_owner_bookings,
    handover_booking,
    reject_booking,
    return_booking,
)
from app.services.listing_service import (
    ListingValidationError,
    create_listing,
    get_owner_listings,
    set_listing_active,
    update_listing,
    validate_listing_fields,
)
from app.services.upload_service import (
    UploadValidationError,
    remove_uploaded_image,
    validate_and_save_image,
)

router = APIRouter(prefix="/owner", tags=["owner"])


def _get_owned_listing_or_error(db: Session, listing_id: int, owner: User) -> Listing:
    listing = db.get(Listing, listing_id)
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Listing not found.")
    if listing.owner_id != owner.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to manage another owner's listing.",
        )
    return listing


def _get_owned_booking_or_error(db: Session, booking_id: int, owner: User):
    booking = get_booking_with_details(db, booking_id)
    if booking is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found.")
    if booking.listing.owner_id != owner.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to view or manage this booking.",
        )
    return booking


@router.get("", response_class=HTMLResponse)
def owner_dashboard(
    request: Request,
    status_filter: str = Query(default="", alias="status"),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    owner: User = Depends(require_owner),
):
    listings = get_owner_listings(db, owner.id)
    active_listings_count = sum(1 for item in listings if item.is_available_for_booking)
    counts = get_owner_booking_counts(db, owner.id)
    all_owner_bookings = get_owner_bookings(db, owner.id)
    bookings = (
        [b for b in all_owner_bookings if b.status == status_filter]
        if status_filter
        else all_owner_bookings
    )
    est_value_completed = sum(
        float(b.total_price) for b in all_owner_bookings if b.status in {"approved", "handed_over", "returned"}
    )
    upcoming_handovers = [b for b in all_owner_bookings if b.status == "approved"][:3]
    action_needed = [b for b in all_owner_bookings if b.status == "pending"][:3]

    ctx = build_template_context(
        request,
        db,
        sess,
        owner,
        active_listings_count=active_listings_count,
        total_listings_count=len(listings),
        counts=counts,
        bookings=bookings,
        est_value_completed=est_value_completed,
        upcoming_handovers=upcoming_handovers,
        action_needed=action_needed,
        status_filter=status_filter,
        sidebar_active="dashboard",
    )
    return templates.TemplateResponse(request, "owner/dashboard.html", ctx)


@router.get("/listings", response_class=HTMLResponse)
def owner_listings_page(
    request: Request,
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    owner: User = Depends(require_owner),
):
    listings = get_owner_listings(db, owner.id)
    counts = get_owner_booking_counts(db, owner.id)
    ctx = build_template_context(
        request,
        db,
        sess,
        owner,
        listings=listings,
        counts=counts,
        sidebar_active="listings",
    )
    return templates.TemplateResponse(request, "owner/listings.html", ctx)


@router.get("/listings/create", response_class=HTMLResponse)
def create_listing_page(
    request: Request,
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    owner: User = Depends(require_owner),
):
    counts = get_owner_booking_counts(db, owner.id)
    ctx = build_template_context(
        request,
        db,
        sess,
        owner,
        mode="create",
        listing=None,
        form_values={"rate_unit": "day", "quantity": "1", "condition": "Excellent"},
        field_errors={},
        error_message=None,
        max_upload_mb=settings.max_upload_size_mb,
        counts=counts,
        sidebar_active="create",
    )
    return templates.TemplateResponse(request, "owner/listing_form.html", ctx)


@router.post("/listings/create", response_class=HTMLResponse)
async def create_listing_submit(
    request: Request,
    name: str = Form(default=""),
    description: str = Form(default=""),
    category: str = Form(default=""),
    location: str = Form(default=""),
    condition: str = Form(default="Excellent"),
    rental_rate: str = Form(default=""),
    rate_unit: str = Form(default="day"),
    quantity: str = Form(default="1"),
    included_accessories: str = Form(default=""),
    pickup_notes: str = Form(default=""),
    image: UploadFile | None = File(default=None),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    owner: User = Depends(require_owner),
):
    verify_csrf_or_403(sess, csrf_token)
    raw = {
        "name": name,
        "description": description,
        "category": category,
        "location": location,
        "condition": condition,
        "rental_rate": rental_rate,
        "rate_unit": rate_unit,
        "quantity": quantity,
        "included_accessories": included_accessories,
        "pickup_notes": pickup_notes,
    }
    field_errors: dict[str, str] = {}
    error_message: str | None = None
    validated = None

    try:
        validated = validate_listing_fields(raw)
    except ListingValidationError as exc:
        field_errors.update(exc.field_errors)
        error_message = exc.message

    saved_filename: str | None = None
    if not field_errors:
        try:
            saved_filename = await validate_and_save_image(image)
        except UploadValidationError as exc:
            field_errors["image"] = exc.message
            error_message = exc.message

    if field_errors or validated is None:
        counts = get_owner_booking_counts(db, owner.id)
        ctx = build_template_context(
            request,
            db,
            sess,
            owner,
            mode="create",
            listing=None,
            form_values=raw,
            field_errors=field_errors,
            error_message=error_message,
            max_upload_mb=settings.max_upload_size_mb,
            counts=counts,
            sidebar_active="create",
        )
        return templates.TemplateResponse(
            request, "owner/listing_form.html", ctx, status_code=status.HTTP_400_BAD_REQUEST
        )

    listing = create_listing(db, owner, validated, saved_filename)
    add_flash(db, sess, "success", f"Listing '{listing.name}' is now live on RentIt!")
    return RedirectResponse(url="/owner/listings", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/listings/{listing_id}/edit", response_class=HTMLResponse)
def edit_listing_page(
    listing_id: int,
    request: Request,
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    owner: User = Depends(require_owner),
):
    listing = _get_owned_listing_or_error(db, listing_id, owner)
    counts = get_owner_booking_counts(db, owner.id)
    form_values = {
        "name": listing.name,
        "description": listing.description,
        "category": listing.category,
        "location": listing.location,
        "condition": listing.condition,
        "rental_rate": str(listing.rental_rate),
        "rate_unit": listing.rate_unit,
        "quantity": str(listing.quantity),
        "included_accessories": listing.included_accessories or "",
        "pickup_notes": listing.pickup_notes or "",
    }
    ctx = build_template_context(
        request,
        db,
        sess,
        owner,
        mode="edit",
        listing=listing,
        form_values=form_values,
        field_errors={},
        error_message=None,
        max_upload_mb=settings.max_upload_size_mb,
        counts=counts,
        sidebar_active="listings",
    )
    return templates.TemplateResponse(request, "owner/listing_form.html", ctx)


@router.post("/listings/{listing_id}/edit", response_class=HTMLResponse)
async def edit_listing_submit(
    listing_id: int,
    request: Request,
    name: str = Form(default=""),
    description: str = Form(default=""),
    category: str = Form(default=""),
    location: str = Form(default=""),
    condition: str = Form(default="Excellent"),
    rental_rate: str = Form(default=""),
    rate_unit: str = Form(default="day"),
    quantity: str = Form(default="1"),
    included_accessories: str = Form(default=""),
    pickup_notes: str = Form(default=""),
    image: UploadFile | None = File(default=None),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    owner: User = Depends(require_owner),
):
    verify_csrf_or_403(sess, csrf_token)
    listing = _get_owned_listing_or_error(db, listing_id, owner)
    raw = {
        "name": name,
        "description": description,
        "category": category,
        "location": location,
        "condition": condition,
        "rental_rate": rental_rate,
        "rate_unit": rate_unit,
        "quantity": quantity,
        "included_accessories": included_accessories,
        "pickup_notes": pickup_notes,
    }
    field_errors: dict[str, str] = {}
    error_message: str | None = None
    validated = None

    try:
        validated = validate_listing_fields(raw)
    except ListingValidationError as exc:
        field_errors.update(exc.field_errors)
        error_message = exc.message

    new_filename: str | None = None
    if not field_errors:
        try:
            new_filename = await validate_and_save_image(image)
        except UploadValidationError as exc:
            field_errors["image"] = exc.message
            error_message = exc.message

    if field_errors or validated is None:
        counts = get_owner_booking_counts(db, owner.id)
        ctx = build_template_context(
            request,
            db,
            sess,
            owner,
            mode="edit",
            listing=listing,
            form_values=raw,
            field_errors=field_errors,
            error_message=error_message,
            max_upload_mb=settings.max_upload_size_mb,
            counts=counts,
            sidebar_active="listings",
        )
        return templates.TemplateResponse(
            request, "owner/listing_form.html", ctx, status_code=status.HTTP_400_BAD_REQUEST
        )

    old_image = listing.image_path
    update_listing(db, listing, validated, new_image_path=new_filename)
    if new_filename and old_image:
        remove_uploaded_image(old_image)

    add_flash(db, sess, "success", f"Listing '{listing.name}' has been updated.")
    return RedirectResponse(url="/owner/listings", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/listings/{listing_id}/deactivate")
def deactivate_listing(
    listing_id: int,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    owner: User = Depends(require_owner),
):
    verify_csrf_or_403(sess, csrf_token)
    listing = _get_owned_listing_or_error(db, listing_id, owner)
    set_listing_active(db, listing, False)
    add_flash(db, sess, "info", f"'{listing.name}' has been deactivated and hidden from new booking requests.")
    return RedirectResponse(url="/owner/listings", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/listings/{listing_id}/reactivate")
def reactivate_listing(
    listing_id: int,
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    owner: User = Depends(require_owner),
):
    verify_csrf_or_403(sess, csrf_token)
    listing = _get_owned_listing_or_error(db, listing_id, owner)
    if listing.moderation_status == "removed":
        add_flash(db, sess, "error", "This listing was removed by an administrator and cannot be reactivated.")
    else:
        set_listing_active(db, listing, True)
        add_flash(db, sess, "success", f"'{listing.name}' is now active again.")
    return RedirectResponse(url="/owner/listings", status_code=status.HTTP_303_SEE_OTHER)


@router.get("/bookings", response_class=HTMLResponse)
def owner_bookings_page(
    request: Request,
    status_filter: str = Query(default="", alias="status"),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    owner: User = Depends(require_owner),
):
    counts = get_owner_booking_counts(db, owner.id)
    bookings = get_owner_bookings(db, owner.id, status_filter=status_filter)
    ctx = build_template_context(
        request,
        db,
        sess,
        owner,
        counts=counts,
        bookings=bookings,
        status_filter=status_filter,
        sidebar_active="bookings",
    )
    return templates.TemplateResponse(request, "owner/bookings.html", ctx)


@router.get("/bookings/{booking_id}", response_class=HTMLResponse)
def owner_booking_detail(
    booking_id: int,
    request: Request,
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    owner: User = Depends(require_owner),
):
    booking = _get_owned_booking_or_error(db, booking_id, owner)
    confirmed_conflicts = find_conflicting_confirmed_bookings(
        db, booking.listing_id, booking.start_date, booking.end_date, exclude_booking_id=booking.id
    )
    competing_pending = find_overlapping_pending_bookings(
        db, booking.listing_id, booking.start_date, booking.end_date, exclude_booking_id=booking.id
    )
    counts = get_owner_booking_counts(db, owner.id)
    ctx = build_template_context(
        request,
        db,
        sess,
        owner,
        booking=booking,
        confirmed_conflicts=confirmed_conflicts,
        competing_pending=competing_pending,
        counts=counts,
        sidebar_active="bookings",
    )
    return templates.TemplateResponse(request, "owner/booking_detail.html", ctx)


@router.post("/bookings/{booking_id}/approve")
def approve_booking_route(
    booking_id: int,
    notes: str = Form(default=""),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    owner: User = Depends(require_owner),
):
    verify_csrf_or_403(sess, csrf_token)
    _get_owned_booking_or_error(db, booking_id, owner)
    try:
        approve_booking(db, booking_id, owner, owner_notes=notes)
        add_flash(db, sess, "success", f"Booking #{booking_id} approved! Dates are now reserved.")
    except BookingRuleError as exc:
        add_flash(db, sess, "error", exc.message)
    return RedirectResponse(url=f"/owner/bookings/{booking_id}", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/bookings/{booking_id}/reject")
def reject_booking_route(
    booking_id: int,
    notes: str = Form(default=""),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    owner: User = Depends(require_owner),
):
    verify_csrf_or_403(sess, csrf_token)
    booking = _get_owned_booking_or_error(db, booking_id, owner)
    try:
        reject_booking(db, booking, owner, owner_notes=notes)
        add_flash(db, sess, "info", f"Booking #{booking_id} has been declined.")
    except BookingRuleError as exc:
        add_flash(db, sess, "error", exc.message)
    return RedirectResponse(url=f"/owner/bookings/{booking_id}", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/bookings/{booking_id}/handover")
def handover_booking_route(
    booking_id: int,
    notes: str = Form(default=""),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    owner: User = Depends(require_owner),
):
    verify_csrf_or_403(sess, csrf_token)
    booking = _get_owned_booking_or_error(db, booking_id, owner)
    try:
        handover_booking(db, booking, owner, notes=notes)
        add_flash(db, sess, "success", f"Handover recorded for booking #{booking_id}.")
    except BookingRuleError as exc:
        add_flash(db, sess, "error", exc.message)
    return RedirectResponse(url=f"/owner/bookings/{booking_id}", status_code=status.HTTP_303_SEE_OTHER)


@router.post("/bookings/{booking_id}/return")
def return_booking_route(
    booking_id: int,
    notes: str = Form(default=""),
    csrf_token: str = Form(default=""),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    owner: User = Depends(require_owner),
):
    verify_csrf_or_403(sess, csrf_token)
    booking = _get_owned_booking_or_error(db, booking_id, owner)
    try:
        return_booking(db, booking, owner, notes=notes)
        add_flash(db, sess, "success", f"Return recorded! Booking #{booking_id} is now complete.")
    except BookingRuleError as exc:
        add_flash(db, sess, "error", exc.message)
    return RedirectResponse(url=f"/owner/bookings/{booking_id}", status_code=status.HTTP_303_SEE_OTHER)
