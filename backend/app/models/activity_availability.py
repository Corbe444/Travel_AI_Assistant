from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from .activity import Activity
    from .itinerary_activity import ItineraryActivity


class ActivityAvailability(Base):
    __tablename__ = "activity_availability"
    __table_args__ = (
        UniqueConstraint(
            "activity_id", "start_at", name="uq_activity_availability_activity_start"
        ),
        CheckConstraint("price >= 0", name="ck_activity_availability_price"),
        CheckConstraint("available_slots >= 0", name="ck_activity_availability_slots"),
        CheckConstraint("end_at > start_at", name="ck_activity_availability_times"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # The composite UNIQUE index already covers lookups by activity_id.
    activity_id: Mapped[int] = mapped_column(ForeignKey("activities.id"))
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    available_slots: Mapped[int] = mapped_column()

    activity: Mapped[Activity] = relationship(back_populates="availabilities")
    itinerary_activities: Mapped[list[ItineraryActivity]] = relationship(
        back_populates="availability", passive_deletes="all"
    )
