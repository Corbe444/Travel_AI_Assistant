from dataclasses import replace
from decimal import Decimal
from unittest.mock import Mock

import pytest

from app.rag.embeddings import VectorError
from app.schemas.semantic import RetrievedActivity
from app.services.itinerary_planner import ItineraryPlanner
from app.services.semantic_search_service import SemanticSearchService
from test_itinerary_planner import NOW, inventory, preferences


def hit(activity_id, category="culture", score="0.5", country="IT"):
    return RetrievedActivity(activity_id=activity_id, city_id=1, country=country,
                             category=category, document="Documento", similarity=Decimal(score))


def test_real_similarity_magnitude_changes_choices_even_when_all_scores_positive():
    prefs = preferences(activity_preferences=[])
    first = ItineraryPlanner(relevance=lambda activity, _: Decimal("0.9") if activity.category == "food" else Decimal("0.1"))
    second = ItineraryPlanner(relevance=lambda activity, _: Decimal("0.9") if activity.category == "culture" else Decimal("0.1"))
    trip1 = first.plan(prefs, inventory(), now=NOW).itineraries[0]
    trip2 = second.plan(prefs, inventory(), now=NOW).itineraries[0]
    assert all(day.activity.category == "food" for day in trip1.days)
    assert all(day.activity.category == "culture" for day in trip2.days)
    assert trip1.relevance_score == Decimal("3.6")
    assert trip2.relevance_score == Decimal("3.6")


def test_explicit_category_coverage_has_priority_over_semantic_similarity():
    planner = ItineraryPlanner(relevance=lambda activity, _: Decimal("-0.8") if activity.category == "relax" else Decimal("0.99"))
    trip = planner.plan(preferences(activity_preferences=["relax"]), inventory(), now=NOW).itineraries[0]
    assert all(day.activity.category == "relax" for day in trip.days)
    assert trip.relevant_activity_days == 4 and trip.relevance_score == Decimal("-3.2")


def test_negative_relevance_never_excludes_only_affordable_valid_daily_activities():
    planner = ItineraryPlanner(relevance=lambda activity, _: Decimal("-1"))
    result = planner.plan(preferences(total_budget=Decimal("405")), inventory(), now=NOW)
    trip = result.itineraries[0]
    assert trip.costs.total == Decimal("405") and len(trip.days) == 4
    assert all(day.activity.category == "relax" for day in trip.days)
    planner._validate(trip, preferences(total_budget=Decimal("405")))


def test_semantic_service_uses_only_relational_candidates_and_one_batched_query():
    store = Mock()
    store.search.return_value = [hit(1), hit(2, "food"), hit(3, "relax")]
    result = SemanticSearchService(store).search(preferences(), inventory().activities,
                                               ("posti tranquilli", "cucina autentica"))
    assert result.status == "applied" and len(result.hits) == 3
    store.search.assert_called_once()
    assert store.search.call_args.kwargs == dict(candidate_ids={1, 2, 3}, country="IT", city_ids={1})
    query = store.search.call_args.args[0]
    assert "posti tranquilli" in query and "cucina autentica" in query and "relax" in query


@pytest.mark.parametrize("reason", ["index_unavailable", "incompatible_index", "embedding_error"])
def test_unavailable_vector_store_falls_back_with_safe_reason(reason):
    store = Mock()
    store.search.side_effect = VectorError(reason)
    result = SemanticSearchService(store).search(preferences(), inventory().activities)
    assert result.status == "fallback" and result.fallback_reason == reason and not result.hits


def test_partial_or_stale_index_falls_back_without_removing_candidates():
    store = Mock()
    store.search.return_value = [hit(1)]
    assert SemanticSearchService(store).search(preferences(), inventory().activities).fallback_reason == "incomplete_index"
    store.search.return_value = [hit(1, country="ES"), hit(2, "food"), hit(3, "relax")]
    assert SemanticSearchService(store).search(preferences(), inventory().activities).fallback_reason == "incompatible_index"


def test_no_interests_or_no_candidates_skip_embedding_search():
    store = Mock()
    service = SemanticSearchService(store)
    assert service.search(preferences(activity_preferences=[]), inventory().activities).status == "not_requested"
    assert service.search(preferences(), ()).status == "not_requested"
    store.search.assert_not_called()
