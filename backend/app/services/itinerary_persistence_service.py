"""Validate backend proposals, persist unit snapshots and project relational data."""

from decimal import Decimal
from zoneinfo import ZoneInfo

from app.repositories.destination_repository import AIRPORT_TIMEZONES, CITY_TIMEZONES
from app.repositories.itinerary_repository import ItineraryRepository
from app.schemas.itinerary import (
    ActivityProposal, AirportSummary, DayPlan, DestinationSummary, FlightProposal, HotelProposal, NightProposal,
)
from app.schemas.persisted_itinerary import ItineraryPage, ItinerarySummary, PersistedCosts, PersistedItinerary, SavedProposal
from app.services.itinerary_planner import ItineraryPlanner, calendar_days, utc

ZERO = Decimal("0.00")


class InvalidPersistedItinerary(ValueError):
    pass


class ItineraryCacheConflict(ValueError):
    pass


def unit_money(value):
    if (not isinstance(value, Decimal) or not value.is_finite() or value < ZERO
            or value > Decimal("9999999999.99") or value != value.quantize(Decimal("0.01"))):
        raise InvalidPersistedItinerary("Invalid snapshot amount")


class ItineraryPersistenceService:
    def __init__(self, session):
        self.repository = ItineraryRepository(session)

    @staticmethod
    def destination(city):
        return DestinationSummary(city_id=city.id, name=city.name, country=city.country.iso_code,
            timezone=CITY_TIMEZONES[(city.country.iso_code, city.name)])

    def summary(self, row):
        return ItinerarySummary(itinerary_id=row.id, conversation_id=row.conversation_id, status=row.status,
            destination=self.destination(row.city), start_date=row.start_date, end_date=row.end_date,
            travelers=row.travelers, total_price=row.total_price)

    def detail(self, row):
        flights = {}
        for item in row.itinerary_flights:
            flight = item.flight
            def airport(value):
                return AirportSummary(airport_id=value.id, city_id=value.city_id, name=value.name, code=value.iata_code)
            unit_money(item.price_snapshot)
            flights[item.direction] = FlightProposal(flight_id=flight.id,
                departure_airport=airport(flight.departure_airport), arrival_airport=airport(flight.arrival_airport),
                departure_at=flight.departure_at.astimezone(ZoneInfo(AIRPORT_TIMEZONES[flight.departure_airport.iata_code])),
                arrival_at=flight.arrival_at.astimezone(ZoneInfo(AIRPORT_TIMEZONES[flight.arrival_airport.iata_code])),
                passengers=item.passengers, price_per_passenger=item.price_snapshot,
                total_price=item.price_snapshot * item.passengers)
        nights, hotels = [], {}
        for item in sorted(row.itinerary_hotels, key=lambda value: (value.availability.date, value.id)):
            slot = item.availability
            hotels[slot.hotel_id] = slot.hotel
            unit_money(item.price_snapshot)
            nights.append(NightProposal(availability_id=slot.id, date=slot.date, rooms=item.rooms,
                price_per_room=item.price_snapshot, total_price=item.price_snapshot * item.rooms))
        if len(flights) != 2 or set(flights) != {"outbound", "return"} or len(hotels) != 1 or not nights:
            raise InvalidPersistedItinerary("Incomplete relational itinerary")
        hotel = next(iter(hotels.values()))
        days = []
        zone = ZoneInfo(self.destination(row.city).timezone)
        for item in sorted(row.itinerary_activities, key=lambda value: (value.availability.start_at, value.id)):
            slot, activity = item.availability, item.availability.activity
            unit_money(item.price_snapshot)
            days.append(DayPlan(date=slot.start_at.astimezone(zone).date(), activity=ActivityProposal(
                availability_id=slot.id, activity_id=activity.id, name=activity.name,
                description=activity.description, category=activity.category, target_audience=activity.target_audience,
                start_at=slot.start_at.astimezone(zone), end_at=slot.end_at.astimezone(zone),
                participants=item.participants, price_per_participant=item.price_snapshot,
                total_price=item.price_snapshot * item.participants)))
        costs = PersistedCosts(flights=sum((f.total_price for f in flights.values()), ZERO),
            hotels=sum((night.total_price for night in nights), ZERO),
            activities=sum((day.activity.total_price for day in days), ZERO), total=row.total_price)
        if costs.total != costs.flights + costs.hotels + costs.activities:
            raise InvalidPersistedItinerary("Inconsistent relational total")
        return PersistedItinerary(**self.summary(row).model_dump(), outbound_flight=flights["outbound"],
            return_flight=flights["return"], hotel=HotelProposal(hotel_id=hotel.id, name=hotel.name,
                description=hotel.description, stars=hotel.stars, room_capacity=hotel.room_capacity,
                rooms=nights[0].rooms, nights=nights), days=days, costs=costs)

    def get(self, user_id, itinerary_id):
        row = self.repository.get_owned(user_id, itinerary_id)
        return self.detail(row) if row is not None else None

    def list(self, user_id, limit=20, offset=0, conversation_id=None, status=None):
        rows, total = self.repository.list_owned(user_id, limit, offset, conversation_id, status)
        return ItineraryPage(items=[self.summary(row) for row in rows], total=total, limit=limit, offset=offset)

    @staticmethod
    def matches(proposal, detail):
        """The JSON cache is usable only if it agrees with the official rows."""
        return (proposal.destination.city_id == detail.destination.city_id
            and proposal.start_date == detail.start_date and proposal.end_date == detail.end_date
            and proposal.travelers == detail.travelers and proposal.costs.total == detail.total_price
            and all((left.flight_id, left.passengers, left.price_per_passenger) ==
                    (right.flight_id, right.passengers, right.price_per_passenger)
                    for left, right in ((proposal.outbound_flight, detail.outbound_flight),
                                        (proposal.return_flight, detail.return_flight)))
            and proposal.hotel.hotel_id == detail.hotel.hotel_id
            and [(n.availability_id, n.rooms, n.price_per_room) for n in proposal.hotel.nights] ==
                [(n.availability_id, n.rooms, n.price_per_room) for n in detail.hotel.nights]
            and [(d.activity.availability_id, d.activity.participants, d.activity.price_per_participant) for d in proposal.days] ==
                [(d.activity.availability_id, d.activity.participants, d.activity.price_per_participant) for d in detail.days])

    def linked(self, user_id, conversation_id, proposals, identifiers):
        if len(proposals) != len(identifiers) or not proposals:
            return None
        rows = {row.id: row for row in self.repository.linked(user_id, conversation_id, identifiers)}
        saved = []
        for proposal, identifier in zip(proposals, identifiers):
            row = rows.get(identifier)
            if row is None or row.status != "proposed":
                return None
            detail = self.detail(row)
            if not self.matches(proposal, detail):
                return None
            # Prices/quantities/resources are projected from relational snapshots.
            saved.append(SavedProposal(**(proposal.model_dump() | dict(destination=detail.destination,
                outbound_flight=detail.outbound_flight, return_flight=detail.return_flight,
                hotel=detail.hotel, days=detail.days,
                costs=proposal.costs.model_copy(update={"flights": detail.costs.flights, "hotels": detail.costs.hotels,
                    "activities": detail.costs.activities, "total": detail.costs.total,
                    "remaining_budget": proposal.total_budget - detail.costs.total}))), itinerary_id=identifier))
        return saved

    def validate(self, proposal, preferences, catalog):
        # Reuse the planner's financial/calendar/buffer checks, not its search.
        ItineraryPlanner()._validate(proposal, preferences)
        cities, flights, nights, activities = catalog
        city = cities[proposal.destination.city_id]
        zone = ZoneInfo(proposal.destination.timezone)
        if (city.country.iso_code != preferences.country or proposal.destination.country != preferences.country
                or proposal.destination.timezone != self.destination(city).timezone
                or proposal.travelers != preferences.travelers or proposal.total_budget != preferences.total_budget):
            raise InvalidPersistedItinerary("Incompatible preferences")
        outbound, inbound = (flights[value.flight_id] for value in (proposal.outbound_flight, proposal.return_flight))
        origin_zone = ZoneInfo(AIRPORT_TIMEZONES[outbound.departure_airport.iata_code])
        departure = outbound.departure_at.astimezone(origin_zone)
        if (outbound.departure_airport.iata_code != preferences.departure_airport
                or (departure.year, departure.month) != (preferences.year, preferences.month)
                or outbound.arrival_airport.city_id != city.id
                or inbound.departure_airport_id != outbound.arrival_airport_id
                or inbound.arrival_airport_id != outbound.departure_airport_id
                or outbound.arrival_at.astimezone(zone).date() != proposal.start_date
                or inbound.departure_at.astimezone(zone).date() != proposal.end_date):
            raise InvalidPersistedItinerary("Incompatible flights")
        for proposed, source in ((proposal.outbound_flight, outbound), (proposal.return_flight, inbound)):
            unit_money(proposed.price_per_passenger)
            if (proposed.passengers != preferences.travelers or proposed.total_price != proposed.price_per_passenger * proposed.passengers
                    or utc(proposed.departure_at) != utc(source.departure_at) or utc(proposed.arrival_at) != utc(source.arrival_at)
                    or proposed.departure_airport.airport_id != source.departure_airport_id
                    or proposed.arrival_airport.airport_id != source.arrival_airport_id):
                raise InvalidPersistedItinerary("Incompatible flight snapshot")
        for proposed in proposal.hotel.nights:
            source = nights[proposed.availability_id]
            hotel = source.hotel
            unit_money(proposed.price_per_room)
            if (source.hotel_id != proposal.hotel.hotel_id or hotel.city_id != city.id or source.date != proposed.date
                    or proposal.hotel.room_capacity != hotel.room_capacity or proposal.hotel.rooms != proposed.rooms
                    or proposed.rooms != (preferences.travelers + hotel.room_capacity - 1) // hotel.room_capacity
                    or proposed.total_price != proposed.price_per_room * proposed.rooms):
                raise InvalidPersistedItinerary("Incompatible hotel snapshot")
        for day in proposal.days:
            proposed = day.activity
            source = activities[proposed.availability_id]
            unit_money(proposed.price_per_participant)
            if (source.activity.city_id != city.id or source.activity_id != proposed.activity_id
                    or day.date != source.start_at.astimezone(zone).date()
                    or utc(proposed.start_at) != utc(source.start_at) or utc(proposed.end_at) != utc(source.end_at)
                    or proposed.participants != preferences.travelers
                    or proposed.total_price != proposed.price_per_participant * proposed.participants):
                raise InvalidPersistedItinerary("Incompatible activity snapshot")
        if len({d.activity.availability_id for d in proposal.days}) != len(proposal.days):
            raise InvalidPersistedItinerary("Duplicate activity slots")
        unit_money(proposal.costs.total)

    def synchronize(self, user_id, conversation_id, state, identifiers, response, preferences):
        result = state.last_result
        if preferences is not None and result is not None and result.itineraries:
            fresh = response.planning_result is not None and not response.reused_result
            if not fresh:
                if self.linked(user_id, conversation_id, result.itineraries, identifiers) is None:
                    raise ItineraryCacheConflict()
                return identifiers
            if response.planning_result != result:
                raise InvalidPersistedItinerary("Inconsistent planner result")
            catalog = self.repository.catalog(result.itineraries)
            for proposal in result.itineraries:
                self.validate(proposal, preferences, catalog)
            self.repository.supersede_proposed(user_id, conversation_id)
            self.repository.protect_resources(result.itineraries)
            return [self.repository.insert(user_id, conversation_id, proposal) for proposal in result.itineraries]
        self.repository.supersede_proposed(user_id, conversation_id)
        return []
