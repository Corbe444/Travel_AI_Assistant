from app.rag.embeddings import VectorError
from app.schemas.semantic import SemanticResult

CATEGORY_TEXT = {
    "culture": "cultura arte musei storia", "food": "gastronomia cucina cibo locale",
    "nature": "natura paesaggi escursioni", "adventure": "avventura sport esplorazione",
    "relax": "relax benessere tranquillita",
    "sport": "sport bicicletta movimento attivita fisica",
    "entertainment": "intrattenimento teatro musica spettacoli giochi",
}


class SemanticSearchService:
    def __init__(self, store):
        self.store = store

    def search(self, preferences, activities, text_preferences=()):
        texts = sorted(set(value.strip() for value in text_preferences if value.strip()))
        categories = [CATEGORY_TEXT.get(value, value) for value in sorted(set(preferences.activity_preferences))]
        if not (texts or categories) or not activities:
            return SemanticResult()
        ids = {activity.activity_id for activity in activities}
        cities = {activity.city_id for activity in activities}
        try:
            hits = self.store.search(". ".join(categories + texts), candidate_ids=ids,
                                     country=preferences.country, city_ids=cities)
            if {hit.activity_id for hit in hits} != ids:
                return SemanticResult(status="fallback", fallback_reason="incomplete_index")
            # A corrupted/stale index must not attach an activity to a different city/category.
            metadata = {activity.activity_id: (activity.city_id, activity.category) for activity in activities}
            if any(hit.country != preferences.country or (hit.city_id, hit.category) != metadata[hit.activity_id] for hit in hits):
                return SemanticResult(status="fallback", fallback_reason="incompatible_index")
            return SemanticResult(hits=hits, status="applied")
        except VectorError as error:
            return SemanticResult(status="fallback", fallback_reason=error.code)
        except Exception:
            return SemanticResult(status="fallback", fallback_reason="index_unavailable")
