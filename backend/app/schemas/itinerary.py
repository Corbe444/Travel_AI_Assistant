from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.schemas.semantic import RetrievedActivity


class ProposalModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class DestinationSummary(ProposalModel):
    city_id: int
    name: str
    country: str
    timezone: str


class AirportSummary(ProposalModel):
    airport_id: int
    city_id: int
    name: str
    code: str


class FlightProposal(ProposalModel):
    flight_id: int
    departure_airport: AirportSummary
    arrival_airport: AirportSummary
    departure_at: AwareDatetime
    arrival_at: AwareDatetime
    passengers: int
    price_per_passenger: Decimal
    total_price: Decimal


class NightProposal(ProposalModel):
    availability_id: int
    date: date
    price_per_room: Decimal
    rooms: int
    total_price: Decimal


class HotelProposal(ProposalModel):
    hotel_id: int
    name: str
    description: str
    stars: int
    room_capacity: int
    rooms: int
    nights: list[NightProposal]


class ActivityProposal(ProposalModel):
    availability_id: int
    activity_id: int
    name: str
    description: str
    category: str
    target_audience: str
    start_at: AwareDatetime
    end_at: AwareDatetime
    participants: int
    price_per_participant: Decimal
    total_price: Decimal


class DayPlan(ProposalModel):
    date: date
    activity: ActivityProposal


class CostBreakdown(ProposalModel):
    flights: Decimal
    hotels: Decimal
    activities: Decimal
    total: Decimal
    remaining_budget: Decimal


class ItineraryProposal(ProposalModel):
    destination: DestinationSummary
    start_date: date
    end_date: date
    travelers: int
    total_budget: Decimal
    outbound_flight: FlightProposal
    return_flight: FlightProposal
    hotel: HotelProposal
    days: list[DayPlan]
    costs: CostBreakdown
    relevant_activity_days: int
    activity_variety: int
    relevance_score: Decimal = Decimal("0")
    repetition_penalty: Decimal = Decimal("0")


FailureCode = Literal[
    "unknown_country", "unknown_airport", "invalid_categories", "timezone_unavailable",
    "no_destinations", "flights_unavailable", "hotels_unavailable",
    "activities_unavailable", "budget_insufficient", "search_limit_reached",
]


class PlanningIssue(ProposalModel):
    code: FailureCode
    message: str


class SearchDiagnostics(ProposalModel):
    flight_pairs_considered: int = 0
    hotel_combinations_considered: int = 0
    combination_limit_reached: bool = False
    activity_search_pruned: bool = False
    semantic_status: Literal["not_requested", "applied", "fallback"] = "not_requested"
    semantic_candidates: int = 0
    semantic_matches: int = 0
    semantic_fallback_reason: Literal["index_unavailable", "incompatible_index", "incomplete_index", "embedding_error"] | None = None
    proposal_candidates_retained: int = 0
    proposal_diversified: bool = False


class PlanningResult(ProposalModel):
    itineraries: list[ItineraryProposal] = Field(default_factory=list, max_length=3)
    issues: list[PlanningIssue] = Field(default_factory=list)
    diagnostics: SearchDiagnostics = Field(default_factory=SearchDiagnostics)
    synthetic_catalog: bool = True
    retrieved_activities: list[RetrievedActivity] = Field(default_factory=list)
