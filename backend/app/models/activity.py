from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from .activity_availability import ActivityAvailability
    from .city import City


class Activity(Base):
    __tablename__ = "activities"

    id: Mapped[int] = mapped_column(primary_key=True)
    city_id: Mapped[int] = mapped_column(ForeignKey("cities.id"), index=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(100), index=True)
    target_audience: Mapped[str] = mapped_column(String(100), index=True)

    city: Mapped[City] = relationship(back_populates="activities")
    availabilities: Mapped[list[ActivityAvailability]] = relationship(
        back_populates="activity", passive_deletes="all"
    )
