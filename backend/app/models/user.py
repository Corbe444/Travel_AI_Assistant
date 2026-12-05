from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from .booking import Booking
    from .conversation import Conversation
    from .itinerary import Itinerary


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    conversations: Mapped[list[Conversation]] = relationship(
        back_populates="user", passive_deletes="all"
    )
    itineraries: Mapped[list[Itinerary]] = relationship(
        back_populates="user", passive_deletes="all"
    )
    bookings: Mapped[list[Booking]] = relationship(
        back_populates="user", passive_deletes="all"
    )
