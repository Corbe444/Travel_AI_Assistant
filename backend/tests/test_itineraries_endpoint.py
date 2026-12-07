"""HTTP contract tests; the service is isolated from database writes."""

from decimal import Decimal
from typing import get_args
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app.database import get_db
from app.dependencies.auth import get_current_user
from app.main import app
from app.routers import itineraries
from app.schemas.itinerary import FailureCode, PlanningIssue, PlanningResult
from app.schemas.preferences import TravelPreferences

URL = "/api/v1/itineraries/generate"
REQUEST = {
    "country": " it ", "month": 3, "year": 2027, "departure_airport": " mxp ",
    "duration_days": 4, "travelers": 2, "total_budget": "1000.00",
    "activity_preferences": [" CULTURE ", "culture", "food"],
}


@pytest.fixture
def api(monkeypatch):
    session = object()
    lifecycle = []

    def database():
        lifecycle.append("opened")
        try:
            yield session
        finally:
            lifecycle.append("closed")

    service = Mock()
    service.generate.return_value = PlanningResult()
    factory = Mock(return_value=service)
    monkeypatch.setattr(itineraries, "ItineraryService", factory)
    previous = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = database
    # Functional planner contract remains isolated; real authentication is covered
    # independently by the auth API/PostgreSQL tests.
    app.dependency_overrides[get_current_user] = lambda: object()
    try:
        with TestClient(app) as client:
            yield client, service, factory, session, lifecycle
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)


def test_generation_uses_validated_preferences_and_injected_session(api):
    client, service, factory, session, lifecycle = api
    response = client.post(URL, json=REQUEST)
    assert response.status_code == 200
    assert PlanningResult.model_validate(response.json()) == service.generate.return_value
    factory.assert_called_once()
    assert factory.call_args.args == (session,)
    adapter = factory.call_args.kwargs["semantic_search"]
    assert adapter.session is session and adapter.delegate is itineraries.get_semantic_search()
    service.generate.assert_called_once_with(TravelPreferences(**REQUEST))
    prefs = service.generate.call_args.args[0]
    assert prefs.country == "IT" and prefs.departure_airport == "MXP"
    assert prefs.activity_preferences == ["culture", "food"]
    assert prefs.total_budget == Decimal("1000.00")
    assert not service.generate.call_args.kwargs  # No client-controlled clock.
    assert lifecycle == ["opened", "closed"]


@pytest.mark.parametrize("code", get_args(FailureCode))
def test_no_itineraries_keeps_structured_causes_and_http_200(api, code):
    client, service, *_ = api
    result = PlanningResult(issues=[PlanningIssue(code=code, message="Nessuna proposta disponibile.")])
    service.generate.return_value = result
    response = client.post(URL, json=REQUEST)
    assert response.status_code == 200
    assert response.json() == result.model_dump(mode="json")


@pytest.mark.parametrize("field,value", [
    ("country", "ITA"), ("departure_airport", "MX"), ("month", 13),
    ("year", 0), ("duration_days", 1), ("travelers", 0),
    ("total_budget", "0"), ("total_budget", "NaN"), ("total_budget", "Infinity"),
    ("total_budget", "1000.001"), ("total_budget", "10000000000.00"),
    ("total_budget", "not-a-number"), ("activity_preferences", ["shopping"]),
    ("now", "2026-01-01T00:00:00Z"),
])
def test_invalid_inputs_are_rejected_before_service(api, field, value):
    client, service, factory, *_ = api
    response = client.post(URL, json=REQUEST | {field: value})
    assert response.status_code == 422
    assert any(error["loc"] == ["body", field] for error in response.json()["detail"])
    factory.assert_not_called()
    service.generate.assert_not_called()


@pytest.mark.parametrize("payload", [{}, None, ["invalid"]])
def test_missing_or_malformed_body(api, payload):
    client, service, *_ = api
    assert client.post(URL, json=payload).status_code == 422
    service.generate.assert_not_called()


def test_budget_maximum_precision_is_accepted(api):
    client, service, *_ = api
    assert client.post(URL, json=REQUEST | {"total_budget": "9999999999.99"}).status_code == 200
    assert service.generate.call_args.args[0].total_budget == Decimal("9999999999.99")


@pytest.mark.parametrize("stage", ["constructor", "generate"])
def test_internal_errors_do_not_expose_exception_details(api, stage):
    client, service, factory, _, lifecycle = api
    error = RuntimeError("postgresql://test_user:test_password@localhost/private_db")
    (factory if stage == "constructor" else service.generate).side_effect = error
    response = client.post(URL, json=REQUEST)
    assert response.status_code == 500
    assert response.json() == {"detail": "Impossibile generare gli itinerari. Riprovare piu tardi."}
    assert "test_password" not in response.text and "private_db" not in response.text
    assert lifecycle == ["opened", "closed"]


def test_swagger_documents_models_example_and_server_clock(api):
    client, *_ = api
    assert client.get("/docs").status_code == 200
    operation = client.get("/openapi.json").json()["paths"][URL]["post"]
    content = operation["requestBody"]["content"]["application/json"]
    assert content["schema"]["$ref"].endswith("/TravelPreferences")
    TravelPreferences.model_validate(content["examples"]["italia"]["value"])
    schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
    assert schema["$ref"].endswith("/PlanningResult")
    assert not operation.get("parameters")
    assert operation["security"] == [{"BearerAuth": []}]
    assert client.get("/health").json() == {"status": "ok"}


@pytest.mark.integration
def test_endpoint_generates_complete_proposals_with_read_only_database(monkeypatch):
    from datetime import datetime, timezone

    from sqlalchemy import event
    from sqlalchemy.orm import Session

    from app.database import engine
    from app.services.itinerary_service import ItineraryService

    class FixedClockService(ItineraryService):
        def generate(self, preferences):
            return super().generate(preferences, now=datetime(2026, 12, 1, tzinfo=timezone.utc))

    monkeypatch.setattr(itineraries, "ItineraryService", FixedClockService)
    # This HTTP/database test intentionally keeps embeddings offline and disabled.
    monkeypatch.setattr(itineraries, "get_semantic_search", lambda: None)
    statements = []

    def observe(connection, cursor, statement, parameters, context, executemany):
        assert statement.lstrip().upper().startswith("SELECT")
        statements.append(statement)

    with engine.connect() as connection:
        transaction = connection.begin()
        previous = app.dependency_overrides.copy()
        try:
            connection.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            with Session(bind=connection, autoflush=False, expire_on_commit=False,
                         join_transaction_mode="rollback_only") as session:
                app.dependency_overrides[get_db] = lambda: session
                app.dependency_overrides[get_current_user] = lambda: object()
                event.listen(connection, "before_cursor_execute", observe)
                try:
                    with TestClient(app) as client:
                        response = client.post(URL, json=REQUEST)
                finally:
                    event.remove(connection, "before_cursor_execute", observe)
                assert response.status_code == 200
                result = PlanningResult.model_validate(response.json())
                assert len(result.itineraries) == 3
                assert len(statements) <= 8
                assert not session.new and not session.dirty and not session.deleted
                for trip in result.itineraries:
                    assert len(trip.days) == 4 and len(trip.hotel.nights) == 3
                    assert trip.costs.total <= Decimal(REQUEST["total_budget"])
                    assert trip.costs.total == trip.costs.flights + trip.costs.hotels + trip.costs.activities
        finally:
            app.dependency_overrides.clear()
            app.dependency_overrides.update(previous)
            if transaction.is_active:
                transaction.rollback()
