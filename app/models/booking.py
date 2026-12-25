"""Booking request and rental lifecycle model."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import Enum

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.security import utcnow


class BookingStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    HANDED_OVER = "handed_over"
    RETURNED = "returned"


STATUS_LABELS: dict[str, str] = {
    BookingStatus.PENDING.value: "Pending",
    BookingStatus.APPROVED.value: "Approved",
    BookingStatus.REJECTED.value: "Rejected",
    BookingStatus.HANDED_OVER.value: "Handed Over",
    BookingStatus.RETURNED.value: "Returned",
}

BLOCKING_BOOKING_STATUSES: tuple[str, ...] = (
    BookingStatus.APPROVED.value,
    BookingStatus.HANDED_OVER.value,
)

ALLOWED_STATUS_TRANSITIONS: dict[str, tuple[str, ...]] = {
    BookingStatus.PENDING.value: (BookingStatus.APPROVED.value, BookingStatus.REJECTED.value),
    BookingStatus.APPROVED.value: (BookingStatus.HANDED_OVER.value,),
    BookingStatus.HANDED_OVER.value: (BookingStatus.RETURNED.value,),
    BookingStatus.REJECTED.value: (),
    BookingStatus.RETURNED.value: (),
}


class Booking(Base):
    __tablename__ = "bookings"
    __table_args__ = (
        CheckConstraint("end_date > start_date", name="ck_bookings_valid_date_range"),
        CheckConstraint("rental_duration >= 1", name="ck_bookings_duration_positive"),
        CheckConstraint("total_price >= 0", name="ck_bookings_total_non_negative"),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'handed_over', 'returned')",
            name="ck_bookings_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    listing_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("listings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    renter_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    end_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    rental_duration: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_rate_snapshot: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    total_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=BookingStatus.PENDING.value, index=True
    )
    renter_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    listing: Mapped[Listing] = relationship("Listing", back_populates="bookings")
    renter: Mapped[User] = relationship("User", back_populates="bookings")
    events: Mapped[list[BookingEvent]] = relationship(
        "BookingEvent",
        back_populates="booking",
        cascade="all, delete-orphan",
        order_by="BookingEvent.event_at.asc(), BookingEvent.id.asc()",
    )

    @property
    def status_label(self) -> str:
        return STATUS_LABELS.get(self.status, self.status.replace("_", " ").title())

    @property
    def can_approve(self) -> bool:
        return self.status == BookingStatus.PENDING.value

    @property
    def can_reject(self) -> bool:
        return self.status == BookingStatus.PENDING.value

    @property
    def can_handover(self) -> bool:
        return self.status == BookingStatus.APPROVED.value

    @property
    def can_return(self) -> bool:
        return self.status == BookingStatus.HANDED_OVER.value


from app.models.booking_event import BookingEvent  # noqa: E402, F401
from app.models.listing import Listing  # noqa: E402, F401
from app.models.user import User  # noqa: E402, F401
