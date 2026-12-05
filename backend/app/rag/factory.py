from functools import lru_cache

from app.rag.embeddings import SentenceTransformerEmbeddings
from app.rag.vector_store import ChromaActivityStore
from app.services.semantic_search_service import SemanticSearchService


def embedding_provider(settings, *, allow_download=False):
    from app.config import ROOT_DIR

    cache = settings.embedding_cache_directory
    return SentenceTransformerEmbeddings(
        settings.embedding_model, cache_directory=cache if cache.is_absolute() else ROOT_DIR / cache,
        allow_download=allow_download, revision=settings.embedding_revision,
    )


def vector_store(settings, *, allow_download=False):
    from app.config import ROOT_DIR

    path = settings.chroma_persist_directory
    return ChromaActivityStore(path if path.is_absolute() else ROOT_DIR / path,
                               embedding_provider(settings, allow_download=allow_download))


@lru_cache(maxsize=1)
def get_semantic_search():
    from app.config import settings

    return SemanticSearchService(vector_store(settings))
