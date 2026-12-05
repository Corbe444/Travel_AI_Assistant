"""Pure planning over immutable snapshots; no database or random operations.

Flight pairs are indexed by city, return airport and destination-local date.
Each pair/hotel is evaluated with a bounded activity beam. A suffix of minimum
daily costs reserves enough money for every remaining day before upgrades.
The beam preserves feasibility but is an approximation of the best ranking.
"""

from collections import defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from heapq import nsmallest
from zoneinfo import ZoneInfo

from app.schemas.candidates import (
    ActivitySlotData, AirportData, DestinationData, FlightData, HotelData,
    NightData, PlanningData,
)
from app.schemas.itinerary import (
    ActivityProposal, AirportSummary, CostBreakdown, DayPlan, DestinationSummary,
    FlightProposal, HotelProposal, ItineraryProposal, NightProposal,
    PlanningIssue, PlanningResult, SearchDiagnostics,
)
from app.schemas.preferences import TravelPreferences

UTC = timezone.utc
ZERO = Decimal("0.00")
RelevanceScorer = Callable[[ActivitySlotData, TravelPreferences], Decimal]


def category_relevance(activity: ActivitySlotData, preferences: TravelPreferences) -> Decimal:
    """Category coverage has priority over the replaceable numerical relevance score."""
    return Decimal(int(activity.category in preferences.activity_preferences))


def utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Sono richiesti datetime con timezone, incluso now.")
    return value.astimezone(UTC)


def calendar_days(start: date, end: date) -> tuple[date, ...]:
    """Inclusive local calendar days."""
    return tuple(start + timedelta(days=i) for i in range((end - start).days + 1))


@dataclass(frozen=True)
class PlannerConfig:
    arrival_buffer: timedelta = timedelta(hours=2)
    departure_buffer: timedelta = timedelta(hours=2)
    max_flight_pairs: int = 2000
    max_hotel_combinations: int = 10000
    activity_beam_width: int = 64
    repeat_activity_penalty: Decimal = Decimal("0.15")
    diversify_proposals: bool = True
    proposal_diversity_tolerance: Decimal = Decimal("0.10")
    proposal_candidate_limit: int = 24

    def __post_init__(self) -> None:
        if self.arrival_buffer < timedelta(0) or self.departure_buffer < timedelta(0):
            raise ValueError("I margini temporali non possono essere negativi.")
        if min(self.max_flight_pairs, self.max_hotel_combinations, self.activity_beam_width) < 1:
            raise ValueError("I limiti di ricerca devono essere positivi.")
        for field in ("repeat_activity_penalty", "proposal_diversity_tolerance"):
            try:
                value = Decimal(str(getattr(self, field)))
                if not value.is_finite() or value < ZERO:
                    raise ValueError()
            except Exception:
                raise ValueError("Le penalita e tolleranze devono essere finite e non negative.") from None
            object.__setattr__(self, field, value)
        if self.proposal_candidate_limit < 3:
            raise ValueError("Il pool deve poter contenere almeno tre proposte.")


@dataclass(frozen=True)
class FlightPair:
    destination: DestinationData
    outbound: FlightData
    inbound: FlightData
    start: date
    end: date


@dataclass(frozen=True)
class ActivitySchedule:
    slots: tuple[ActivitySlotData, ...] = ()
    cost: Decimal = ZERO
    relevant_days: int = 0
    activity_ids: frozenset[int] = frozenset()
    relevance_score: Decimal = ZERO
    repetition_penalty: Decimal = ZERO


def rank_key(proposal: ItineraryProposal) -> tuple:
    return (
        -proposal.relevant_activity_days, -(proposal.relevance_score - proposal.repetition_penalty),
        -proposal.activity_variety,
        proposal.costs.total, -proposal.hotel.stars,
        proposal.destination.city_id, proposal.start_date,
        proposal.outbound_flight.departure_at, proposal.outbound_flight.flight_id,
        proposal.return_flight.flight_id, proposal.hotel.hotel_id,
        tuple(day.activity.availability_id for day in proposal.days),
    )


class ItineraryPlanner:
    def __init__(
        self, config: PlannerConfig | None = None,
        relevance: RelevanceScorer = category_relevance,
    ):
        self.config = config or PlannerConfig()
        self.relevance = relevance

    def flight_pairs(
        self, preferences: TravelPreferences, data: PlanningData, now: datetime,
    ) -> Iterator[FlightPair]:
        destinations = {d.id: d for d in data.destinations if d.country == preferences.country}
        arrivals = {a.id: d for d in destinations.values() for a in d.airports}
        returns: dict[tuple[int, int, date], list[FlightData]] = defaultdict(list)
        outbounds: list[FlightData] = []
        for flight in data.flights:
            if (utc(flight.departure_at) <= now or utc(flight.arrival_at) <= utc(flight.departure_at)
                    or flight.available_seats < preferences.travelers or flight.price < ZERO
                    or flight.departure_airport.id == flight.arrival_airport.id):
                continue
            if flight.arrival_airport.code == preferences.departure_airport:
                destination = arrivals.get(flight.departure_airport.id)
                if destination is not None:
                    local_day = flight.departure_at.astimezone(ZoneInfo(destination.timezone)).date()
                    returns[(destination.id, flight.arrival_airport.id, local_day)].append(flight)
            if (flight.departure_airport.code == preferences.departure_airport
                    and flight.arrival_airport.id in arrivals):
                zone = ZoneInfo(flight.departure_airport.timezone)
                local_departure = flight.departure_at.astimezone(zone)
                if (local_departure.year, local_departure.month) == (preferences.year, preferences.month):
                    outbounds.append(flight)
        for outbound in outbounds:
            destination = arrivals[outbound.arrival_airport.id]
            start = outbound.arrival_at.astimezone(ZoneInfo(destination.timezone)).date()
            end = start + timedelta(days=preferences.duration_days - 1)
            for inbound in returns[(destination.id, outbound.departure_airport.id, end)]:
                if utc(inbound.departure_at) > utc(outbound.arrival_at):
                    yield FlightPair(destination, outbound, inbound, start, end)

    def _daily_activities(
        self, pair: FlightPair, indexed: dict[tuple[int, date], list[ActivitySlotData]],
    ) -> tuple[tuple[ActivitySlotData, ...], ...]:
        zone = ZoneInfo(pair.destination.timezone)
        earliest = utc(pair.outbound.arrival_at) + self.config.arrival_buffer
        latest = utc(pair.inbound.departure_at) - self.config.departure_buffer
        result = []
        for day in calendar_days(pair.start, pair.end):
            lower = max(utc(datetime.combine(day, time.min, zone)), earliest)
            upper = min(utc(datetime.combine(day + timedelta(days=1), time.min, zone)), latest)
            result.append(tuple(slot for slot in indexed.get((pair.destination.id, day), ())
                                if utc(slot.start_at) >= lower and utc(slot.end_at) <= upper))
        return tuple(result)

    def _stay(
        self, hotel: HotelData, nights: dict[date, NightData], pair: FlightPair, travelers: int,
    ) -> tuple[int, tuple[NightData, ...], Decimal] | None:
        if hotel.room_capacity < 1:
            return None
        rooms = (travelers + hotel.room_capacity - 1) // hotel.room_capacity
        wanted = calendar_days(pair.start, pair.end)[:-1]
        selected = tuple(nights[day] for day in wanted if day in nights)
        if len(selected) != len(wanted) or any(n.available_rooms < rooms or n.price < ZERO for n in selected):
            return None
        cost = sum((n.price * rooms for n in selected), ZERO)
        return rooms, selected, cost

    def _select_activities(
        self, daily: tuple[tuple[ActivitySlotData, ...], ...],
        preferences: TravelPreferences, budget: Decimal,
    ) -> tuple[ActivitySchedule | None, bool]:
        options = [tuple((slot, slot.price * preferences.travelers,
                          category_relevance(slot, preferences) > ZERO,
                          self.relevance(slot, preferences)) for slot in day) for day in daily]
        suffix = [ZERO] * (len(options) + 1)
        for i in range(len(options) - 1, -1, -1):
            suffix[i] = suffix[i + 1] + min(cost for _, cost, _, _ in options[i])
        if suffix[0] > budget:
            return None, False
        states = [ActivitySchedule()]
        pruned = False
        for i, day in enumerate(options):
            expanded = []
            for state in states:
                for slot, price, relevant, score in day:
                    if state.cost + price + suffix[i + 1] <= budget:
                        expanded.append(ActivitySchedule(
                            state.slots + (slot,), state.cost + price,
                            state.relevant_days + int(relevant),
                            state.activity_ids | {slot.activity_id},
                            state.relevance_score + score,
                            state.repetition_penalty + (self.config.repeat_activity_penalty
                                if slot.activity_id in state.activity_ids else ZERO),
                        ))
            key = lambda state: (-state.relevant_days, -(state.relevance_score - state.repetition_penalty),
                                 -len(state.activity_ids), state.cost,
                                 tuple(slot.id for slot in state.slots))
            pruned |= len(expanded) > self.config.activity_beam_width
            states = nsmallest(self.config.activity_beam_width, expanded, key=key)
        return states[0], pruned

    @staticmethod
    def _activity_signature(proposal):
        return frozenset(day.activity.activity_id for day in proposal.days)

    def _retain_proposals(self, candidates, proposal):
        ordered = sorted([*candidates, proposal], key=rank_key)
        if not self.config.diversify_proposals:
            return ordered[:3]
        # Hotel/date variants must not fill the whole pool with one activity set.
        counts = defaultdict(int)
        retained = []
        for candidate in ordered:
            signature = self._activity_signature(candidate)
            if counts[signature] < 3:
                counts[signature] += 1
                retained.append(candidate)
            if len(retained) == self.config.proposal_candidate_limit:
                break
        return retained

    def _diversify(self, candidates):
        if not self.config.diversify_proposals or len(candidates) <= 3:
            return candidates[:3]
        remaining = list(candidates)
        selected = [remaining.pop(0)]
        covered = set(self._activity_signature(selected[0]))
        while remaining and len(selected) < 3:
            best = remaining[0]
            margin = self.config.proposal_diversity_tolerance * len(best.days)
            score_floor = best.relevance_score - best.repetition_penalty - margin
            comparable = [proposal for proposal in remaining
                          if proposal.relevant_activity_days == best.relevant_activity_days
                          and proposal.relevance_score - proposal.repetition_penalty >= score_floor]
            chosen = min(comparable, key=lambda proposal: (
                -len(self._activity_signature(proposal) - covered), rank_key(proposal)))
            selected.append(chosen)
            covered.update(self._activity_signature(chosen))
            remaining.remove(chosen)
        # Stable public order still follows the same per-proposal ranking key.
        return sorted(selected, key=rank_key)

    def plan(
        self, preferences: TravelPreferences, data: PlanningData, *, now: datetime | None = None,
    ) -> PlanningResult:
        instant = utc(now if now is not None else datetime.now(UTC))
        if not data.destinations:
            return self._failure("no_destinations", "Nessuna destinazione con risorse turistiche in catalogo.")
        if any(d.timezone is None or any(a.timezone is None for a in d.airports) for d in data.destinations):
            return self._failure("timezone_unavailable", "Fuso orario della destinazione non presente nel catalogo.")
        if any(f.departure_airport.timezone is None or f.arrival_airport.timezone is None for f in data.flights):
            return self._failure("timezone_unavailable", "Fuso orario aeroportuale non presente nel catalogo.")

        pairs = nsmallest(self.config.max_flight_pairs + 1, self.flight_pairs(preferences, data, instant),
                          key=lambda p: (p.outbound.price + p.inbound.price,
                                         utc(p.outbound.departure_at), p.outbound.id, p.inbound.id))
        limited = len(pairs) > self.config.max_flight_pairs
        pairs = pairs[:self.config.max_flight_pairs]
        if not pairs:
            return self._failure("flights_unavailable", "Nessuna coppia di voli A/R con date e posti compatibili.")

        hotels: dict[int, list[HotelData]] = defaultdict(list)
        hotel_nights = {h.id: {night.date: night for night in h.nights} for h in data.hotels}
        for hotel in sorted(data.hotels, key=lambda h: h.id):
            hotels[hotel.city_id].append(hotel)
        zones = {d.id: ZoneInfo(d.timezone) for d in data.destinations}
        activities: dict[tuple[int, date], list[ActivitySlotData]] = defaultdict(list)
        for slot in sorted(data.activities, key=lambda s: (s.price, utc(s.start_at), s.id)):
            if (slot.city_id in zones and slot.available_slots >= preferences.travelers
                    and slot.price >= ZERO and utc(slot.end_at) > utc(slot.start_at)):
                day = slot.start_at.astimezone(zones[slot.city_id]).date()
                activities[(slot.city_id, day)].append(slot)

        best: list[ItineraryProposal] = []
        saw_hotel = saw_complete_inventory = activity_pruned = False
        pair_count = hotel_count = 0
        for pair in pairs:
            pair_count += 1
            daily = self._daily_activities(pair, activities)
            has_daily_activities = all(daily)
            for hotel in hotels[pair.destination.id]:
                stay = self._stay(hotel, hotel_nights[hotel.id], pair, preferences.travelers)
                if stay is None:
                    continue
                if hotel_count == self.config.max_hotel_combinations:
                    limited = True
                    break
                hotel_count += 1
                saw_hotel = True
                if not has_daily_activities:
                    continue
                saw_complete_inventory = True
                rooms, nights, hotel_cost = stay
                flight_cost = (pair.outbound.price + pair.inbound.price) * preferences.travelers
                residual = preferences.total_budget - flight_cost - hotel_cost
                schedule, pruned = self._select_activities(daily, preferences, residual)
                activity_pruned |= pruned
                if schedule is None:
                    continue
                proposal = self._proposal(preferences, pair, hotel, rooms, nights,
                                          flight_cost, hotel_cost, schedule)
                self._validate(proposal, preferences)
                best = self._retain_proposals(best, proposal)
            if hotel_count == self.config.max_hotel_combinations and limited:
                break

        selected = self._diversify(best)
        diagnostics = SearchDiagnostics(
            flight_pairs_considered=pair_count, hotel_combinations_considered=hotel_count,
            combination_limit_reached=limited, activity_search_pruned=activity_pruned,
            proposal_candidates_retained=len(best), proposal_diversified=selected != best[:3],
        )
        if limited:
            issues = [PlanningIssue(code="search_limit_reached",
                                   message="Limite di combinazioni raggiunto; ricerca non esaustiva.")]
        elif best:
            issues = []
        elif not saw_hotel:
            issues = [PlanningIssue(code="hotels_unavailable",
                                   message="Nessun albergo copre tutte le notti con le camere richieste.")]
        elif not saw_complete_inventory:
            issues = [PlanningIssue(code="activities_unavailable",
                                   message="Nessuna combinazione con albergo offre attività compatibili ogni giorno.")]
        else:
            issues = [PlanningIssue(code="budget_insufficient",
                                   message="Tutte le combinazioni complete verificate superano il budget.")]
        return PlanningResult(itineraries=selected, issues=issues, diagnostics=diagnostics)

    @staticmethod
    def _failure(code: str, message: str) -> PlanningResult:
        return PlanningResult(issues=[PlanningIssue(code=code, message=message)])

    @staticmethod
    def _flight_proposal(flight: FlightData, travelers: int) -> FlightProposal:
        def airport(data: AirportData) -> AirportSummary:
            return AirportSummary(airport_id=data.id, city_id=data.city_id, name=data.name, code=data.code)
        return FlightProposal(
            flight_id=flight.id, departure_airport=airport(flight.departure_airport),
            arrival_airport=airport(flight.arrival_airport),
            departure_at=flight.departure_at.astimezone(ZoneInfo(flight.departure_airport.timezone)),
            arrival_at=flight.arrival_at.astimezone(ZoneInfo(flight.arrival_airport.timezone)),
            passengers=travelers, price_per_passenger=flight.price, total_price=flight.price * travelers,
        )

    def _proposal(
        self, preferences: TravelPreferences, pair: FlightPair, hotel: HotelData,
        rooms: int, nights: tuple[NightData, ...], flight_cost: Decimal,
        hotel_cost: Decimal, schedule: ActivitySchedule,
    ) -> ItineraryProposal:
        zone = ZoneInfo(pair.destination.timezone)
        total = flight_cost + hotel_cost + schedule.cost
        return ItineraryProposal(
            destination=DestinationSummary(city_id=pair.destination.id, name=pair.destination.name,
                                           country=pair.destination.country, timezone=pair.destination.timezone),
            start_date=pair.start, end_date=pair.end, travelers=preferences.travelers,
            total_budget=preferences.total_budget,
            outbound_flight=self._flight_proposal(pair.outbound, preferences.travelers),
            return_flight=self._flight_proposal(pair.inbound, preferences.travelers),
            hotel=HotelProposal(
                hotel_id=hotel.id, name=hotel.name, description=hotel.description, stars=hotel.stars,
                room_capacity=hotel.room_capacity, rooms=rooms,
                nights=[NightProposal(availability_id=n.id, date=n.date, price_per_room=n.price,
                                      rooms=rooms, total_price=n.price * rooms) for n in nights],
            ),
            days=[DayPlan(date=slot.start_at.astimezone(zone).date(), activity=ActivityProposal(
                availability_id=slot.id, activity_id=slot.activity_id, name=slot.name,
                description=slot.description, category=slot.category, target_audience=slot.target_audience,
                start_at=slot.start_at.astimezone(zone), end_at=slot.end_at.astimezone(zone),
                participants=preferences.travelers, price_per_participant=slot.price,
                total_price=slot.price * preferences.travelers,
            )) for slot in schedule.slots],
            costs=CostBreakdown(flights=flight_cost, hotels=hotel_cost, activities=schedule.cost,
                                total=total, remaining_budget=preferences.total_budget - total),
            relevant_activity_days=schedule.relevant_days, activity_variety=len(schedule.activity_ids),
            relevance_score=schedule.relevance_score,
            repetition_penalty=schedule.repetition_penalty,
        )

    def _validate(self, proposal: ItineraryProposal, preferences: TravelPreferences) -> None:
        """Last consistency check over the complete proposal before returning it."""
        days = calendar_days(proposal.start_date, proposal.end_date)
        costs = proposal.costs
        intervals = [(utc(day.activity.start_at), utc(day.activity.end_at)) for day in proposal.days]
        valid = (
            len(days) == preferences.duration_days
            and tuple(day.date for day in proposal.days) == days
            and tuple(n.date for n in proposal.hotel.nights) == days[:-1]
            and proposal.hotel.rooms * proposal.hotel.room_capacity >= preferences.travelers
            and all(a_end <= b_start for (_, a_end), (b_start, _) in zip(intervals, intervals[1:]))
            and intervals[0][0] >= utc(proposal.outbound_flight.arrival_at) + self.config.arrival_buffer
            and intervals[-1][1] <= utc(proposal.return_flight.departure_at) - self.config.departure_buffer
            and costs.flights == proposal.outbound_flight.total_price + proposal.return_flight.total_price
            and costs.hotels == sum((n.total_price for n in proposal.hotel.nights), ZERO)
            and costs.activities == sum((d.activity.total_price for d in proposal.days), ZERO)
            and costs.total == costs.flights + costs.hotels + costs.activities
            and costs.remaining_budget == preferences.total_budget - costs.total
            and costs.remaining_budget >= ZERO
        )
        if not valid:
            raise ValueError("La proposta generata non supera la verifica di coerenza.")
