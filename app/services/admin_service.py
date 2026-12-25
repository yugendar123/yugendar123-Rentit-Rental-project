"""Admin oversight service: platform KPIs, user management, and listing moderation."""

from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.models.booking import Booking, BookingStatus
from app.models.listing import Listing
from app.models.user import User


def get_platform_metrics(db: Session) -> dict[str, int]:
    total_users = db.scalar(select(func.count(User.id))) or 0
    active_users = db.scalar(select(func.count(User.id)).where(User.is_active.is_(True))) or 0
    total_owners = db.scalar(select(func.count(User.id)).where(User.role == "owner")) or 0
    total_renters = db.scalar(select(func.count(User.id)).where(User.role == "renter")) or 0
    total_listings = db.scalar(select(func.count(Listing.id))) or 0
    active_listings = (
        db.scalar(
            select(func.count(Listing.id)).where(
                Listing.is_active.is_(True), Listing.moderation_status == "approved"
            )
        )
        or 0
    )
    flagged_listings = (
        db.scalar(
            select(func.count(Listing.id)).where(Listing.moderation_status == "flagged")
        )
        or 0
    )
    total_bookings = db.scalar(select(func.count(Booking.id))) or 0
    pending_bookings = (
        db.scalar(select(func.count(Booking.id)).where(Booking.status == BookingStatus.PENDING.value)) or 0
    )
    ongoing_bookings = (
        db.scalar(select(func.count(Booking.id)).where(Booking.status == BookingStatus.HANDED_OVER.value)) or 0
    )
    completed_bookings = (
        db.scalar(select(func.count(Booking.id)).where(Booking.status == BookingStatus.RETURNED.value)) or 0
    )
    return {
        "total_users": total_users,
        "active_users": active_users,
        "total_owners": total_owners,
        "total_renters": total_renters,
        "total_listings": total_listings,
        "active_listings": active_listings,
        "flagged_listings": flagged_listings,
        "total_bookings": total_bookings,
        "pending_bookings": pending_bookings,
        "ongoing_bookings": ongoing_bookings,
        "completed_bookings": completed_bookings,
    }


def list_users(db: Session, *, q: str = "", role: str = "") -> list[User]:
    stmt = select(User)
    if q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(or_(User.full_name.ilike(pattern), User.email.ilike(pattern)))
    if role in {"owner", "renter", "admin"}:
        stmt = stmt.where(User.role == role)
    stmt = stmt.order_by(User.created_at.desc(), User.id.desc())
    return list(db.scalars(stmt).all())


def list_all_listings(db: Session, *, q: str = "", status: str = "") -> list[Listing]:
    stmt = select(Listing).options(joinedload(Listing.owner))
    if q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(or_(Listing.name.ilike(pattern), Listing.category.ilike(pattern), Listing.location.ilike(pattern)))
    if status == "active":
        stmt = stmt.where(Listing.is_active.is_(True), Listing.moderation_status == "approved")
    elif status == "inactive":
        stmt = stmt.where(Listing.is_active.is_(False))
    elif status == "flagged":
        stmt = stmt.where(Listing.moderation_status == "flagged")
    elif status == "removed":
        stmt = stmt.where(Listing.moderation_status == "removed")
    stmt = stmt.order_by(Listing.created_at.desc(), Listing.id.desc())
    return list(db.scalars(stmt).all())


def list_all_bookings(db: Session, *, status: str = "") -> list[Booking]:
    stmt = select(Booking).options(
        joinedload(Booking.listing).joinedload(Listing.owner),
        joinedload(Booking.renter),
    )
    if status in {s.value for s in BookingStatus}:
        stmt = stmt.where(Booking.status == status)
    stmt = stmt.order_by(Booking.requested_at.desc(), Booking.id.desc())
    return list(db.scalars(stmt).all())
