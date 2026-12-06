"""Relational snapshots, separate from read-only planner output."""

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from app.schemas.itinerary import (
    ActivityProposal, DayPlan, DestinationSummary, FlightProposal, HotelProposal, ItineraryProposal,
)

ItineraryStatus = Literal["proposed", "superseded", "unavailable", "booked"]


class SavedProposal(ItineraryProposal):
    itinerary_id: int
    status: Literal["proposed"] = "proposed"


class PersistedCosts(BaseModel):
    flights: Decimal
    hotels: Decimal
    activities: Decimal
    total: Decimal


class ItinerarySummary(BaseModel):
    itinerary_id: int
    conversation_id: int
    status: ItineraryStatus
    destination: DestinationSummary
    start_date: date
    end_date: date
    travelers: int
    total_price: Decimal


class PersistedItinerary(ItinerarySummary):
    outbound_flight: FlightProposal
    return_flight: FlightProposal
    hotel: HotelProposal
    days: list[DayPlan]
    costs: PersistedCosts
    prices_are_snapshots: Literal[True] = True
    catalog_information_is_current: Literal[True] = True


class ItineraryPage(BaseModel):
    items: list[ItinerarySummary]
    total: int
    limit: int
    offset: int
