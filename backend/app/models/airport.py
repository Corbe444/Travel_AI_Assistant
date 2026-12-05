from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import CHAR, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from .city import City
    from .flight import Flight


class Airport(Base):
    __tablename__ = "airports"

    id: Mapped[int] = mapped_column(primary_key=True)
    city_id: Mapped[int] = mapped_column(ForeignKey("cities.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    iata_code: Mapped[str] = mapped_column(CHAR(3), unique=True)

    city: Mapped[City] = relationship(back_populates="airports")
    departure_flights: Mapped[list[Flight]] = relationship(
        back_populates="departure_airport",
        foreign_keys="Flight.departure_airport_id", passive_deletes="all",
    )
    arrival_flights: Mapped[list[Flight]] = relationship(
        back_populates="arrival_airport",
        foreign_keys="Flight.arrival_airport_id", passive_deletes="all",
    )
