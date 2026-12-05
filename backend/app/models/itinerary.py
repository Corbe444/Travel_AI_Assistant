from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Date, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from .booking import Booking
    from .city import City
    from .conversation import Conversation
    from .itinerary_activity import ItineraryActivity
    from .itinerary_flight import ItineraryFlight
    from .itinerary_hotel import ItineraryHotel
    from .user import User


class Itinerary(Base):
    __tablename__ = "itineraries"
    __table_args__ = (
        CheckConstraint("end_date > start_date", name="ck_itineraries_dates"),
        CheckConstraint("travelers > 0", name="ck_itineraries_travelers"),
        CheckConstraint("total_price >= 0", name="ck_itineraries_total_price"),
        CheckConstraint(
            "status IN ('proposed', 'booked', 'superseded', 'unavailable')",
            name="ck_itineraries_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id"), index=True
    )
    city_id: Mapped[int] = mapped_column(ForeignKey("cities.id"), index=True)
    start_date: Mapped[date] = mapped_column(Date, index=True)
    end_date: Mapped[date] = mapped_column(Date)
    travelers: Mapped[int] = mapped_column()
    total_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    status: Mapped[str] = mapped_column(
        String(50), default="proposed", server_default="proposed", index=True
    )

    user: Mapped[User] = relationship(back_populates="itineraries")
    conversation: Mapped[Conversation] = relationship(back_populates="itineraries")
    city: Mapped[City] = relationship(back_populates="itineraries")
    itinerary_flights: Mapped[list[ItineraryFlight]] = relationship(
        back_populates="itinerary", passive_deletes="all"
    )
    itinerary_hotels: Mapped[list[ItineraryHotel]] = relationship(
        back_populates="itinerary", passive_deletes="all"
    )
    itinerary_activities: Mapped[list[ItineraryActivity]] = relationship(
        back_populates="itinerary", passive_deletes="all"
    )
    booking: Mapped[Booking | None] = relationship(
        back_populates="itinerary", uselist=False, passive_deletes="all"
    )
