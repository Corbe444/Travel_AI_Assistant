from math import sqrt

from app.rag.embeddings import EmbeddingProvider
from app.rag.vector_store import ActivityDocument


class FakeEmbeddings(EmbeddingProvider):
    model_name = "offline-test-embedding"

    def __init__(self):
        self.calls = []

    def encode(self, texts):
        self.calls.append(list(texts))
        vectors = []
        for text in texts:
            value = text.lower()
            tokens = [("muse", "arte", "culture", "cultura"), ("cucin", "cibo", "food", "gastronom"),
                      ("natur", "bosco", "sentier"), ("relax", "tranquill", "benessere")]
            vector = [float(any(token in value for token in group)) for group in tokens] + [0.0] * 380
            if not any(vector):
                vector[4] = 1.0
            norm = sqrt(sum(number * number for number in vector))
            vectors.append([number / norm for number in vector])
        return vectors


def documents():
    return [
        ActivityDocument(1, 1, "IT", "culture", "Museo di arte e cultura"),
        ActivityDocument(2, 1, "IT", "food", "Cucina e gastronomia locale"),
        ActivityDocument(3, 2, "ES", "nature", "Natura nel bosco"),
    ]
