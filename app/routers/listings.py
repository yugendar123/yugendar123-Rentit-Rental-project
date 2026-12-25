"""Public discovery routes: /, /listings, /listings/{listing_id}."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import build_template_context, get_current_session, get_current_user
from app.dependencies.templates import templates
from app.models.session import UserSession
from app.models.user import User, UserRole
from app.services.availability_service import get_booked_date_ranges, is_listing_booked_today
from app.services.listing_service import (
    get_category_counts,
    get_distinct_locations,
    get_listing_for_detail,
    get_related_listings,
    search_active_listings,
)
from app.services.wishlist_service import get_saved_listing_ids

router = APIRouter(tags=["listings"])

PRICE_PRESETS: dict[str, tuple[Decimal | None, Decimal | None, str]] = {
    "": (None, None, "Any Price"),
    "under_400": (None, Decimal("400"), "Under ₹400 / day"),
    "400_800": (Decimal("400"), Decimal("800"), "₹400 – ₹800 / day"),
    "800_1500": (Decimal("800"), Decimal("1500"), "₹800 – ₹1,500 / day"),
    "over_1500": (Decimal("1500"), None, "Over ₹1,500 / day"),
}


def _parse_optional_decimal(raw: str) -> Decimal | None:
    cleaned = raw.strip()
    if not cleaned:
        return None
    try:
        val = Decimal(cleaned)
        return val if val >= 0 else None
    except (InvalidOperation, ValueError):
        return None


def _resolve_price_range(price_range: str, min_price_raw: str, max_price_raw: str) -> tuple[Decimal | None, Decimal | None]:
    if price_range in PRICE_PRESETS and price_range != "":
        p_min, p_max, _ = PRICE_PRESETS[price_range]
        return p_min, p_max
    return _parse_optional_decimal(min_price_raw), _parse_optional_decimal(max_price_raw)


@router.get("/", response_class=HTMLResponse)
def home_page(
    request: Request,
    q: str = Query(default=""),
    category: str = Query(default=""),
    location: str = Query(default=""),
    price_range: str = Query(default=""),
    availability: str = Query(default=""),
    sort: str = Query(default="newest"),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    user: User | None = Depends(get_current_user),
):
    min_price, max_price = _resolve_price_range(price_range, "", "")
    listings = search_active_listings(
        db,
        q=q,
        category=category,
        location=location,
        min_price=min_price,
        max_price=max_price,
        availability=availability,
        sort=sort,
    )
    locations = get_distinct_locations(db)
    category_counts = get_category_counts(db)
    booked_today_ids = {item.id for item in listings if is_listing_booked_today(db, item.id)}
    saved_listing_ids = get_saved_listing_ids(db, user.id) if user else set()

    has_active_filter = bool(q.strip() or category.strip() or location.strip() or price_range.strip() or availability.strip())
    ctx = build_template_context(
        request,
        db,
        sess,
        user,
        listings=listings,
        locations=locations,
        category_counts=category_counts,
        booked_today_ids=booked_today_ids,
        saved_listing_ids=saved_listing_ids,
        price_presets=PRICE_PRESETS,
        filters={
            "q": q,
            "category": category,
            "location": location,
            "price_range": price_range,
            "availability": availability,
            "sort": sort,
        },
        has_active_filter=has_active_filter,
    )
    return templates.TemplateResponse(request, "listings/home.html", ctx)


@router.get("/listings", response_class=HTMLResponse)
def browse_listings(
    request: Request,
    q: str = Query(default=""),
    category: str = Query(default=""),
    location: str = Query(default=""),
    price_range: str = Query(default=""),
    min_price: str = Query(default=""),
    max_price: str = Query(default=""),
    availability: str = Query(default=""),
    sort: str = Query(default="newest"),
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    user: User | None = Depends(get_current_user),
):
    resolved_min, resolved_max = _resolve_price_range(price_range, min_price, max_price)
    listings = search_active_listings(
        db,
        q=q,
        category=category,
        location=location,
        min_price=resolved_min,
        max_price=resolved_max,
        availability=availability,
        sort=sort,
    )
    locations = get_distinct_locations(db)
    booked_today_ids = {item.id for item in listings if is_listing_booked_today(db, item.id)}
    saved_listing_ids = get_saved_listing_ids(db, user.id) if user else set()

    ctx = build_template_context(
        request,
        db,
        sess,
        user,
        listings=listings,
        locations=locations,
        booked_today_ids=booked_today_ids,
        saved_listing_ids=saved_listing_ids,
        price_presets=PRICE_PRESETS,
        filters={
            "q": q,
            "category": category,
            "location": location,
            "price_range": price_range,
            "min_price": min_price,
            "max_price": max_price,
            "availability": availability,
            "sort": sort,
        },
    )
    return templates.TemplateResponse(request, "listings/index.html", ctx)


@router.get("/listings/{listing_id}", response_class=HTMLResponse)
def listing_detail(
    listing_id: int,
    request: Request,
    db: Session = Depends(get_db),
    sess: UserSession = Depends(get_current_session),
    user: User | None = Depends(get_current_user),
):
    listing = get_listing_for_detail(db, listing_id)
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Listing not found.")

    is_owner = user is not None and user.id == listing.owner_id
    is_admin = user is not None and user.role == UserRole.ADMIN.value

    if not listing.is_available_for_booking and not (is_owner or is_admin):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This listing is currently unavailable.")

    booked_ranges = get_booked_date_ranges(db, listing.id)
    booked_today = is_listing_booked_today(db, listing.id)
    related_listings = get_related_listings(db, listing, limit=4)
    saved_listing_ids = get_saved_listing_ids(db, user.id) if user else set()

    ctx = build_template_context(
        request,
        db,
        sess,
        user,
        listing=listing,
        is_owner=is_owner,
        is_admin=is_admin,
        booked_ranges=booked_ranges,
        booked_today=booked_today,
        related_listings=related_listings,
        saved_listing_ids=saved_listing_ids,
    )
    return templates.TemplateResponse(request, "listings/detail.html", ctx)
