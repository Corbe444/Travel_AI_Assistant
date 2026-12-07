"""Snapshot semantics and rejection of inconsistent backend proposals."""

from decimal import Decimal
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from app.models import Itinerary, ItineraryFlight, ItineraryHotel, ItineraryActivity
from app.repositories.itinerary_repository import ItineraryRepository
from app.schemas.chat import deserialize_document, serialize_state
from app.services.itinerary_persistence_service import ItineraryPersistenceService, unit_money
from test_conversation_service import COMPLETE, conversation, extraction
from test_itinerary_planner import plan, preferences


def catalog(proposal):
    city = NS(id=proposal.destination.city_id, name=proposal.destination.name, country=NS(iso_code="IT"))
    flights = {}
    for flight in (proposal.outbound_flight, proposal.return_flight):
        flights[flight.flight_id] = NS(id=flight.flight_id,
            departure_airport_id=flight.departure_airport.airport_id, arrival_airport_id=flight.arrival_airport.airport_id,
            departure_airport=NS(id=flight.departure_airport.airport_id, city_id=flight.departure_airport.city_id,
                iata_code=flight.departure_airport.code),
            arrival_airport=NS(id=flight.arrival_airport.airport_id, city_id=flight.arrival_airport.city_id,
                iata_code=flight.arrival_airport.code), departure_at=flight.departure_at, arrival_at=flight.arrival_at)
    hotel = NS(id=proposal.hotel.hotel_id, city_id=city.id, room_capacity=proposal.hotel.room_capacity)
    nights = {n.availability_id: NS(date=n.date, hotel_id=hotel.id, hotel=hotel) for n in proposal.hotel.nights}
    slots = {d.activity.availability_id: NS(activity_id=d.activity.activity_id, activity=NS(city_id=city.id),
        start_at=d.activity.start_at, end_at=d.activity.end_at) for d in proposal.days}
    return {city.id: city}, flights, nights, slots


def test_valid_backend_proposal_and_unit_snapshot_inserts_without_independent_commit():
    proposal = plan().itineraries[0]
    service = ItineraryPersistenceService(Mock())
    service.validate(proposal, preferences(), catalog(proposal))
    session = Mock()
    added = []
    def add(row):
        if isinstance(row, Itinerary):
            row.id = 42
        added.append(row)
    session.add.side_effect = add
    assert ItineraryRepository(session).insert(7, 9, proposal) == 42
    parent = next(row for row in added if isinstance(row, Itinerary))
    assert parent.user_id == 7 and parent.conversation_id == 9 and parent.status == "proposed"
    flights = [row for row in added if isinstance(row, ItineraryFlight)]
    hotels = [row for row in added if isinstance(row, ItineraryHotel)]
    activities = [row for row in added if isinstance(row, ItineraryActivity)]
    assert len(flights) == 2 and {f.direction for f in flights} == {"outbound", "return"}
    assert len(hotels) == 3 and len(activities) == 4
    assert all(f.price_snapshot == Decimal("60.00") and f.passengers == 2 for f in flights)
    total = sum((f.price_snapshot * f.passengers for f in flights), Decimal(0))
    total += sum((n.price_snapshot * n.rooms for n in hotels), Decimal(0))
    total += sum((a.price_snapshot * a.participants for a in activities), Decimal(0))
    assert total == parent.total_price == Decimal("405.00")
    session.commit.assert_not_called()


@pytest.mark.parametrize("kind", ["budget", "country", "passengers", "rooms", "participants", "unit-price", "activity-id"])
def test_inconsistent_backend_proposals_are_rejected(kind):
    proposal = plan().itineraries[0]
    source = catalog(proposal)
    if kind == "budget":
        proposal = proposal.model_copy(update={"total_budget": Decimal("999")})
    elif kind == "country":
        proposal = proposal.model_copy(update={"destination": proposal.destination.model_copy(update={"country": "ES"})})
    elif kind == "passengers":
        proposal = proposal.model_copy(update={"outbound_flight": proposal.outbound_flight.model_copy(update={"passengers": 3})})
    elif kind == "rooms":
        proposal = proposal.model_copy(update={"hotel": proposal.hotel.model_copy(update={"rooms": 99})})
    else:
        activity = proposal.days[0].activity
        field, value = {"participants": ("participants", 3), "unit-price": ("price_per_participant", Decimal("12.34")),
                        "activity-id": ("activity_id", 999)}[kind]
        proposal = proposal.model_copy(update={"days": [proposal.days[0].model_copy(update={
            "activity": activity.model_copy(update={field: value})}), *proposal.days[1:]]})
    with pytest.raises(ValueError):
        ItineraryPersistenceService(Mock()).validate(proposal, preferences(), source)


@pytest.mark.parametrize("kind", ["flight-city", "return-airport", "hotel-city", "hotel-id", "hotel-date", "activity-city", "activity-date"])
def test_catalogue_geography_and_dates_must_match_selected_resources(kind):
    proposal = plan().itineraries[0]
    source = catalog(proposal)
    if kind == "flight-city":
        # Arrival city lives on the outbound's arrival airport.
        source[1][proposal.outbound_flight.flight_id].arrival_airport = NS(city_id=999)
    elif kind == "return-airport":
        source[1][proposal.return_flight.flight_id].departure_airport_id = 999
    elif kind.startswith("hotel"):
        night = source[2][proposal.hotel.nights[0].availability_id]
        if kind == "hotel-city":
            night.hotel.city_id = 999
        elif kind == "hotel-id":
            night.hotel_id = 999
        else:
            night.date = proposal.end_date
    else:
        slot = source[3][proposal.days[0].activity.availability_id]
        if kind == "activity-city":
            slot.activity.city_id = 999
        else:
            slot.start_at = proposal.days[-1].activity.start_at
    with pytest.raises(ValueError):
        ItineraryPersistenceService(Mock()).validate(proposal, preferences(), source)


@pytest.mark.parametrize("value", [Decimal("-1"), Decimal("NaN"), Decimal("Infinity"), Decimal("0.001"), Decimal("10000000000"), 1.0])
def test_invalid_snapshot_money_is_rejected(value):
    with pytest.raises(ValueError):
        unit_money(value)


def test_v1_upgrade_preserves_requirements_and_ambiguity_but_drops_unpersisted_offers():
    service, _, _ = conversation(extraction(**(COMPLETE | {"text_preferences": ["giardini"]})), result=plan())
    state = service.respond("Tutti i requisiti").state.model_copy(update={
        "unresolved_fields": ["text_preferences"], "previous_question": "Quali interessi?"})
    old = {"schema_version": 1, "conversation_state": state.model_dump(mode="json")}
    upgraded = deserialize_document(old)
    assert upgraded.schema_version == 3 and upgraded.itinerary_ids == []
    assert upgraded.conversation_state.preferences == state.preferences
    assert upgraded.conversation_state.unresolved_fields == state.unresolved_fields
    assert upgraded.conversation_state.previous_question == state.previous_question
    assert upgraded.conversation_state.last_result is None and upgraded.conversation_state.last_presentation is None
    assert old["conversation_state"]["last_result"] is not None


def test_v2_preserves_ordered_identifiers_and_rejects_duplicate_links():
    from app.schemas.conversation import ConversationState
    state = ConversationState()
    assert deserialize_document(serialize_state(state, [9, 3, 7])).itinerary_ids == [9, 3, 7]
    with pytest.raises(ValidationError):
        deserialize_document(serialize_state(state, [3, 3]))
