"""User account model supporting owner, renter, and admin roles."""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from sqlalchemy import Boolean, CheckConstraint, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.security import utcnow


class UserRole(str, Enum):
    OWNER = "owner"
    RENTER = "renter"
    ADMIN = "admin"


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('owner', 'renter', 'admin')", name="ck_users_role"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(180), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default=UserRole.RENTER.value, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)

    owner_profile: Mapped[OwnerProfile | None] = relationship(
        "OwnerProfile", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    renter_profile: Mapped[RenterProfile | None] = relationship(
        "RenterProfile", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    listings: Mapped[list[Listing]] = relationship("Listing", back_populates="owner")
    bookings: Mapped[list[Booking]] = relationship("Booking", back_populates="renter")
    sessions: Mapped[list[UserSession]] = relationship(
        "UserSession", back_populates="user", cascade="all, delete-orphan"
    )
    saved_listings: Mapped[list["SavedListing"]] = relationship(
        "SavedListing", back_populates="user", cascade="all, delete-orphan"
    )

    @property
    def initials(self) -> str:
        parts = [p for p in self.full_name.strip().split() if p]
        if not parts:
            return "U"
        if len(parts) == 1:
            return parts[0][:2].upper()
        return (parts[0][0] + parts[-1][0]).upper()

    @property
    def display_role(self) -> str:
        return self.role.capitalize()


from app.models.booking import Booking  # noqa: E402, F401
from app.models.listing import Listing  # noqa: E402, F401
from app.models.profile import OwnerProfile, RenterProfile  # noqa: E402, F401
from app.models.session import UserSession  # noqa: E402, F401
