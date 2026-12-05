from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from .flight import Flight
    from .itinerary import Itinerary


class ItineraryFlight(Base):
    __tablename__ = "itinerary_flights"
    __table_args__ = (
        UniqueConstraint(
            "itinerary_id", "direction", name="uq_itinerary_flights_itinerary_direction"
        ),
        CheckConstraint("passengers > 0", name="ck_itinerary_flights_passengers"),
        CheckConstraint("price_snapshot >= 0", name="ck_itinerary_flights_price"),
        CheckConstraint(
            "direction IN ('outbound', 'return')", name="ck_itinerary_flights_direction"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    itinerary_id: Mapped[int] = mapped_column(ForeignKey("itineraries.id"))
    flight_id: Mapped[int] = mapped_column(ForeignKey("flights.id"), index=True)
    passengers: Mapped[int] = mapped_column()
    price_snapshot: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    direction: Mapped[str] = mapped_column(String(10))

    itinerary: Mapped[Itinerary] = relationship(back_populates="itinerary_flights")
    flight: Mapped[Flight] = relationship(back_populates="itinerary_flights")
