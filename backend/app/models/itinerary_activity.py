from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from .activity_availability import ActivityAvailability
    from .itinerary import Itinerary


class ItineraryActivity(Base):
    __tablename__ = "itinerary_activities"
    __table_args__ = (
        UniqueConstraint(
            "itinerary_id", "availability_id",
            name="uq_itinerary_activities_itinerary_availability",
        ),
        CheckConstraint("participants > 0", name="ck_itinerary_activities_participants"),
        CheckConstraint("price_snapshot >= 0", name="ck_itinerary_activities_price"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    itinerary_id: Mapped[int] = mapped_column(ForeignKey("itineraries.id"))
    availability_id: Mapped[int] = mapped_column(
        ForeignKey("activity_availability.id"), index=True
    )
    participants: Mapped[int] = mapped_column()
    price_snapshot: Mapped[Decimal] = mapped_column(Numeric(12, 2))

    itinerary: Mapped[Itinerary] = relationship(back_populates="itinerary_activities")
    availability: Mapped[ActivityAvailability] = relationship(
        back_populates="itinerary_activities"
    )
