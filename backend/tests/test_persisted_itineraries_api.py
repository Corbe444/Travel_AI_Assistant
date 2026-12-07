"""Real PostgreSQL snapshots/lifecycle/CAS with the existing simulated Chat API."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest.mock import Mock

import pytest
from sqlalchemy import delete, func, select, text, update

from app.database import SessionLocal, get_db
from app.dependencies import conversations as composition
from app.llm.client import ProviderError
from app.main import app
from app.models import (
    ActivityAvailability, Conversation, Flight, HotelAvailability, Itinerary,
    ItineraryActivity, ItineraryFlight, ItineraryHotel,
)
from app.repositories.itinerary_repository import ItineraryRepository
from app.routers import itineraries as routes
from app.schemas.itinerary import PlanningResult
from test_conversation_service import COMPLETE, conversation, extraction
from test_conversations_api import api, create, say

pytestmark = pytest.mark.integration
BASE = "/api/v1/itineraries"


def generate(api):
    identifier = create(api)["id"]
    api.handler.return_value = extraction(**COMPLETE)
    response = say(api, identifier, "Tutti i requisiti")
    assert response.status_code == 200, response.text
    return identifier, response.json()


def identifiers(response):
    return [proposal["itinerary_id"] for proposal in response["planning_result"]["itineraries"]]


def statuses(conversation_id):
    with SessionLocal() as session:
        return dict(session.execute(select(Itinerary.id, Itinerary.status).where(
            Itinerary.conversation_id == conversation_id)).all())


def test_complete_relational_snapshots_and_owned_paginated_apis(api):
    conversation_id, response = generate(api)
    ids = identifiers(response)
    assert len(ids) == len(set(ids)) == 3
    with SessionLocal() as session:
        stored = session.get(Conversation, conversation_id)
        assert stored.preferences["schema_version"] == 3 and stored.preferences["itinerary_ids"] == ids
        for proposal, identifier in zip(response["planning_result"]["itineraries"], ids):
            row = session.get(Itinerary, identifier)
            assert row.user_id == stored.user_id and row.conversation_id == stored.id and row.status == "proposed"
            flights = session.scalars(select(ItineraryFlight).where(ItineraryFlight.itinerary_id == identifier)).all()
            hotels = session.scalars(select(ItineraryHotel).where(ItineraryHotel.itinerary_id == identifier)).all()
            activities = session.scalars(select(ItineraryActivity).where(ItineraryActivity.itinerary_id == identifier)).all()
            assert len(flights) == 2 and {f.direction for f in flights} == {"outbound", "return"}
            assert len(hotels) == 3 and len(activities) == 4
            computed = sum((f.price_snapshot * f.passengers for f in flights), Decimal(0))
            computed += sum((n.price_snapshot * n.rooms for n in hotels), Decimal(0))
            computed += sum((a.price_snapshot * a.participants for a in activities), Decimal(0))
            assert row.total_price == computed == Decimal(proposal["costs"]["total"])
            detail = api.client.get(f"{BASE}/{identifier}", headers=api.headers)
            assert detail.status_code == 200 and detail.json()["itinerary_id"] == identifier
            assert detail.json()["costs"]["total"] == proposal["costs"]["total"]
            assert detail.json()["outbound_flight"] == proposal["outbound_flight"]
            assert detail.json()["hotel"] == proposal["hotel"] and detail.json()["days"] == proposal["days"]
            assert detail.json()["prices_are_snapshots"] and detail.json()["catalog_information_is_current"]
    page = api.client.get(BASE + f"?limit=2&conversation_id={conversation_id}&status=proposed", headers=api.headers).json()
    assert page["total"] == 3 and [item["itinerary_id"] for item in page["items"]] == list(reversed(ids))[:2]
    last = api.client.get(BASE + f"?limit=2&offset=2&conversation_id={conversation_id}", headers=api.headers).json()
    assert last["items"][0]["itinerary_id"] == ids[0]
    assert api.client.get(BASE, headers=api.other).json()["items"] == []
    foreign = api.client.get(f"{BASE}/{ids[0]}", headers=api.other)
    missing = api.client.get(BASE + "/2147483647", headers=api.other)
    assert foreign.status_code == missing.status_code == 404 and foreign.json() == missing.json()
    for path in (BASE, f"{BASE}/{ids[0]}"):
        unauthenticated = api.client.get(path)
        assert unauthenticated.status_code == 401 and unauthenticated.headers["www-authenticate"] == "Bearer"
    for query in ("status=invalid", "limit=0", "limit=101", "offset=-1"):
        assert api.client.get(BASE + "?" + query, headers=api.headers).status_code == 422


def test_cache_regeneration_and_ambiguity_lifecycle_preserve_history(api):
    conversation_id, initial = generate(api)
    old_ids = identifiers(initial)
    api.handler.return_value = extraction("generate_itinerary")
    cached = say(api, conversation_id, "Genera gli itinerari").json()
    assert cached["reused_result"] and identifiers(cached) == old_ids and len(statuses(conversation_id)) == 3
    api.handler.return_value = extraction("regenerate_itinerary")
    regenerated = say(api, conversation_id, "Genera nuovamente").json()
    new_ids = identifiers(regenerated)
    assert set(new_ids).isdisjoint(old_ids) and len(statuses(conversation_id)) == 6
    assert all(statuses(conversation_id)[identifier] == "superseded" for identifier in old_ids)
    assert all(statuses(conversation_id)[identifier] == "proposed" for identifier in new_ids)
    api.handler.return_value = extraction(ambiguous=["travelers"])
    ambiguous = say(api, conversation_id, "Siamo due o quattro, non so").json()
    assert ambiguous["planning_result"] is None and ambiguous["state"] == "collecting_requirements"
    assert set(statuses(conversation_id).values()) == {"superseded"}
    assert api.client.get(f"{BASE}/{old_ids[0]}", headers=api.headers).status_code == 200
    assert api.client.get(BASE + f"?conversation_id={conversation_id}&status=proposed", headers=api.headers).json()["total"] == 0


def test_extraction_error_preserves_compatible_ids_but_planner_failure_invalidates_them(api, monkeypatch):
    conversation_id, initial = generate(api)
    ids = identifiers(initial)
    api.handler.return_value = ProviderError("timeout")
    failed = say(api, conversation_id)
    assert failed.status_code == 504 and set(statuses(conversation_id).values()) == {"proposed"}
    resumed = api.client.get(f"/api/v1/conversations/{conversation_id}", headers=api.headers).json()
    assert identifiers(resumed) == ids
    class BrokenPlanner:
        def __init__(self, *args, **kwargs):
            pass
        def generate(self, *args, **kwargs):
            raise RuntimeError("PRIVATE")
    with monkeypatch.context() as patch:
        patch.setattr(composition, "ItineraryService", BrokenPlanner)
        api.handler.return_value = extraction(travelers=3)
        failure = say(api, conversation_id, "Ora siamo tre")
        assert failure.status_code == 503 and failure.json()["preferences"]["travelers"] == 3
        assert failure.json()["planning_result"] is None and set(statuses(conversation_id).values()) == {"superseded"}
    api.handler.return_value = extraction(budget_amount="1.00")
    no_result = say(api, conversation_id)
    assert no_result.status_code == 200 and no_result.json()["planning_result"]["itineraries"] == []
    assert no_result.json()["error"] is None and set(statuses(conversation_id).values()) == {"superseded"}


def test_booked_rows_are_never_superseded_or_changed(api):
    conversation_id, initial = generate(api)
    booked_id = identifiers(initial)[0]
    with SessionLocal() as session:
        row = session.get(Itinerary, booked_id)
        original_total = row.total_price
        row.status = "booked"  # Test existing future booking state, not a booking action.
        session.commit()
    api.handler.return_value = extraction("regenerate_itinerary")
    regenerated = say(api, conversation_id).json()
    assert booked_id not in identifiers(regenerated) and statuses(conversation_id)[booked_id] == "booked"
    detail = api.client.get(f"{BASE}/{booked_id}", headers=api.headers).json()
    assert detail["status"] == "booked" and Decimal(detail["total_price"]) == original_total


def test_v1_manual_conversation_requires_regeneration_and_direct_generation_stays_read_only(api, monkeypatch):
    conversation_id = create(api)["id"]
    monkeypatch.setattr(routes, "get_semantic_search", lambda: None)
    from app.schemas.preferences import TravelPreferences
    preferences = TravelPreferences(country="IT", month=3, year=2027, departure_airport="MXP", duration_days=4,
        travelers=2, total_budget=Decimal("1000.00"), activity_preferences=["culture", "food"])
    generated = api.client.post(BASE + "/generate", headers=api.headers, json=preferences.model_dump(mode="json"))
    assert generated.status_code == 200 and len(generated.json()["itineraries"]) == 3
    engine, _, _ = conversation(extraction(**COMPLETE), result=PlanningResult.model_validate(generated.json()))
    old_state = engine.respond("Requisiti precedenti").state
    old = {"schema_version": 1, "conversation_state": old_state.model_dump(mode="json")}
    with SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Itinerary).where(Itinerary.conversation_id == conversation_id)) == 0
        session.execute(update(Conversation).where(Conversation.id == conversation_id).values(preferences=old, state="itinerary_proposed"))
        session.commit()
    resumed = api.client.get(f"/api/v1/conversations/{conversation_id}", headers=api.headers).json()
    assert resumed["requires_regeneration"] and resumed["planning_result"] is None
    assert resumed["preferences"]["budget_amount"] == "1000.00" and resumed["preferences"]["travelers"] == 2
    with SessionLocal() as session:
        assert session.get(Conversation, conversation_id).preferences["schema_version"] == 1
    api.handler.return_value = extraction("generate_itinerary")
    upgraded = say(api, conversation_id, "Genera gli itinerari").json()
    assert not upgraded["reused_result"] and len(identifiers(upgraded)) == 3
    with SessionLocal() as session:
        assert session.get(Conversation, conversation_id).preferences["schema_version"] == 3


def test_historical_unit_prices_survive_catalogue_price_changes_without_permanent_catalogue_writes(api):
    _, initial = generate(api)
    proposal = initial["planning_result"]["itineraries"][0]
    identifier = proposal["itinerary_id"]
    before = api.client.get(f"{BASE}/{identifier}", headers=api.headers).json()
    original_override = app.dependency_overrides[get_db]
    with SessionLocal() as session:
        flight_id = proposal["outbound_flight"]["flight_id"]
        original = session.get(Flight, flight_id).price
        session.execute(update(Flight).where(Flight.id == flight_id).values(price=original + Decimal("123.45")))
        session.execute(update(HotelAvailability).where(HotelAvailability.id == proposal["hotel"]["nights"][0]["availability_id"])
                        .values(price_per_night=Decimal("999.00")))
        session.execute(update(ActivityAvailability).where(ActivityAvailability.id == proposal["days"][0]["activity"]["availability_id"])
                        .values(price=Decimal("777.00")))
        assert session.get(Flight, flight_id).price == original + Decimal("123.45")
        # The HTTP read sees the same uncommitted catalogue changes. Its finally
        # rollback discards those temporary test changes, never touching snapshots.
        app.dependency_overrides[get_db] = lambda: session
        try:
            changed = api.client.get(f"{BASE}/{identifier}", headers=api.headers)
            assert changed.status_code == 200 and changed.json() == before
        finally:
            session.rollback()
            app.dependency_overrides[get_db] = original_override
    with SessionLocal() as session:
        assert session.get(Flight, flight_id).price == original


def test_real_rollback_after_child_inserts_restores_jsonb_statuses_and_leaves_no_orphans(api, monkeypatch):
    conversation_id, initial = generate(api)
    old_ids = identifiers(initial)
    before = api.client.get(f"/api/v1/conversations/{conversation_id}", headers=api.headers).json()
    original = ItineraryRepository.insert
    attempted = []
    def fail(repository, *args, **kwargs):
        identifier = original(repository, *args, **kwargs)
        attempted.append(identifier)
        repository.session.execute(text("SELECT 1 / 0"))
    monkeypatch.setattr(ItineraryRepository, "insert", fail)
    api.handler.return_value = extraction("regenerate_itinerary")
    failure = say(api, conversation_id, "Genera nuovamente")
    assert failure.status_code == 503 and attempted
    assert statuses(conversation_id) == dict.fromkeys(old_ids, "proposed")
    after = api.client.get(f"/api/v1/conversations/{conversation_id}", headers=api.headers).json()
    assert after == before
    with SessionLocal() as session:
        assert session.get(Itinerary, attempted[0]) is None
        for model in (ItineraryFlight, ItineraryHotel, ItineraryActivity):
            assert session.scalar(select(func.count()).select_from(model).where(model.itinerary_id == attempted[0])) == 0


def test_two_fresh_generations_commit_only_winners_relational_graph_and_ordered_links(api):
    conversation_id = create(api)["id"]
    api.handler.return_value = extraction(**COMPLETE)
    api.parallel[0] = True
    barrier = Barrier(2, action=api.assert_released)
    api.presentation_hook[0] = lambda: barrier.wait(timeout=15)
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda value: say(api, conversation_id, value), ["Prima richiesta", "Seconda richiesta"]))
    assert sorted(response.status_code for response in responses) == [200, 409]
    winner = next(response.json() for response in responses if response.status_code == 200)
    ids = identifiers(winner)
    assert statuses(conversation_id) == dict.fromkeys(ids, "proposed")
    with SessionLocal() as session:
        assert session.get(Conversation, conversation_id).preferences["itinerary_ids"] == ids
        for model, per_itinerary in ((ItineraryFlight, 2), (ItineraryHotel, 3), (ItineraryActivity, 4)):
            assert session.scalar(select(func.count()).select_from(model).where(model.itinerary_id.in_(ids))) == 3 * per_itinerary
    assert api.handler.call_count == 2 and len(api.providers) == 2 and all(provider.closed for provider in api.providers)
