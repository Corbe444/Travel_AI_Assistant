"""Simulated bookings and server-owned pending confirmation snapshots."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.itinerary import ItineraryProposal
from app.schemas.persisted_itinerary import ItinerarySummary, PersistedItinerary


class PendingBooking(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    itinerary_id: int = Field(gt=0)
    proposal: ItineraryProposal
    confirmation_code: str = Field(pattern=r"^[0-9a-f]{12}$")

    @property
    def confirmation_message(self):
        return f"Confermo la prenotazione dell'itinerario {self.itinerary_id}, codice {self.confirmation_code}."


class BookingReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    booking_id: int = Field(gt=0)
    itinerary_id: int = Field(gt=0)
    confirmation_message: str


class BookingPreview(BaseModel):
    itinerary_id: int
    proposal: ItineraryProposal
    confirmation_message: str
    simulated: Literal[True] = True


class BookingSummary(BaseModel):
    booking_id: int
    status: Literal["confirmed"]
    created_at: datetime
    itinerary: ItinerarySummary
    simulated: Literal[True] = True


class BookingDetail(BookingSummary):
    itinerary: PersistedItinerary


class BookingPage(BaseModel):
    items: list[BookingSummary]
    total: int
    limit: int
    offset: int


class BookingProblem(BaseModel):
    code: Literal["selection_required", "confirmation_required", "proposal_changed", "price_changed",
                  "resources_unavailable", "departure_passed", "already_booked"]
    message: str
