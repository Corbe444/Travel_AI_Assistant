"""Run against the existing seeded database, always in READ ONLY transactions."""

import hashlib
from datetime import datetime, timezone
from decimal import Decimal
from time import perf_counter

import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.schemas.preferences import TravelPreferences
from app.services.itinerary_planner import rank_key

pytestmark = pytest.mark.integration
NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


@pytest.fixture
def session():
    # Lazy imports keep the pure planner suite independent of DB configuration.
    from app.database import engine

    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            connection.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            with Session(bind=connection, autoflush=False, expire_on_commit=False,
                         join_transaction_mode="rollback_only") as session:
                yield session
        finally:
            if transaction.is_active:
                transaction.rollback()


def preferences(**changes):
    return TravelPreferences(**(dict(
        country="IT", month=12, year=2026, departure_airport="MXP", duration_days=4,
        travelers=2, total_budget=Decimal("1000.00"), activity_preferences=["culture", "food"],
    ) | changes))


def fingerprints(session):
    from app import models  # noqa: F401
    from app.database import Base

    values = {}
    for name, table in sorted(Base.metadata.tables.items()):
        digest, count = hashlib.sha256(), 0
        for row in session.execute(select(table).order_by(table.c.id)).yield_per(2000):
            digest.update(repr(tuple(row)).encode())
            count += 1
        values[name] = count, digest.hexdigest()
    return values


def test_seeded_generation_query_count_determinism_and_no_database_changes(session):
    from app.services.itinerary_service import ItineraryService

    before = fingerprints(session)
    assert before["flights"][0] >= 36500, "Richiesto il catalogo sintetico già popolato."
    statements = []

    def observe(connection, cursor, statement, parameters, context, executemany):
        assert statement.lstrip().upper().startswith("SELECT"), "Il motore deve eseguire solo SELECT."
        statements.append(statement)

    connection = session.connection()
    event.listen(connection, "before_cursor_execute", observe)
    try:
        started = perf_counter()
        result = ItineraryService(session).generate(preferences(), now=NOW)
        elapsed = perf_counter() - started
        query_count = len(statements)
        second = ItineraryService(session).generate(preferences(), now=NOW)
        assert len(statements) == 2 * query_count
    finally:
        event.remove(connection, "before_cursor_execute", observe)

    assert len(result.itineraries) == 3
    assert query_count <= 8
    assert result.itineraries == sorted(result.itineraries, key=rank_key)
    assert result.model_dump_json() == second.model_dump_json()
    for trip in result.itineraries:
        assert trip.costs.total <= preferences().total_budget
        assert len(trip.days) == 4 and len(trip.hotel.nights) == 3
        assert trip.costs.total == trip.costs.flights + trip.costs.hotels + trip.costs.activities
        assert all(day.activity.participants == 2 for day in trip.days)
    assert not session.new and not session.dirty and not session.deleted
    assert before == fingerprints(session)
    print(f"\nIT December: {elapsed:.3f}s, {query_count} SELECT, "
          f"{result.diagnostics.flight_pairs_considered} flight pairs, "
          f"{result.diagnostics.hotel_combinations_considered} hotels; "
          f"best EUR {result.itineraries[0].costs.total}.")


@pytest.mark.parametrize("country,month,year", [("PT", 3, 2027), ("GR", 3, 2027), ("IT", 11, 2027)])
def test_other_destinations_and_calendar_periods(session, country, month, year):
    from app.services.itinerary_service import ItineraryService

    result = ItineraryService(session).generate(
        preferences(country=country, month=month, year=year, total_budget=Decimal("2000.00")), now=NOW,
    )
    assert result.itineraries
    assert all(t.destination.country == country for t in result.itineraries)
    assert all(t.outbound_flight.departure_at.month == month for t in result.itineraries)
    assert all(t.costs.remaining_budget >= 0 for t in result.itineraries)


@pytest.mark.parametrize("changes,expected", [
    ({"country": "ZZ"}, "unknown_country"),
    ({"departure_airport": "ZZZ"}, "unknown_airport"),
    ({"year": 2028}, "flights_unavailable"),
    ({"total_budget": Decimal("1.00")}, "budget_insufficient"),
])
def test_verified_failure_reasons(session, changes, expected):
    from app.services.itinerary_service import ItineraryService

    result = ItineraryService(session).generate(preferences(**changes), now=NOW)
    assert not result.itineraries
    assert result.issues[0].code == expected


def test_guaranteed_seed_budget_scenario(session):
    from app.services.itinerary_service import ItineraryService

    result = ItineraryService(session).generate(
        preferences(total_budget=Decimal("405.00"), activity_preferences=["relax"]), now=NOW,
    )
    assert result.itineraries
    assert all(t.costs.total <= Decimal("405.00") for t in result.itineraries)
