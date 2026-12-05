from __future__ import annotations

from datetime import date as DateValue
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Date, ForeignKey, Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from .hotel import Hotel
    from .itinerary_hotel import ItineraryHotel


class HotelAvailability(Base):
    __tablename__ = "hotel_availability"
    __table_args__ = (
        UniqueConstraint("hotel_id", "date", name="uq_hotel_availability_hotel_date"),
        CheckConstraint("price_per_night >= 0", name="ck_hotel_availability_price"),
        CheckConstraint("available_rooms >= 0", name="ck_hotel_availability_rooms"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # The composite UNIQUE index already covers lookups by hotel_id.
    hotel_id: Mapped[int] = mapped_column(ForeignKey("hotels.id"))
    date: Mapped[DateValue] = mapped_column(Date, index=True)
    price_per_night: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    available_rooms: Mapped[int] = mapped_column()

    hotel: Mapped[Hotel] = relationship(back_populates="availabilities")
    itinerary_hotels: Mapped[list[ItineraryHotel]] = relationship(
        back_populates="availability", passive_deletes="all"
    )
