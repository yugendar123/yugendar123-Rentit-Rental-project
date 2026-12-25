"""Audit trail model recording every booking lifecycle event."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.security import utcnow


class BookingEvent(Base):
    __tablename__ = "booking_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    booking_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("bookings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    changed_by: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    event_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)

    booking: Mapped[Booking] = relationship("Booking", back_populates="events")
    actor: Mapped[User | None] = relationship("User")

    @property
    def event_label(self) -> str:
        labels = {
            "requested": "Booking Requested",
            "approved": "Approved by Owner",
            "rejected": "Rejected by Owner",
            "handed_over": "Item Handed Over",
            "returned": "Item Returned",
        }
        return labels.get(self.event_type, self.event_type.replace("_", " ").title())


from app.models.booking import Booking  # noqa: E402, F401
from app.models.user import User  # noqa: E402, F401
