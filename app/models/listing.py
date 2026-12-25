"""Product Listing model owned by an Owner user."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.security import utcnow


class Listing(Base):
    __tablename__ = "listings"
    __table_args__ = (
        CheckConstraint("rental_rate > 0", name="ck_listings_rental_rate_positive"),
        CheckConstraint("quantity >= 1", name="ck_listings_quantity_positive"),
        CheckConstraint("rate_unit IN ('day', 'week')", name="ck_listings_rate_unit"),
        CheckConstraint(
            "moderation_status IN ('approved', 'flagged', 'removed')",
            name="ck_listings_moderation_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    owner_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    location: Mapped[str] = mapped_column(String(120), nullable=False, default="Hyderabad", index=True)
    condition: Mapped[str] = mapped_column(String(50), nullable=False, default="Excellent")
    image_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    rental_rate: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    rate_unit: Mapped[str] = mapped_column(String(16), nullable=False, default="day")
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    included_accessories: Mapped[str | None] = mapped_column(Text, nullable=True)
    pickup_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    moderation_status: Mapped[str] = mapped_column(String(20), nullable=False, default="approved", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    owner: Mapped[User] = relationship("User", back_populates="listings")
    bookings: Mapped[list[Booking]] = relationship(
        "Booking", back_populates="listing", cascade="all, delete-orphan"
    )
    saved_by: Mapped[list["SavedListing"]] = relationship(
        "SavedListing", back_populates="listing", cascade="all, delete-orphan"
    )

    @property
    def is_available_for_booking(self) -> bool:
        return bool(self.is_active and self.moderation_status == "approved")

    @property
    def image_url(self) -> str:
        if not self.image_path:
            return "/static/images/placeholder-item.svg"
        if self.image_path.startswith("/static/") or self.image_path.startswith("/uploads/"):
            return self.image_path
        return f"/uploads/{self.image_path}"


from app.models.booking import Booking  # noqa: E402, F401
from app.models.saved_listing import SavedListing  # noqa: E402, F401
from app.models.user import User  # noqa: E402, F401
