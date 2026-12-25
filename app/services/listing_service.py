"""Listing management, ownership authorization, and GET search/filter queries."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.config import ITEM_CONDITIONS, LISTING_CATEGORIES
from app.models.booking import BLOCKING_BOOKING_STATUSES, Booking
from app.models.listing import Listing
from app.models.user import User


class ListingValidationError(Exception):
    def __init__(self, message: str, field_errors: dict[str, str] | None = None):
        super().__init__(message)
        self.message = message
        self.field_errors = field_errors or {}


def validate_listing_fields(data: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize listing form values on the server."""
    errors: dict[str, str] = {}

    name = str(data.get("name", "")).strip()
    description = str(data.get("description", "")).strip()
    category = str(data.get("category", "")).strip()
    location = str(data.get("location", "")).strip()
    condition = str(data.get("condition", "Excellent")).strip() or "Excellent"
    rate_raw = str(data.get("rental_rate", "")).strip()
    rate_unit = str(data.get("rate_unit", "day")).strip().lower()
    quantity_raw = str(data.get("quantity", "1")).strip() or "1"
    included_accessories = str(data.get("included_accessories", "")).strip()[:600] or None
    pickup_notes = str(data.get("pickup_notes", "")).strip()[:600] or None

    if len(name) < 3:
        errors["name"] = "Product name must be at least 3 characters."
    elif len(name) > 150:
        errors["name"] = "Product name must be 150 characters or fewer."

    if len(description) < 15:
        errors["description"] = "Please provide a helpful description (at least 15 characters)."
    elif len(description) > 3000:
        errors["description"] = "Description is too long (maximum 3000 characters)."

    if category not in LISTING_CATEGORIES:
        errors["category"] = "Please select a valid category."

    if len(location) < 2 or len(location) > 120:
        errors["location"] = "Please enter a valid pickup city or area."

    if condition not in ITEM_CONDITIONS:
        condition = "Excellent"

    rental_rate: Decimal | None = None
    try:
        parsed_rate = Decimal(rate_raw)
        if not parsed_rate.is_finite() or parsed_rate <= 0:
            errors["rental_rate"] = "Rental rate must be greater than zero."
        elif parsed_rate > Decimal("999999.99"):
            errors["rental_rate"] = "Rental rate exceeds the maximum allowed amount."
        else:
            rental_rate = parsed_rate.quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        errors["rental_rate"] = "Please enter a valid numeric rental rate."

    if rate_unit not in {"day", "week"}:
        errors["rate_unit"] = "Rate unit must be per day or per week."

    quantity = 1
    try:
        parsed_qty = int(quantity_raw)
        if parsed_qty < 1 or parsed_qty > 50:
            errors["quantity"] = "Quantity must be between 1 and 50."
        else:
            quantity = parsed_qty
    except ValueError:
        errors["quantity"] = "Quantity must be a whole number."

    if errors:
        raise ListingValidationError("Please correct the highlighted fields.", errors)

    return {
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


def search_active_listings(
    db: Session,
    *,
    q: str = "",
    category: str = "",
    location: str = "",
    min_price: Decimal | None = None,
    max_price: Decimal | None = None,
    availability: str = "",
    sort: str = "newest",
) -> list[Listing]:
    """Build parameterized SQLAlchemy query for public listing discovery (no pagination)."""
    stmt = (
        select(Listing)
        .options(joinedload(Listing.owner))
        .where(
            Listing.is_active.is_(True),
            Listing.moderation_status == "approved",
        )
    )

    clean_q = q.strip()
    if clean_q:
        pattern = f"%{clean_q}%"
        stmt = stmt.where(
            or_(
                Listing.name.ilike(pattern),
                Listing.description.ilike(pattern),
                Listing.category.ilike(pattern),
                Listing.location.ilike(pattern),
            )
        )

    if category and category.strip():
        stmt = stmt.where(Listing.category == category.strip())

    if location and location.strip():
        stmt = stmt.where(Listing.location.ilike(location.strip()))

    if min_price is not None:
        stmt = stmt.where(Listing.rental_rate >= min_price)

    if max_price is not None:
        stmt = stmt.where(Listing.rental_rate <= max_price)

    if availability == "available_today":
        today = date.today()
        overlapping_now = exists(
            select(Booking.id).where(
                and_(
                    Booking.listing_id == Listing.id,
                    Booking.status.in_(BLOCKING_BOOKING_STATUSES),
                    Booking.start_date <= today,
                    Booking.end_date > today,
                )
            )
        )
        stmt = stmt.where(~overlapping_now)

    if sort == "price_asc":
        stmt = stmt.order_by(Listing.rental_rate.asc(), Listing.id.desc())
    elif sort == "price_desc":
        stmt = stmt.order_by(Listing.rental_rate.desc(), Listing.id.desc())
    elif sort == "name":
        stmt = stmt.order_by(Listing.name.asc())
    else:
        stmt = stmt.order_by(Listing.created_at.desc(), Listing.id.desc())

    return list(db.scalars(stmt).all())


def get_distinct_locations(db: Session) -> list[str]:
    """Return sorted distinct locations among active approved listings."""
    stmt = (
        select(Listing.location)
        .where(Listing.is_active.is_(True), Listing.moderation_status == "approved")
        .distinct()
        .order_by(Listing.location.asc())
    )
    return [loc for loc in db.scalars(stmt).all() if loc]


def get_category_counts(db: Session) -> dict[str, int]:
    """Return count of active approved listings per category."""
    stmt = (
        select(Listing.category, func.count(Listing.id))
        .where(Listing.is_active.is_(True), Listing.moderation_status == "approved")
        .group_by(Listing.category)
    )
    return {cat: count for cat, count in db.execute(stmt).all()}


def get_owner_listings(db: Session, owner_id: int) -> list[Listing]:
    """Return all listings belonging to a specific owner."""
    stmt = (
        select(Listing)
        .options(joinedload(Listing.bookings))
        .where(Listing.owner_id == owner_id)
        .order_by(Listing.created_at.desc(), Listing.id.desc())
    )
    return list(db.scalars(stmt).unique().all())


def get_listing_for_detail(db: Session, listing_id: int) -> Listing | None:
    stmt = (
        select(Listing)
        .options(joinedload(Listing.owner).joinedload(User.owner_profile))
        .where(Listing.id == listing_id)
    )
    return db.scalar(stmt)


def get_related_listings(db: Session, listing: Listing, limit: int = 4) -> list[Listing]:
    stmt = (
        select(Listing)
        .where(
            Listing.id != listing.id,
            Listing.is_active.is_(True),
            Listing.moderation_status == "approved",
            Listing.category == listing.category,
        )
        .order_by(Listing.created_at.desc())
        .limit(limit)
    )
    results = list(db.scalars(stmt).all())
    if len(results) < limit:
        existing_ids = {listing.id, *(r.id for r in results)}
        more_stmt = (
            select(Listing)
            .where(
                Listing.id.not_in(existing_ids),
                Listing.is_active.is_(True),
                Listing.moderation_status == "approved",
            )
            .order_by(Listing.created_at.desc())
            .limit(limit - len(results))
        )
        results.extend(db.scalars(more_stmt).all())
    return results


def create_listing(db: Session, owner: User, validated_data: dict[str, Any], image_path: str | None) -> Listing:
    listing = Listing(
        owner_id=owner.id,
        image_path=image_path,
        is_active=True,
        moderation_status="approved",
        **validated_data,
    )
    db.add(listing)
    db.commit()
    db.refresh(listing)
    return listing


def update_listing(
    db: Session, listing: Listing, validated_data: dict[str, Any], new_image_path: str | None = None
) -> Listing:
    for key, value in validated_data.items():
        setattr(listing, key, value)
    if new_image_path is not None:
        listing.image_path = new_image_path
    db.add(listing)
    db.commit()
    db.refresh(listing)
    return listing


def set_listing_active(db: Session, listing: Listing, is_active: bool) -> Listing:
    listing.is_active = is_active
    db.add(listing)
    db.commit()
    db.refresh(listing)
    return listing
