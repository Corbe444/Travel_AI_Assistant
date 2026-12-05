"""Chroma adapter; explicit embeddings, model manifest and idempotent synchronization."""

from dataclasses import dataclass
from decimal import Decimal
from math import isfinite
from pathlib import Path
from threading import RLock

from app.rag.embeddings import DIMENSIONS, EmbeddingProvider, VectorError, validate_embeddings
from app.schemas.semantic import RetrievedActivity


@dataclass(frozen=True)
class ActivityDocument:
    activity_id: int
    city_id: int
    country: str
    category: str
    document: str

    @property
    def metadata(self):
        return dict(activity_id=self.activity_id, city_id=self.city_id,
                    country=self.country, category=self.category)


class ChromaActivityStore:
    collection_name = "travel_activities"

    def __init__(self, path: Path, embeddings: EmbeddingProvider):
        self.path = Path(path)
        self.embeddings = embeddings
        self._client = None
        self._lock = RLock()

    @property
    def manifest(self):
        return dict(embedding_model=self.embeddings.model_name, embedding_dimensions=DIMENSIONS,
                    embedding_revision=self.embeddings.revision, distance_metric="cosine", document_schema=1)

    def _collection(self, *, create=False):
        if not create and not (self.path / "chroma.sqlite3").exists():
            raise VectorError()
        if self._client is None:
            import chromadb
            from chromadb.config import Settings

            self._client = chromadb.PersistentClient(
                path=str(self.path), settings=Settings(anonymized_telemetry=False),
            )
        try:
            collection = self._client.get_collection(self.collection_name, embedding_function=None)
        except Exception as error:
            from chromadb.errors import NotFoundError

            if not create or not isinstance(error, NotFoundError):
                raise VectorError() from None
            collection = self._client.create_collection(
                self.collection_name, embedding_function=None,
                metadata=self.manifest | {"sync_state": "ready"},
                configuration={"hnsw": {"space": "cosine", "num_threads": 2}},
            )
        if any((collection.metadata or {}).get(key) != value for key, value in self.manifest.items()):
            raise VectorError("incompatible_index")
        if (collection.configuration_json.get("hnsw") or {}).get("space") != "cosine":
            raise VectorError("incompatible_index")
        if not create and collection.metadata.get("sync_state") != "ready":
            raise VectorError()
        return collection

    def synchronize(self, documents: list[ActivityDocument]):
        """The caller supplies a complete PostgreSQL snapshot; stale IDs are deleted."""
        with self._lock:
            collection = self._collection(create=True)
            existing = collection.get(include=["documents", "metadatas"])
            old = {key: (doc, meta) for key, doc, meta in zip(
                existing["ids"], existing["documents"], existing["metadatas"], strict=True)}
            wanted = {str(doc.activity_id): doc for doc in documents}
            if len(wanted) != len(documents):
                raise VectorError("incompatible_index")
            changed = [doc for key, doc in wanted.items()
                       if old.get(key) != (doc.document, doc.metadata)]
            stale = sorted(set(old) - set(wanted))
            # Compute first: model errors cannot leave an otherwise healthy index half-updated.
            vectors = (validate_embeddings(self.embeddings.encode([doc.document for doc in changed]), len(changed))
                       if changed else [])
            if changed or stale:
                collection.modify(metadata=self.manifest | {"sync_state": "building"})
                for start in range(0, len(changed), 64):
                    batch = changed[start:start + 64]
                    collection.upsert(ids=[str(doc.activity_id) for doc in batch],
                                      documents=[doc.document for doc in batch],
                                      metadatas=[doc.metadata for doc in batch],
                                      embeddings=vectors[start:start + 64])
                if stale:
                    collection.delete(ids=stale)
            collection.modify(metadata=self.manifest | {"sync_state": "ready"})
            return dict(total=len(wanted), updated=len(changed), deleted=len(stale))

    def search(self, query: str, *, candidate_ids: set[int], country: str, city_ids: set[int]):
        if not candidate_ids:
            return []
        try:
            with self._lock:
                collection = self._collection()
                vectors = validate_embeddings(self.embeddings.encode([query]), 1)
                rows = collection.query(
                    query_embeddings=vectors, ids=[str(value) for value in sorted(candidate_ids)],
                    where={"$and": [{"country": country}, {"city_id": {"$in": sorted(city_ids)}}]},
                    n_results=len(candidate_ids), include=["documents", "metadatas", "distances"],
                )
                hits = []
                for key, document, metadata, distance in zip(
                    rows["ids"][0], rows["documents"][0], rows["metadatas"][0], rows["distances"][0], strict=True,
                ):
                    if (int(key) not in candidate_ids or metadata["activity_id"] != int(key)
                            or metadata["country"] != country or metadata["city_id"] not in city_ids
                            or not isfinite(distance) or not -0.00001 <= distance <= 2.00001):
                        raise VectorError()
                    hits.append(RetrievedActivity(
                        **metadata, document=document,
                        similarity=Decimal(str(max(-1.0, min(1.0, 1.0 - distance)))),
                    ))
                return sorted(hits, key=lambda hit: (-hit.similarity, hit.activity_id))
        except VectorError:
            raise
        except Exception:
            raise VectorError() from None
