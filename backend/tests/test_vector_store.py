from dataclasses import replace
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.rag.embeddings import SentenceTransformerEmbeddings, VectorError, validate_embeddings
from app.rag.vector_store import ChromaActivityStore
from rag_helpers import FakeEmbeddings, documents


def test_150_documents_dimension_persistence_and_idempotent_updates(tmp_path):
    embedding = FakeEmbeddings()
    store = ChromaActivityStore(tmp_path, embedding)
    docs = [replace(documents()[0], activity_id=i, document=f"Museo {i}") for i in range(1, 151)]
    assert store.synchronize(docs) == dict(total=150, updated=150, deleted=0)
    rows = store._collection().get(include=["embeddings", "metadatas"])
    assert set(rows["ids"]) == {str(i) for i in range(1, 151)}
    assert all(len(vector) == 384 for vector in rows["embeddings"])
    assert set(rows["metadatas"][0]) == {"activity_id", "city_id", "country", "category"}
    assert store.synchronize(docs) == dict(total=150, updated=0, deleted=0)
    assert len(embedding.calls) == 1
    updated = [replace(docs[0], document="Nuova descrizione di arte"), *docs[1:-1]]
    assert store.synchronize(updated) == dict(total=149, updated=1, deleted=1)
    assert len(embedding.calls[-1]) == 1
    reopened = ChromaActivityStore(tmp_path, FakeEmbeddings())
    assert reopened._collection().count() == 149
    assert reopened._collection().get(ids=["1"])["documents"] == ["Nuova descrizione di arte"]
    assert reopened._collection().get(ids=["150"])["ids"] == []


def test_italian_query_geo_ids_and_cosine_similarity(tmp_path):
    embedding = FakeEmbeddings()
    store = ChromaActivityStore(tmp_path, embedding)
    store.synchronize(documents())
    hits = store.search("Vorrei visitare musei di arte", candidate_ids={1, 2, 3}, country="IT", city_ids={1})
    assert [hit.activity_id for hit in hits] == [1, 2]
    assert hits[0].similarity == Decimal("1.0") and hits[1].similarity == Decimal("0.0")
    assert all(hit.country == "IT" and hit.city_id == 1 for hit in hits)
    assert [hit.activity_id for hit in store.search("cucina locale", candidate_ids={2}, country="IT", city_ids={1})] == [2]
    assert store.search("arte", candidate_ids={1}, country="ES", city_ids={2}) == []
    assert len(embedding.calls) == 4  # One document batch plus one embedding per query.


def test_empty_candidate_set_never_accesses_index_or_embedding(tmp_path):
    embedding = FakeEmbeddings()
    store = ChromaActivityStore(tmp_path, embedding)
    assert store.search("arte", candidate_ids=set(), country="IT", city_ids=set()) == []
    assert not embedding.calls and not list(tmp_path.iterdir())


def test_cosine_distance_two_is_negative_one_similarity_and_still_returned(tmp_path):
    store = ChromaActivityStore(tmp_path, FakeEmbeddings())
    store.synchronize(documents()[:1])
    store._collection().upsert(ids=["1"], embeddings=[[-1.0] + [0.0] * 383])
    hits = store.search("musei arte", candidate_ids={1}, country="IT", city_ids={1})
    assert len(hits) == 1 and hits[0].similarity == Decimal("-1.0")


@pytest.mark.parametrize("field,value", [("embedding_model", "other"), ("embedding_revision", "other"),
                                        ("embedding_dimensions", 768), ("distance_metric", "l2")])
def test_incompatible_manifest_is_detected_without_overwrite(tmp_path, field, value):
    store = ChromaActivityStore(tmp_path, FakeEmbeddings())
    store.synchronize(documents())
    collection = store._collection()
    collection.modify(metadata=collection.metadata | {field: value})
    with pytest.raises(VectorError, match="incompatible_index"):
        store.synchronize(documents())
    assert collection.count() == 3


def test_interrupted_sync_is_not_used_for_search_and_can_be_repaired(tmp_path):
    store = ChromaActivityStore(tmp_path, FakeEmbeddings())
    store.synchronize(documents())
    store._collection().modify(metadata=store.manifest | {"sync_state": "building"})
    with pytest.raises(VectorError):
        store.search("arte", candidate_ids={1}, country="IT", city_ids={1})
    assert store.synchronize(documents())["total"] == 3
    assert store.search("arte", candidate_ids={1}, country="IT", city_ids={1})


@pytest.mark.parametrize("vectors,count", [([], 1), ([[1.0] * 383], 1),
                                          ([[0.0] * 384], 1), ([[float("nan")] * 384], 1)])
def test_invalid_embedding_dimensions_and_values_are_rejected(vectors, count):
    with pytest.raises(VectorError, match="embedding_error"):
        validate_embeddings(vectors, count)


def test_cpu_adapter_lazy_loads_without_download_and_reuses_model(monkeypatch, tmp_path):
    import sys

    encoder = Mock()
    encoder.get_embedding_dimension.return_value = 384
    encoder.encode.return_value = SimpleNamespace(tolist=lambda: [[1.0] + [0.0] * 383])
    factory = Mock(return_value=encoder)
    monkeypatch.setitem(sys.modules, "sentence_transformers", SimpleNamespace(SentenceTransformer=factory))
    model = SentenceTransformerEmbeddings(cache_directory=tmp_path)
    factory.assert_not_called()
    assert len(model.encode(["musei"])[0]) == 384
    model.encode(["cucina"])
    factory.assert_called_once()
    assert factory.call_args.kwargs["device"] == "cpu"
    assert factory.call_args.kwargs["local_files_only"] is True
    assert factory.call_args.kwargs["token"] is False
    assert encoder.encode.call_args.kwargs["normalize_embeddings"] is True


def test_actual_l2_index_is_rejected_even_with_a_cosine_manifest(tmp_path):
    import chromadb
    from chromadb.config import Settings

    store = ChromaActivityStore(tmp_path, FakeEmbeddings())
    client = chromadb.PersistentClient(path=str(tmp_path), settings=Settings(anonymized_telemetry=False))
    client.create_collection(store.collection_name, embedding_function=None,
                             metadata=store.manifest | {"sync_state": "ready"},
                             configuration={"hnsw": {"space": "l2"}})
    with pytest.raises(VectorError, match="incompatible_index"):
        store.synchronize(documents())
