from time import perf_counter

import pytest
from sqlalchemy import event

from app.rag.vector_store import ChromaActivityStore
from app.services.itinerary_service import ItineraryService
from app.services.semantic_search_service import SemanticSearchService
from rag_helpers import FakeEmbeddings
from scripts.seed_vector_database import activity_documents
from test_itinerary_service_integration import NOW, fingerprints, preferences, session

pytestmark = pytest.mark.integration


def test_150_postgres_activities_index_and_semantic_planning_are_read_only(session, tmp_path):
    before = fingerprints(session)
    docs = activity_documents(session)
    assert len(docs) == 150
    assert all("Descrizione:" in doc.document and "Nazione:" in doc.document for doc in docs)
    assert all("price" not in doc.metadata and "available_slots" not in doc.metadata for doc in docs)
    embeddings = FakeEmbeddings()
    store = ChromaActivityStore(tmp_path, embeddings)
    assert store.synchronize(docs)["total"] == 150
    assert store.synchronize(docs)["updated"] == 0
    statements = []

    def observe(connection, cursor, statement, parameters, context, executemany):
        assert statement.lstrip().upper().startswith("SELECT")
        statements.append(statement)

    connection = session.connection()
    event.listen(connection, "before_cursor_execute", observe)
    try:
        started = perf_counter()
        result = ItineraryService(session, semantic_search=SemanticSearchService(store)).generate(
            preferences(), now=NOW, text_preferences=("cucina autentica e posti tranquilli",))
        elapsed = perf_counter() - started
    finally:
        event.remove(connection, "before_cursor_execute", observe)
    assert len(statements) == 8 and len(embeddings.calls) == 2  # One index batch, one request embedding.
    assert result.diagnostics.semantic_status == "applied" and result.retrieved_activities
    assert len(result.itineraries) == 3
    selected = {day.activity.activity_id for trip in result.itineraries for day in trip.days}
    assert {hit.activity_id for hit in result.retrieved_activities} <= selected
    for trip in result.itineraries:
        assert len(trip.days) == 4 and len(trip.hotel.nights) == 3
        assert trip.destination.country == "IT" and trip.costs.total <= preferences().total_budget
        assert trip.costs.total == trip.costs.flights + trip.costs.hotels + trip.costs.activities
    assert before == fingerprints(session)
    assert not session.new and not session.dirty and not session.deleted
    print(f"RAG mock/real Chroma: {elapsed:.3f}s, {len(statements)} SELECTs, "
          f"{result.diagnostics.hotel_combinations_considered} hotel combinations, one query embedding.")


def test_missing_chroma_index_preserves_deterministic_proposals(session, tmp_path):
    baseline = ItineraryService(session).generate(preferences(), now=NOW)
    embeddings = FakeEmbeddings()
    unavailable = SemanticSearchService(ChromaActivityStore(tmp_path / "absent", embeddings))
    result = ItineraryService(session, semantic_search=unavailable).generate(preferences(), now=NOW)
    assert result.itineraries == baseline.itineraries
    assert result.diagnostics.semantic_status == "fallback"
    assert result.diagnostics.semantic_fallback_reason == "index_unavailable"
    assert not embeddings.calls and not (tmp_path / "absent").exists()
