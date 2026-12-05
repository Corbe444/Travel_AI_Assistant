from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from .airport import Airport
    from .itinerary_flight import ItineraryFlight


class Flight(Base):
    __tablename__ = "flights"
    __table_args__ = (
        CheckConstraint("price >= 0", name="ck_flights_price"),
        CheckConstraint("available_seats >= 0", name="ck_flights_available_seats"),
        CheckConstraint(
            "departure_airport_id <> arrival_airport_id",
            name="ck_flights_distinct_airports",
        ),
        CheckConstraint("arrival_at > departure_at", name="ck_flights_times"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    departure_airport_id: Mapped[int] = mapped_column(
        ForeignKey("airports.id"), index=True
    )
    arrival_airport_id: Mapped[int] = mapped_column(
        ForeignKey("airports.id"), index=True
    )
    departure_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    arrival_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    available_seats: Mapped[int] = mapped_column()

    departure_airport: Mapped[Airport] = relationship(
        back_populates="departure_flights", foreign_keys=[departure_airport_id]
    )
    arrival_airport: Mapped[Airport] = relationship(
        back_populates="arrival_flights", foreign_keys=[arrival_airport_id]
    )
    itinerary_flights: Mapped[list[ItineraryFlight]] = relationship(
        back_populates="flight", passive_deletes="all"
    )
