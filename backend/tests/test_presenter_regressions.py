"""Concise grounded summaries, safe fallback and cache behavior."""

from dataclasses import replace
from unittest.mock import Mock

from app.schemas.itinerary import PlanningResult
from app.schemas.semantic import ActivityHighlight, ItineraryPresentation
from app.services.itinerary_presenter import ItineraryPresenter
from test_conversation_service import COMPLETE, conversation, extraction, say
from test_itinerary_planner import inventory, plan, preferences


def three_hotels():
    data = inventory()
    return plan(replace(data, hotels=tuple(replace(data.hotels[0], id=i, name=f"Hotel verificato {i}")
                                           for i in range(1, 4))), preferences(activity_preferences=[]))


def provider_for(result):
    provider = Mock()
    provider.present.return_value = ItineraryPresentation(highlights=[ActivityHighlight(
        proposal_index=i, activity_id=trip.days[0].activity.activity_id)
        for i, trip in enumerate(result.itineraries)])
    return provider


def test_similar_proposals_are_concise_without_repeating_activity_descriptions():
    result = three_hotels()
    assert len(result.itineraries) == 3
    original = result.model_dump_json()
    text, fallback = ItineraryPresenter(provider_for(result)).render(result)
    assert not fallback and len(text.splitlines()) == 3
    assert text.count("In evidenza:") == 1 and text.count("Stesso insieme di attivita della proposta 1.") == 2
    for trip, line in zip(result.itineraries, text.splitlines()):
        assert trip.hotel.name in line and f"EUR {trip.costs.total:.2f}" in line
        assert trip.start_date.isoformat() in line and trip.end_date.isoformat() in line
        assert "3 attivita distinte" in line and "Descrizione test" not in line
    assert result.model_dump_json() == original


def test_different_sets_highlight_new_official_activities_even_if_provider_repeats_choice():
    first = plan(prefs=preferences(activity_preferences=[])).itineraries[0]
    second = first.model_copy(deep=True)
    # Keep one shared activity but add a distinct, officially selected activity.
    original = second.days[-1].activity
    new = original.model_copy(update={"activity_id": 999, "name": "Laboratorio verificato"})
    second = second.model_copy(update={"days": [*second.days[:-1], second.days[-1].model_copy(update={"activity": new})]})
    result = PlanningResult(itineraries=[first, second])
    provider = provider_for(result)
    text, fallback = ItineraryPresenter(provider).render(result)
    assert not fallback and "In evidenza: Laboratorio verificato." in text.splitlines()[1]
    assert "Descrizione test" not in text


def test_fallback_is_deterministic_and_cached_without_new_provider_calls():
    result = three_hotels()
    provider = provider_for(result)
    provider.present.side_effect = RuntimeError("PRIVATE_SECRET")
    service, _, planner = conversation(extraction(**COMPLETE), extraction("generate_itinerary"), result=result)
    service.presenter = ItineraryPresenter(provider)
    first = say(service)
    second = say(service, state=first.state)
    assert first.presentation_fallback and second.presentation_fallback and second.reused_result
    assert first.message == second.message and "PRIVATE_SECRET" not in second.message
    provider.present.assert_called_once()
    planner.generate.assert_called_once()
    assert first.planning_result == second.planning_result == result


def test_mutating_provider_only_changes_defensive_copy_and_triggers_safe_fallback():
    result = three_hotels()
    before = result.model_dump_json()
    provider = Mock()
    def mutate(copy):
        copy.itineraries.clear()
        return ItineraryPresentation(highlights=[])
    provider.present.side_effect = mutate
    text, fallback = ItineraryPresenter(provider).render(result)
    assert fallback and "Hotel verificato" in text and result.model_dump_json() == before
