"""Real PostgreSQL/JWT/HTTP chat, simulated Groq and no live embeddings."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import delete, select, text, update

from app.database import SessionLocal, get_db
from app.dependencies.auth import get_settings
from app.dependencies import conversations as composition
from app.llm.client import ProviderError
from app.main import app
from app.models import Booking, Conversation, User, Itinerary, ItineraryFlight, ItineraryHotel, ItineraryActivity
from app.repositories.conversation_repository import ConversationRepository
from app.schemas.chat import deserialize_state
from app.schemas.semantic import ActivityHighlight, ItineraryPresentation
from app.services.itinerary_service import ItineraryService
from auth_helpers import PASSWORD, config
from test_conversation_service import COMPLETE, extraction
from test_itinerary_service_integration import fingerprints

pytestmark = pytest.mark.integration
BASE = "/api/v1/conversations"


class TestAPI(SimpleNamespace):
    __test__ = False
    def __repr__(self):
        return "<isolated chat test client>"


@pytest.fixture
def api(monkeypatch):
    settings = config()
    sessions, planner_sessions, providers, emails = [], [], [], []
    handler = Mock(return_value=extraction())
    parallel = [False]
    presentation_hook = [None]
    wording_hook = [None]
    generations = []
    previous = app.dependency_overrides.copy()

    def database():
        with SessionLocal() as session:
            sessions.append(session)
            yield session

    def assert_released():
        assert all(not session.in_transaction() for session in [*sessions, *planner_sessions])

    class Provider:
        closed = False
        def __enter__(self):
            if not parallel[0]:
                assert_released()
            return self
        def __exit__(self, *args):
            self.closed = True
        def extract(self, message, context):
            if not parallel[0]:
                assert_released()
            value = handler(message, context)
            if isinstance(value, Exception):
                raise value
            return value
        def word(self, message, context, groups):
            if not parallel[0]:
                assert_released()
            if wording_hook[0] is None:
                raise NotImplementedError
            return wording_hook[0](message, context, groups)
        def present(self, result):
            if not parallel[0]:
                assert_released()
            if presentation_hook[0] is not None:
                presentation_hook[0]()
            return ItineraryPresentation(highlights=[ActivityHighlight(proposal_index=i,
                activity_id=trip.days[0].activity.activity_id) for i, trip in enumerate(result.itineraries)])

    def provider_factory(settings):
        provider = Provider()
        providers.append(provider)
        return provider

    def planner_session():
        session = SessionLocal()
        planner_sessions.append(session)
        return session

    class FixedClock(ItineraryService):
        def generate(self, preferences, **kwargs):
            generations.append(preferences)
            return super().generate(preferences, now=datetime(2026, 12, 1, tzinfo=timezone.utc), **kwargs)

    monkeypatch.setattr(composition.GroqProvider, "from_settings", provider_factory)
    monkeypatch.setattr(composition, "SessionLocal", planner_session)
    monkeypatch.setattr(composition, "ItineraryService", FixedClock)
    monkeypatch.setattr(composition, "get_semantic_search", lambda: None)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_db] = database
    with SessionLocal() as session:
        before = fingerprints(session)
    try:
        with TestClient(app) as client:
            headers = []
            for _ in range(2):
                email = f"chat-{uuid4().hex}@example.com"
                emails.append(email)
                assert client.post("/api/v1/auth/register", json={"name": "Chat Test", "email": email, "password": PASSWORD}).status_code == 201
                logged = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
                assert logged.status_code == 200
                headers.append({"Authorization": "Bearer " + logged.json()["access_token"]})
            yield TestAPI(client=client, headers=headers[0], other=headers[1], handler=handler,
                sessions=sessions, planner_sessions=planner_sessions, providers=providers,
                assert_released=assert_released, parallel=parallel, presentation_hook=presentation_hook, emails=emails,
                generations=generations, wording_hook=wording_hook)
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)
        with SessionLocal() as session:
            ids = select(User.id).where(User.email.in_(emails))
            itinerary_ids = select(Itinerary.id).where(Itinerary.user_id.in_(ids))
            session.execute(delete(Booking).where(Booking.user_id.in_(ids)))
            for model in (ItineraryFlight, ItineraryHotel, ItineraryActivity):
                session.execute(delete(model).where(model.itinerary_id.in_(itinerary_ids)))
            session.execute(delete(Itinerary).where(Itinerary.user_id.in_(ids)))
            session.execute(delete(Conversation).where(Conversation.user_id.in_(ids)))
            session.execute(delete(User).where(User.email.in_(emails)))
            session.commit()
        with SessionLocal() as session:
            assert fingerprints(session) == before


def create(api, headers=None):
    response = api.client.post(BASE, headers=headers or api.headers)
    assert response.status_code == 201, response.text
    return response.json()


def say(api, identifier, message="Messaggio", headers=None):
    return api.client.post(f"{BASE}/{identifier}/messages", json={"message": message}, headers=headers or api.headers)


def test_create_list_and_resume_are_owned_paginated_stable_and_never_call_groq(api):
    first, second = create(api), create(api)
    foreign = create(api, api.other)
    assert first["state"] == "collecting_requirements" and first["preferences"]["country"] is None
    assert first["missing_fields"] and first["planning_result"] is None
    with SessionLocal() as session:
        rows = session.scalars(select(Conversation).where(Conversation.id.in_([first["id"], second["id"]]))).all()
        assert len({row.user_id for row in rows}) == 1
        assert rows[0].preferences["schema_version"] == 3
        tie = datetime(2026, 12, 1, tzinfo=timezone.utc)
        session.execute(update(Conversation).where(Conversation.id.in_([row.id for row in rows])).values(updated_at=tie))
        session.commit()
    page = api.client.get(BASE + "?limit=1&offset=0", headers=api.headers).json()
    assert page["total"] == 2 and page["items"][0]["id"] == second["id"]
    next_page = api.client.get(BASE + "?limit=1&offset=1", headers=api.headers).json()
    assert next_page["items"][0]["id"] == first["id"]
    assert api.client.get(BASE + "?offset=2", headers=api.headers).json()["items"] == []
    assert foreign["id"] not in [item["id"] for item in page["items"] + next_page["items"]]
    assert api.client.get(f"{BASE}/{first['id']}", headers=api.headers).status_code == 200
    assert not api.providers


def test_idor_and_missing_resources_are_indistinguishable_and_do_not_call_provider(api):
    foreign = create(api, api.other)
    for verb in ("get", "message"):
        if verb == "get":
            responses = [api.client.get(f"{BASE}/{identifier}", headers=api.headers) for identifier in (foreign["id"], 2_147_483_647)]
        else:
            responses = [say(api, identifier) for identifier in (foreign["id"], 2_147_483_647)]
        assert all(response.status_code == 404 for response in responses)
        assert responses[0].json() == responses[1].json()
    assert not api.providers


def test_llm_receives_only_last_eight_owned_persisted_messages_and_authoritative_state(api):
    identifier = create(api)["id"]
    foreign = create(api, api.other)["id"]
    assert say(api, foreign, "PRIVATE_OTHER_CONVERSATION", api.other).status_code == 200
    api.handler.return_value = extraction(country="IT")
    assert say(api, identifier, "Prima pensavo all'Italia").status_code == 200
    api.handler.return_value = extraction(country="ES")
    assert say(api, identifier, "Anzi, scegliamo la Spagna").status_code == 200
    api.handler.return_value = extraction("information")
    for i in range(4):
        assert say(api, identifier, f"Informazione pubblica {i}").status_code == 200
    history = api.client.get(f"{BASE}/{identifier}/messages?limit=50", headers=api.headers).json()["items"]
    assert len(history) == 12

    def contextual(message, context):
        api.assert_released()
        assert context.preferences.country == "ES"
        assert [item.model_dump() for item in context.recent_messages] == [
            {"role": item["role"], "content": item["content"]} for item in history[-8:]]
        assert "PRIVATE_OTHER_CONVERSATION" not in context.model_dump_json()
        assert "Prima pensavo all'Italia" not in context.model_dump_json()
        assert any(airport.code == "MXP" and "Malpensa" in airport.name for airport in context.airports)
        return extraction(travelers=2)

    api.handler.side_effect = contextual
    response = say(api, identifier, "Siamo in coppia")
    assert response.status_code == 200 and response.json()["preferences"]["country"] == "ES"
    assert response.json()["preferences"]["travelers"] == 2
    api.assert_released()


def test_natural_wording_is_persisted_and_invalid_wording_falls_back_without_losing_preferences(api):
    from app.schemas.conversation import ConversationalWording

    identifier = create(api)["id"]
    api.handler.return_value = extraction(country="IT", activity_preferences=["food"])

    def wording(message, context, groups):
        api.assert_released()
        assert context.preferences.country == "IT"
        assert all("country" not in group.fields for group in groups)
        return ConversationalWording(acknowledgement="Partiamo dai tuoi interessi per la cucina.", questions=groups)

    api.wording_hook[0] = wording
    first = say(api, identifier, "Mi piacerebbe visitare l'Italia e provare la cucina locale").json()
    assert first["message"].startswith("Partiamo dai tuoi interessi")
    assert len(first["questions"]) <= 3
    assert first["messages"][-1]["content"] == first["message"]
    api.handler.return_value = extraction(travelers=2)
    api.wording_hook[0] = lambda message, context, groups: ConversationalWording(
        acknowledgement="PRIVATE: prenotazione confermata", questions=groups)
    second = say(api, identifier, "Siamo in coppia").json()
    assert second["preferences"]["travelers"] == 2 and second["error"] is None
    assert "PRIVATE" not in second["message"] and second["message"].startswith("Continuiamo da qui:")
    assert second["messages"][-1]["content"] == second["message"]
    api.assert_released()


@pytest.mark.parametrize("name,code", [("Malpensa", "MXP"), ("Fiumicino", "FCO"), ("Orio al Serio", "BGY")])
def test_chat_accepts_common_airport_names_checked_against_postgres_catalog(api, name, code):
    identifier = create(api)["id"]
    api.handler.return_value = extraction(departure_airport=name)
    response = say(api, identifier, f"Partiamo da {name}")
    assert response.status_code == 200
    assert response.json()["preferences"]["departure_airport"] == code
    restored = api.client.get(f"{BASE}/{identifier}", headers=api.headers).json()
    assert restored["preferences"]["departure_airport"] == code
    api.assert_released()


@pytest.mark.parametrize("answer,expected", [("3", 3), ("3 giorni", 3), ("tre giorni", 3),
                                         ("una settimana", 7), ("3 notti", 4)])
def test_duration_clarification_survives_legacy_jsonb_and_missing_llm_metadata(api, answer, expected):
    identifier = create(api)["id"]
    api.handler.return_value = extraction(**(COMPLETE | {"duration_days": None}), ambiguous=["duration_days"])
    first = say(api, identifier, "Vorrei qualche giorno di vacanza").json()
    assert first["unresolved_fields"] == ["duration_days"] and first["preferences"]["duration_days"] is None
    with SessionLocal() as session:
        row = session.get(Conversation, identifier)
        payload = dict(row.preferences)
        payload["conversation_state"] = dict(payload["conversation_state"])
        assert payload["conversation_state"].pop("asked_fields") == ["duration_days"]
        row.preferences = payload
        session.commit()
    # Missing value AND missing quote, with the original user transcript present.
    api.handler.return_value = extraction()
    response = say(api, identifier, answer)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["preferences"]["duration_days"] == expected
    assert "duration_days" not in body["unresolved_fields"] and "duration_days" not in body["missing_fields"]
    assert not body["questions"]
    restored = api.client.get(f"{BASE}/{identifier}", headers=api.headers).json()
    assert restored["preferences"]["duration_days"] == expected and not restored["unresolved_fields"]
    with SessionLocal() as session:
        state = session.get(Conversation, identifier).preferences["conversation_state"]
        assert state["asked_fields"] == [] and state["previous_question"] is None
    api.assert_released()


def test_all_chat_routes_require_authentication(api):
    identifier = create(api)["id"]
    for method, path, body in [("post", BASE, {}), ("get", BASE, None),
        ("get", f"{BASE}/{identifier}", None), ("post", f"{BASE}/{identifier}/messages", {"message": "Ciao"})]:
        response = api.client.request(method, path, **({"json": body} if body is not None else {}))
        assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"
    assert not api.providers


@pytest.mark.parametrize("body", [{"message": ""}, {"message": "  "}, {"message": "x" * 8001},
    {"message": 5}, {"message": "Ciao", "user_id": 999}, {"message": "Ciao", "state": {}},
    {"message": "Ciao", "planning_result": {}}, {}])
def test_bad_message_body_cannot_call_provider_or_change_version(api, body):
    initial = create(api)
    response = api.client.post(f"{BASE}/{initial['id']}/messages", json=body, headers=api.headers)
    assert response.status_code == 422 and not api.providers
    assert "input" not in response.text
    assert api.client.get(f"{BASE}/{initial['id']}", headers=api.headers).json()["updated_at"] == initial["updated_at"]


def test_create_rejects_client_owner_and_state_and_pagination_is_bounded(api):
    for body in ({"user_id": 999}, {"preferences": {}}, {"state": "booked"}):
        assert api.client.post(BASE, json=body, headers=api.headers).status_code == 422
    for query in ("limit=0", "limit=101", "offset=-1"):
        assert api.client.get(BASE + "?" + query, headers=api.headers).status_code == 422
    assert api.client.get(BASE, headers=api.headers).json()["total"] == 0


def test_postgres_end_to_end_new_sessions_budget_semantics_cache_ambiguity_and_generation(api):
    identifier = create(api)["id"]
    api.handler.side_effect = [
        extraction(country="IT", month=3, year=2027, departure_airport="MXP", duration_days=4),
        extraction(travelers=2, budget_amount="500.00", budget_unit="per_person", text_preferences=["posti tranquilli"]),
        extraction("generate_itinerary"),
        extraction(travelers=3),
        extraction(budget_amount="400.00"),
        extraction(text_preferences=["cucina autentica"], activity_preferences=["food"]),
        extraction(ambiguous=["text_preferences"]),
        extraction("regenerate_itinerary", text_preferences=["cucina autentica"]),
        extraction("modify_preferences", text_preferences=["cucina autentica"], clarifications=[{
            "field": "text_preferences", "quote": "Confermo cucina autentica"}]),
        extraction("regenerate_itinerary"), extraction("book"),
    ]
    first = say(api, identifier, "Italia a marzo 2027, da MXP per quattro giorni").json()
    assert first["state"] == "collecting_requirements" and first["previous_question"]
    second = say(api, identifier, "Due persone, 500 euro a persona, posti tranquilli").json()
    assert second["state"] == "itinerary_proposed" and len(second["planning_result"]["itineraries"]) == 3
    assert second["planning_result"]["itineraries"][0]["total_budget"] == "1000.00"
    assert set(second["planning_result"]) == {"itineraries", "issues", "synthetic_catalog"}
    resumed = api.client.get(f"{BASE}/{identifier}", headers=api.headers).json()
    assert resumed["preferences"]["text_preferences"] == ["posti tranquilli"] and resumed["planning_result"] == second["planning_result"]
    cached = say(api, identifier, "Genera gli itinerari").json()
    assert cached["reused_result"] and len(api.generations) == 1
    changed = say(api, identifier, "Ora siamo tre").json()
    assert not changed["reused_result"] and changed["planning_result"]["itineraries"][0]["total_budget"] == "1500.00"
    budget = say(api, identifier, "Riduco il budget a 400 euro a persona").json()
    assert not budget["reused_result"] and budget["planning_result"]["itineraries"][0]["total_budget"] == "1200.00"
    updated = say(api, identifier, "Preferiamo cucina autentica").json()
    assert not updated["reused_result"] and updated["preferences"]["activity_preferences"] == ["food"]
    pending = say(api, identifier, "Non so quali interessi conservare").json()
    assert pending["state"] == "collecting_requirements" and pending["planning_result"] is None
    assert pending["unresolved_fields"] == ["text_preferences"]
    before = len(api.generations)
    blocked = say(api, identifier, "Genera nuovamente").json()
    assert blocked["unresolved_fields"] == ["text_preferences"] and len(api.generations) == before
    clarified = say(api, identifier, "Confermo cucina autentica").json()
    # Ambiguity superseded the old official proposals; clarification must create
    # new IDs rather than reactivate those obsolete rows.
    assert not clarified["reused_result"] and clarified["state"] == "itinerary_proposed"
    refreshed = say(api, identifier, "Genera nuovamente").json()
    assert not refreshed["reused_result"] and len(api.generations) == before + 2
    booked = say(api, identifier, "Prenota tutto").json()
    assert booked["state"] == "itinerary_proposed" and booked["booking_problem"]["code"] == "selection_required"
    with SessionLocal() as session:
        saved = session.get(Conversation, identifier)
        restored = deserialize_state(saved.preferences)
        assert restored.preferences.budget_amount == 400 and restored.preferences.travelers == 3
        assert restored.last_result is not None and saved.state == "itinerary_proposed"
    assert all(provider.closed for provider in api.providers)
    api.assert_released()
    assert len({id(session) for session in api.sessions}) == len(api.sessions)


@pytest.mark.parametrize("code,status", [("not_configured", 503), ("timeout", 504), ("rate_limit", 503),
                                        ("provider_error", 503), ("invalid_response", 502)])
def test_provider_errors_are_sanitized_and_preserve_last_coherent_state(api, code, status):
    initial = create(api)
    api.handler.return_value = ProviderError(code)
    response = say(api, initial["id"], "Messaggio")
    assert response.status_code == status and response.json()["error"]["code"] == code
    assert response.json()["preferences"] == initial["preferences"]
    assert response.json()["state"] == "collecting_requirements" and response.json()["planning_result"] is None
    assert all(provider.closed for provider in api.providers)


def test_no_proposals_is_a_normal_200_not_an_infrastructure_error(api):
    identifier = create(api)["id"]
    api.handler.return_value = extraction(**(COMPLETE | {"budget_amount": "1.00"}))
    response = say(api, identifier)
    assert response.status_code == 200 and response.json()["error"] is None
    assert response.json()["state"] == "collecting_requirements" and response.json()["planning_result"]["itineraries"] == []
    assert response.json()["planning_result"]["issues"][0]["code"] == "budget_insufficient"


def test_real_rollback_after_conditional_update_leaves_original_context_intact(api, monkeypatch):
    initial = create(api)
    original = ConversationRepository.replace_if_version
    def fail_after_update(repository, *args, **kwargs):
        original(repository, *args, **kwargs)
        repository.session.execute(text("SELECT 1 / 0"))
    monkeypatch.setattr(ConversationRepository, "replace_if_version", fail_after_update)
    api.handler.return_value = extraction(country="ES")
    response = say(api, initial["id"])
    assert response.status_code == 503 and response.json()["detail"]["code"] == "persistence_error"
    resumed = api.client.get(f"{BASE}/{initial['id']}", headers=api.headers).json()
    assert resumed == initial
    assert "division" not in response.text and "SELECT" not in response.text
    assert len(api.providers) == 1 and api.providers[0].closed


def test_planning_failure_saves_new_requirements_and_clears_previous_proposals(api, monkeypatch):
    identifier = create(api)["id"]
    api.handler.return_value = extraction(**COMPLETE)
    assert say(api, identifier).json()["state"] == "itinerary_proposed"
    class BrokenPlanner:
        def __init__(self, *args, **kwargs):
            pass
        def generate(self, *args, **kwargs):
            raise RuntimeError("PRIVATE_PLANNER_DETAILS")
    monkeypatch.setattr(composition, "ItineraryService", BrokenPlanner)
    api.handler.return_value = extraction(travelers=3)
    response = say(api, identifier, "Siamo tre")
    assert response.status_code == 503 and response.json()["error"]["code"] == "planning_error"
    assert response.json()["preferences"]["travelers"] == 3 and response.json()["planning_result"] is None
    resumed = api.client.get(f"{BASE}/{identifier}", headers=api.headers).json()
    assert resumed["state"] == "collecting_requirements" and resumed["preferences"]["travelers"] == 3
    assert resumed["planning_result"] is None and "PRIVATE_PLANNER_DETAILS" not in response.text
    api.assert_released()


def test_corrupt_jsonb_is_reported_without_erasing_stored_data(api):
    identifier = create(api)["id"]
    corrupt = {"schema_version": 999, "PRIVATE": "do-not-expose"}
    with SessionLocal() as session:
        session.execute(update(Conversation).where(Conversation.id == identifier).values(preferences=corrupt))
        session.commit()
    response = say(api, identifier)
    assert response.status_code == 503 and response.json()["detail"]["code"] == "invalid_state"
    assert not api.providers and "do-not-expose" not in response.text
    with SessionLocal() as session:
        assert session.get(Conversation, identifier).preferences == corrupt


def test_real_concurrent_messages_have_one_winner_and_one_409_without_lost_update(api):
    identifier = create(api)["id"]
    barrier = Barrier(2, action=api.assert_released)
    # Do not inspect other requests' sessions while they enter their short CAS
    # phase. At the barrier, both have already released their read transaction.
    api.assert_released()
    api.parallel[0] = True
    original = api.handler
    def extract(message, context):
        barrier.wait(timeout=10)
        return extraction(country="IT" if message == "Italia" else "ES")
    original.side_effect = extract
    # The fixture's shared transaction assertion is unsuitable after one worker
    # leaves the barrier while the other is still returning from the provider.
    # No planner/presentation runs in this incomplete two-message case.
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda value: say(api, identifier, value), ["Italia", "Spagna"]))
    assert sorted(response.status_code for response in responses) == [200, 409]
    winner = next(response.json() for response in responses if response.status_code == 200)
    resumed = api.client.get(f"{BASE}/{identifier}", headers=api.headers).json()
    assert resumed["preferences"] == winner["preferences"]
    assert api.handler.call_count == 2 and all(provider.closed for provider in api.providers)
    assert len(api.providers) == 2


def test_updated_at_is_strictly_monotone_even_if_previous_version_is_in_the_future(api):
    identifier = create(api)["id"]
    future = datetime.now(timezone.utc) + timedelta(days=1)
    with SessionLocal() as session:
        session.execute(update(Conversation).where(Conversation.id == identifier).values(updated_at=future))
        session.commit()
    response = say(api, identifier)
    assert response.status_code == 200
    assert datetime.fromisoformat(response.json()["updated_at"].replace("Z", "+00:00")) == future + timedelta(microseconds=1)


def test_swagger_exposes_only_message_input_and_bearer_auth(api):
    schema = api.client.get("/openapi.json").json()
    for path in (BASE, BASE + "/{conversation_id}", BASE + "/{conversation_id}/messages"):
        for operation in schema["paths"][path].values():
            assert operation["security"] == [{"BearerAuth": []}]
    assert set(schema["components"]["schemas"]["ChatMessage"]["properties"]) == {"message"}
    content = schema["paths"][BASE + "/{conversation_id}/messages"]["post"]["requestBody"]["content"]["application/json"]
    assert "spagna" in content["examples"]
    assert "StoredConversation" not in schema["components"]["schemas"]
