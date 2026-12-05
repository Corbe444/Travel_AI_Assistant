from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from .hotel_availability import HotelAvailability
    from .itinerary import Itinerary


class ItineraryHotel(Base):
    __tablename__ = "itinerary_hotels"
    __table_args__ = (
        UniqueConstraint(
            "itinerary_id", "availability_id",
            name="uq_itinerary_hotels_itinerary_availability",
        ),
        CheckConstraint("rooms > 0", name="ck_itinerary_hotels_rooms"),
        CheckConstraint("price_snapshot >= 0", name="ck_itinerary_hotels_price"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    itinerary_id: Mapped[int] = mapped_column(ForeignKey("itineraries.id"))
    availability_id: Mapped[int] = mapped_column(
        ForeignKey("hotel_availability.id"), index=True
    )
    rooms: Mapped[int] = mapped_column()
    price_snapshot: Mapped[Decimal] = mapped_column(Numeric(12, 2))

    itinerary: Mapped[Itinerary] = relationship(back_populates="itinerary_hotels")
    availability: Mapped[HotelAvailability] = relationship(back_populates="itinerary_hotels")
