"""Saved-listing queries for a user's rental wishlist."""

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.listing import Listing
from app.models.saved_listing import SavedListing


def get_saved_listing_ids(db: Session, user_id: int) -> set[int]:
    stmt = (
        select(SavedListing.listing_id)
        .join(Listing, Listing.id == SavedListing.listing_id)
        .where(
            SavedListing.user_id == user_id,
            Listing.is_active.is_(True),
            Listing.moderation_status == "approved",
        )
    )
    return set(db.scalars(stmt).all())


def get_saved_listings(db: Session, user_id: int) -> list[Listing]:
    stmt = (
        select(Listing)
        .join(SavedListing, SavedListing.listing_id == Listing.id)
        .options(joinedload(Listing.owner))
        .where(
            SavedListing.user_id == user_id,
            Listing.is_active.is_(True),
            Listing.moderation_status == "approved",
        )
        .order_by(SavedListing.created_at.desc(), SavedListing.id.desc())
    )
    return list(db.scalars(stmt).unique().all())
