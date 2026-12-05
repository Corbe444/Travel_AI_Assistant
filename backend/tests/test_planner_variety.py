"""Ranking regressions: soft variety, unchanged feasibility and determinism."""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import pytest

from app.services.itinerary_planner import ItineraryPlanner, PlannerConfig, rank_key
from test_itinerary_planner import NOW, START, inventory, preferences


def scored_plan(data=None, *, penalty="0.15", scores=None, prefs=None, **config):
    scores = scores or {1: Decimal("0.90"), 2: Decimal("0.86"), 3: Decimal("0.84")}
    return ItineraryPlanner(PlannerConfig(repeat_activity_penalty=Decimal(penalty), **config),
                            relevance=lambda activity, _: scores[activity.activity_id]).plan(
        prefs or preferences(activity_preferences=[]), data or inventory(), now=NOW)


def test_close_similarity_prefers_variety_and_penalty_is_visible_in_final_rank():
    repeated = scored_plan(penalty="0").itineraries[0]
    varied = scored_plan().itineraries[0]
    assert repeated.activity_variety == 1 and repeated.relevance_score == Decimal("3.60")
    assert varied.activity_variety == 3 and varied.repetition_penalty == Decimal("0.15")
    assert varied.relevance_score == Decimal("3.50")
    assert rank_key(varied)[1] == Decimal("-3.35")
    assert len(varied.days) == 4 and varied.costs.total <= varied.total_budget
    # Compare exactly the two schedules under the same policy, not raw scores.
    repeated_with_penalty = repeated.model_copy(update={"repetition_penalty": Decimal("0.45")})
    assert rank_key(varied) < rank_key(repeated_with_penalty)


def test_similarity_still_matters_when_alternatives_are_poor():
    trip = scored_plan(scores={1: Decimal("0.9"), 2: Decimal("0.1"), 3: Decimal("0.1")}).itineraries[0]
    assert trip.activity_variety == 1
    assert {day.activity.activity_id for day in trip.days} == {1}
    assert trip.repetition_penalty == Decimal("0.45")


def test_explicit_category_precedes_even_an_extreme_variety_penalty():
    trip = scored_plan(penalty="100", prefs=preferences(activity_preferences=["relax"])).itineraries[0]
    assert all(day.activity.category == "relax" for day in trip.days)
    assert trip.relevant_activity_days == 4 and trip.repetition_penalty == 300
    assert trip.costs.total == Decimal("405.00")


@pytest.mark.parametrize("reason", ["budget", "capacity", "inventory", "timing"])
def test_repetition_remains_allowed_when_only_one_activity_is_feasible(reason):
    data = inventory()
    prefs = preferences(activity_preferences=[], total_budget=Decimal("405.00") if reason == "budget" else Decimal("1000"))
    if reason == "inventory":
        data = replace(data, activities=tuple(a for a in data.activities if a.category == "relax"))
    elif reason == "capacity":
        data = replace(data, activities=tuple(replace(a, available_slots=1) if a.category != "relax" else a
                                              for a in data.activities))
    elif reason == "timing":
        data = replace(data, activities=tuple(replace(a, end_at=a.start_at) if a.category != "relax" else a
                                              for a in data.activities))
    trip = scored_plan(data, prefs=prefs).itineraries[0]
    assert trip.activity_variety == 1 and len(trip.days) == prefs.duration_days
    assert all(day.activity.category == "relax" and day.activity.participants == prefs.travelers for day in trip.days)
    assert trip.costs.total <= prefs.total_budget and trip.costs.remaining_budget >= 0


def two_weeks():
    first, second = inventory(), inventory(START + timedelta(days=7))
    hotel = first.hotels[0]
    nights = (*hotel.nights, *(replace(n, id=n.id + 100) for n in second.hotels[0].nights))
    hotels = tuple(replace(hotel, id=i, name=f"Hotel {i}",
                           nights=tuple(replace(n, id=n.id + i * 1000) for n in nights)) for i in range(1, 4))
    return replace(first,
        flights=(*first.flights, *(replace(f, id=f.id + 100) for f in second.flights)),
        hotels=hotels,
        activities=(*first.activities, *(replace(a, id=a.id + 10000, activity_id=a.activity_id + 10)
                                        for a in second.activities)))


def weekly_plan(data, *, diversify=True, alternative="0.88"):
    scores = {a.activity_id: Decimal("0.90" if a.activity_id <= 3 else alternative) for a in data.activities}
    return scored_plan(data, scores=scores, diversify_proposals=diversify)


def test_comparable_proposals_diversify_activity_sets_without_requiring_different_cities():
    data = two_weeks()
    original = weekly_plan(data, diversify=False)
    result = weekly_plan(data)
    assert {trip.start_date for trip in original.itineraries} == {START}
    assert {trip.start_date for trip in result.itineraries} == {START, START + timedelta(days=7)}
    assert len(result.itineraries) == 3 and {t.destination.city_id for t in result.itineraries} == {1}
    assert result.diagnostics.proposal_diversified
    assert result.itineraries == sorted(result.itineraries, key=rank_key)
    assert result.diagnostics.proposal_candidates_retained == 6
    for trip in result.itineraries:
        assert trip.costs.total <= trip.total_budget and trip.travelers == 2
        assert len(trip.days) == 4 and len(trip.hotel.nights) == 3
        assert trip.days[0].activity.start_at >= trip.outbound_flight.arrival_at + timedelta(hours=2)
        assert trip.days[-1].activity.end_at <= trip.return_flight.departure_at - timedelta(hours=2)
        assert all(day.activity.participants == 2 for day in trip.days)


def test_proposal_diversity_does_not_force_semantically_poor_alternatives():
    result = weekly_plan(two_weeks(), alternative="0.10")
    assert {trip.start_date for trip in result.itineraries} == {START}
    assert not result.diagnostics.proposal_diversified


def test_variety_is_deterministic_for_reversed_inventory_order():
    data = two_weeks()
    reversed_data = replace(data, flights=tuple(reversed(data.flights)), hotels=tuple(reversed(data.hotels)),
                            activities=tuple(reversed(data.activities)))
    assert weekly_plan(data).model_dump_json() == weekly_plan(reversed_data).model_dump_json()


@pytest.mark.parametrize("field,value", [
    ("repeat_activity_penalty", "-0.1"), ("repeat_activity_penalty", "NaN"),
    ("repeat_activity_penalty", "Infinity"), ("proposal_diversity_tolerance", "-1"),
    ("proposal_diversity_tolerance", "NaN"), ("proposal_candidate_limit", 2),
])
def test_invalid_variety_configuration_is_rejected(field, value):
    with pytest.raises(ValueError):
        PlannerConfig(**{field: value})
