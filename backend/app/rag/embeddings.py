from abc import ABC, abstractmethod
from math import isfinite
from pathlib import Path
from threading import RLock

MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
DIMENSIONS = 384
MODEL_REVISION = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"


class VectorError(Exception):
    def __init__(self, code="index_unavailable"):
        self.code = code
        super().__init__(code)


class EmbeddingProvider(ABC):
    model_name = MODEL_NAME
    dimensions = DIMENSIONS
    revision = MODEL_REVISION

    @abstractmethod
    def encode(self, texts: list[str]) -> list[list[float]]:
        pass


def validate_embeddings(vectors, count):
    if len(vectors) != count:
        raise VectorError("embedding_error")
    for vector in vectors:
        if (len(vector) != DIMENSIONS or not all(isfinite(value) for value in vector)
                or not any(value != 0 for value in vector)):
            raise VectorError("embedding_error")
    return vectors


class SentenceTransformerEmbeddings(EmbeddingProvider):
    def __init__(self, model_name=MODEL_NAME, *, cache_directory: Path | None = None,
                 allow_download=False, revision=MODEL_REVISION):
        self.model_name = model_name
        self.cache_directory = cache_directory
        self.allow_download = allow_download
        self.revision = revision
        self._model = None
        self._lock = RLock()

    def encode(self, texts):
        if not texts:
            return []
        try:
            with self._lock:
                if self._model is None:
                    from sentence_transformers import SentenceTransformer

                    self._model = SentenceTransformer(
                        self.model_name, device="cpu", revision=self.revision,
                        cache_folder=str(self.cache_directory) if self.cache_directory else None,
                        local_files_only=not self.allow_download, token=False,
                        trust_remote_code=False, model_kwargs={"use_safetensors": True},
                    )
                    if self._model.get_embedding_dimension() != DIMENSIONS:
                        raise VectorError("incompatible_index")
                vectors = self._model.encode(texts, batch_size=32, normalize_embeddings=True,
                                             show_progress_bar=False, convert_to_numpy=True).tolist()
            return validate_embeddings(vectors, len(texts))
        except VectorError:
            raise
        except Exception:
            raise VectorError("embedding_error") from None
