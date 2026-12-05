from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from .activity import Activity
    from .airport import Airport
    from .country import Country
    from .hotel import Hotel
    from .itinerary import Itinerary


class City(Base):
    __tablename__ = "cities"

    id: Mapped[int] = mapped_column(primary_key=True)
    country_id: Mapped[int] = mapped_column(ForeignKey("countries.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), index=True)

    country: Mapped[Country] = relationship(back_populates="cities")
    airports: Mapped[list[Airport]] = relationship(
        back_populates="city", passive_deletes="all"
    )
    hotels: Mapped[list[Hotel]] = relationship(
        back_populates="city", passive_deletes="all"
    )
    activities: Mapped[list[Activity]] = relationship(
        back_populates="city", passive_deletes="all"
    )
    itineraries: Mapped[list[Itinerary]] = relationship(
        back_populates="city", passive_deletes="all"
    )
