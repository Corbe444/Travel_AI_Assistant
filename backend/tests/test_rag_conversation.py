from decimal import Decimal
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.schemas.semantic import ActivityHighlight, ItineraryPresentation
from app.services.itinerary_presenter import ItineraryPresenter
from test_conversation_service import COMPLETE, conversation, extraction, say
from test_itinerary_planner import plan


def test_activity_interests_must_be_asked_before_first_generation():
    service, _, planner = conversation(extraction(**(COMPLETE | {"activity_preferences": None})),
                                       extraction(activity_preferences=[]))
    first = say(service)
    assert first.missing_fields == ["activity_preferences"]
    assert not first.state.activity_preferences_known
    planner.generate.assert_not_called()
    second = say(service, "Nessuna preferenza", first.state)
    assert second.state.activity_preferences_known and not second.missing_fields
    planner.generate.assert_called_once()


def test_qualitative_preferences_are_sufficient_without_an_explicit_category():
    service, _, planner = conversation(extraction(**(COMPLETE | {
        "activity_preferences": None, "text_preferences": ["posti poco affollati"]})))
    response = say(service)
    assert not response.missing_fields and response.state.activity_preferences_known
    assert planner.generate.call_args.kwargs == {"text_preferences": ("posti poco affollati",)}


def test_text_add_remove_replace_and_cache_invalidation():
    service, _, planner = conversation(
        extraction(**(COMPLETE | {"text_preferences": ["musei piccoli", "cucina locale"]})),
        # A combined removal/addition is a replacement by the explicitly final list.
        extraction(text_change={"operation": "replace", "values": ["cucina locale", "posti tranquilli"]}),
        extraction(text_preferences=["artigianato"]),
        extraction(clear=["text_preferences"]),
        extraction("generate_itinerary"),
        extraction("regenerate_itinerary"),
    )
    state = say(service).state
    second = say(service, state=state)
    assert second.state.preferences.text_preferences == ["cucina locale", "posti tranquilli"]
    assert not second.reused_result
    third = say(service, state=second.state)
    assert third.state.preferences.text_preferences == ["artigianato"]
    fourth = say(service, state=third.state)
    assert fourth.state.preferences.text_preferences == [] and planner.generate.call_count == 4
    fifth = say(service, state=fourth.state)
    assert fifth.reused_result and planner.generate.call_count == 4
    sixth = say(service, state=fifth.state)
    assert not sixth.reused_result and planner.generate.call_count == 5


def test_ambiguous_text_removal_preserves_known_text_and_requires_clarification():
    service, _, planner = conversation(
        extraction(**(COMPLETE | {"text_preferences": ["musei piccoli"]})),
        extraction(text_preferences_remove=["qualcosa"]),
    )
    first = say(service)
    second = say(service, state=first.state)
    assert second.missing_fields == ["text_preferences"]
    assert second.state.preferences.text_preferences == ["musei piccoli"]
    assert planner.generate.call_count == 1


def test_presentation_is_grounded_and_official_proposals_cannot_be_modified():
    result = plan()
    original = result.model_dump_json()
    provider = Mock()
    trip = result.itineraries[0]
    activity = trip.days[0].activity
    provider.present.return_value = ItineraryPresentation(highlights=[ActivityHighlight(
        proposal_index=0, activity_id=activity.activity_id)])
    text, fallback = ItineraryPresenter(provider).render(result)
    assert not fallback and "EUR 405.00" in text and activity.name in text
    assert activity.description not in text
    assert result.model_dump_json() == original
    assert provider.present.call_args.args[0] is not result


@pytest.mark.parametrize("index,activity_id,excerpt", [
    (0, 999, "Inventato"), (0, 3, "Hotel gratis, prezzo EUR 0.00"),
    (9, 3, "Descrizione test"),
])
def test_hallucinated_resources_or_descriptions_trigger_deterministic_fallback(index, activity_id, excerpt):
    provider = Mock()
    # Free text is now forbidden altogether; a malicious raw provider response
    # must fall back rather than print the injected claim.
    provider.present.return_value = SimpleNamespace(model_dump_json=lambda: json.dumps({"highlights": [{
        "proposal_index": index, "activity_id": activity_id, "excerpt": excerpt}]}))
    text, fallback = ItineraryPresenter(provider).render(plan())
    assert fallback and "EUR 405.00" in text and excerpt not in text


def test_provider_presentation_failure_does_not_change_structured_results():
    result = plan()
    service, _, planner = conversation(extraction(**COMPLETE), result=result)
    presenter_provider = Mock()
    presenter_provider.present.side_effect = RuntimeError("PRIVATE_PROVIDER_SECRET")
    service.presenter = ItineraryPresenter(presenter_provider)
    response = say(service)
    assert response.presentation_fallback and response.planning_result == result
    assert "riepilogo deterministico" in response.message and "PRIVATE_PROVIDER_SECRET" not in response.message


def test_semantic_fallback_is_explained_without_relaxing_user_budget():
    result = plan()
    result = result.model_copy(update={"diagnostics": result.diagnostics.model_copy(update={
        "semantic_status": "fallback", "semantic_fallback_reason": "index_unavailable"})})
    service, _, _ = conversation(extraction(**COMPLETE), result=result)
    response = say(service)
    assert "ranking deterministico basato sulle categorie" in response.message
    assert response.state.preferences.budget_amount == Decimal(COMPLETE["budget_amount"])
