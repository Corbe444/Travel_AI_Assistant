from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from .city import City
    from .hotel_availability import HotelAvailability


class Hotel(Base):
    __tablename__ = "hotels"
    __table_args__ = (
        CheckConstraint("stars BETWEEN 1 AND 5", name="ck_hotels_stars"),
        CheckConstraint("room_capacity > 0", name="ck_hotels_room_capacity"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    city_id: Mapped[int] = mapped_column(ForeignKey("cities.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    stars: Mapped[int] = mapped_column()
    room_capacity: Mapped[int] = mapped_column()

    city: Mapped[City] = relationship(back_populates="hotels")
    availabilities: Mapped[list[HotelAvailability]] = relationship(
        back_populates="hotel", passive_deletes="all"
    )
