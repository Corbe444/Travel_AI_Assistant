"""Opt-in integration: RUN_REAL_EMBEDDINGS=1, with the public model cached locally."""

import os
from time import perf_counter

import pytest

from app.rag.vector_store import ChromaActivityStore
from scripts.seed_vector_database import activity_documents
from test_itinerary_service_integration import NOW, preferences, session

pytestmark = [pytest.mark.real_embeddings, pytest.mark.skipif(
    os.environ.get("RUN_REAL_EMBEDDINGS") != "1", reason="Real CPU model check is explicit opt-in.")]


def test_real_multilingual_model_italian_retrieval_persistence_and_dimension(session, tmp_path):
    from app.config import settings
    from app.rag.factory import embedding_provider

    embedder = embedding_provider(settings)
    docs = activity_documents(session)
    assert len(docs) == 150
    store = ChromaActivityStore(tmp_path, embedder)
    started = perf_counter()
    assert store.synchronize(docs)["total"] == 150
    indexing_seconds = perf_counter() - started
    assert store.synchronize(docs)["updated"] == 0
    vectors = embedder.encode(["Vorrei visitare musei d'arte", "Vorrei assaggiare piatti tradizionali"])
    assert all(len(vector) == 384 for vector in vectors)
    italian = [doc for doc in docs if doc.country == "IT"]
    queries = [
        ("Voglio cucinare piatti tipici e degustare la cucina locale", "food"),
        ("Vorrei osservare dipinti e sculture in un museo d'arte", "culture"),
        ("Vorrei pedalare in bicicletta su un percorso ciclistico", "sport"),
    ]
    for query, category in queries:
        started = perf_counter()
        hits = store.search(query, candidate_ids={doc.activity_id for doc in italian},
                            country="IT", city_ids={doc.city_id for doc in italian})
        elapsed = perf_counter() - started
        assert hits[0].category == category
        assert all(hit.country == "IT" for hit in hits)
        assert -1 <= hits[0].similarity <= 1
        print(f"CPU Italian query: expected={category}, top={hits[0].category}, "
              f"similarity={hits[0].similarity:.4f}, latency={elapsed:.3f}s")
    reopened = ChromaActivityStore(tmp_path, embedder)
    assert reopened._collection().count() == 150
    from app.services.itinerary_service import ItineraryService
    from app.services.semantic_search_service import SemanticSearchService

    started = perf_counter()
    result = ItineraryService(session, semantic_search=SemanticSearchService(store)).generate(
        preferences(), now=NOW, text_preferences=("cucina autentica e posti poco affollati",))
    assert len(result.itineraries) == 3 and result.diagnostics.semantic_status == "applied"
    assert all(trip.costs.total <= preferences().total_budget and len(trip.days) == 4 for trip in result.itineraries)
    assert not session.new and not session.dirty and not session.deleted
    print(f"Warm CPU embedding + retrieval + full itinerary generation: {perf_counter() - started:.3f}s")
    print(f"CPU model load + 150 documents indexing: {indexing_seconds:.3f}s")
