"""Request validation and batched reads; transaction ownership stays with caller."""

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.repositories.activity_repository import ActivityRepository
from app.repositories.destination_repository import DestinationRepository
from app.repositories.flight_repository import FlightRepository
from app.repositories.hotel_repository import HotelRepository
from app.schemas.candidates import PlanningData
from app.schemas.itinerary import PlanningIssue, PlanningResult
from app.schemas.preferences import TravelPreferences
from app.services.itinerary_planner import ItineraryPlanner, utc
from app.services.semantic_search_service import SemanticSearchService


class ItineraryService:
    def __init__(self, session: Session, planner: ItineraryPlanner | None = None,
                 *, semantic_search: SemanticSearchService | None = None):
        self.session = session
        self.planner = planner or ItineraryPlanner()
        self.semantic_search = semantic_search
        self.destinations = DestinationRepository(session)
        self.flights = FlightRepository(session)
        self.hotels = HotelRepository(session)
        self.activities = ActivityRepository(session)

    def generate(self, preferences: TravelPreferences, *, now: datetime | None = None,
                 text_preferences: tuple[str, ...] = ()) -> PlanningResult:
        instant = utc(now if now is not None else datetime.now(timezone.utc))
        # Also prevent accidental flushing if a caller supplies a dirty session.
        with self.session.no_autoflush:
            return self._generate(preferences, instant, text_preferences)

    def _generate(self, preferences: TravelPreferences, instant: datetime, text_preferences=()) -> PlanningResult:
        country_id = self.destinations.country_id(preferences.country)
        if country_id is None:
            return self._failure("unknown_country", "Nazione non presente nel catalogo.")
        origin = self.destinations.airport(preferences.departure_airport)
        if origin is None:
            return self._failure("unknown_airport", "Aeroporto di partenza non presente nel catalogo.")
        unknown = set(preferences.activity_preferences) - self.activities.categories()
        if unknown:
            return self._failure("invalid_categories", "Categorie senza risorse nel catalogo: " + ", ".join(sorted(unknown)))
        destinations = self.destinations.destinations(country_id, preferences.country)
        if not destinations:
            return self._failure("no_destinations", "Nessuna città con alberghi e attività in catalogo.")
        if (origin.timezone is None or any(d.timezone is None for d in destinations)
                or any(a.timezone is None for d in destinations for a in d.airports)):
            return self._failure("timezone_unavailable", "Fuso orario non presente nel catalogo; nessuna assunzione implicita.")

        zone = ZoneInfo(origin.timezone)
        first = date(preferences.year, preferences.month, 1)
        following = date(first.year + (first.month == 12), first.month % 12 + 1, 1)
        departure_start = datetime.combine(first, time.min, zone)
        departure_end = datetime.combine(following, time.min, zone)
        flights = self.flights.candidates(
            origin, destinations, departure_start, departure_end,
            departure_end + timedelta(days=preferences.duration_days + 2),
            preferences.travelers, instant,
        )
        snapshots = PlanningData(destinations=destinations, flights=flights)
        # Establish the necessary calendar span from actual arrivals, including
        # overnight outbound flights and departures crossing a month boundary.
        zones = {d.id: ZoneInfo(d.timezone) for d in destinations}
        arrival_dates = [f.arrival_at.astimezone(zones[f.arrival_airport.city_id]).date()
                         for f in flights if f.departure_airport.id == origin.id
                         and f.arrival_airport.city_id in zones]
        if not arrival_dates:
            return self.planner.plan(preferences, snapshots, now=instant)
        start = min(arrival_dates)
        end = max(arrival_dates) + timedelta(days=preferences.duration_days)
        city_ids = tuple(zones)
        lower = min(utc(datetime.combine(start, time.min, z)) for z in zones.values())
        upper = max(utc(datetime.combine(end, time.min, z)) for z in zones.values())
        data = PlanningData(
            destinations, flights, self.hotels.candidates(city_ids, start, end),
            self.activities.candidates(city_ids, lower, upper, preferences.travelers),
        )
        if self.semantic_search is None:
            return self.planner.plan(preferences, data, now=instant)
        semantic = self.semantic_search.search(preferences, data.activities, text_preferences)
        planner = self.planner
        if semantic.status == "applied":
            scores = {hit.activity_id: hit.similarity for hit in semantic.hits}
            planner = ItineraryPlanner(self.planner.config,
                relevance=lambda activity, prefs: scores.get(activity.activity_id, Decimal("0")))
        result = planner.plan(preferences, data, now=instant)
        selected = {day.activity.activity_id for trip in result.itineraries for day in trip.days}
        diagnostics = result.diagnostics.model_copy(update={
            "semantic_status": semantic.status, "semantic_candidates": len({s.activity_id for s in data.activities}),
            "semantic_matches": len(semantic.hits), "semantic_fallback_reason": semantic.fallback_reason,
        })
        return result.model_copy(update={"diagnostics": diagnostics,
            "retrieved_activities": [hit for hit in semantic.hits if hit.activity_id in selected]})

    @staticmethod
    def _failure(code: str, message: str) -> PlanningResult:
        return PlanningResult(issues=[PlanningIssue(code=code, message=message)])
