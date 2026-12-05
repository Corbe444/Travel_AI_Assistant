"""User-observed failure reproduced as a multi-turn, hostile-provider regression."""

import pytest
from pydantic import ValidationError

from app.schemas.conversation import ListPreferenceChange, PreferenceExtraction
from test_conversation_service import COMPLETE, conversation, extraction, say

QUIET = ["posti tranquilli", "poco affollati", "giardini", "esperienze autentiche"]
FOOD = ["esperienze gastronomiche", "laboratori di cucina locale"]


def change(operation, values=()):
    return {"operation": operation, "values": list(values)}


def test_entire_reported_conversation_replacement_ambiguity_echo_confirmation_and_regeneration():
    confirm = "Confermo la gastronomia e i laboratori di cucina locale."
    regenerate = "Genera nuovamente gli itinerari."
    provider_steps = [
        extraction(**(COMPLETE | {"country": "ES", "budget_amount": "500.00",
                                  "budget_unit": "per_person", "activity_preferences": None})),
        extraction(activity_change=change("replace"), text_change=change("replace", QUIET)),
        extraction("modify_preferences", activity_change=change("replace", ["food"]),
                   text_change=change("replace", FOOD)),
        extraction(ambiguous=["activity_preferences", "text_preferences"]),
        # Simulate the erroneous model: it echoes previous values AND alleges a
        # clarification taken from a pure control command. The backend must refuse it.
        extraction("regenerate_itinerary", activity_preferences=["food"], text_preferences=FOOD,
                   clarifications=[{"field": field, "quote": regenerate}
                                   for field in ("activity_preferences", "text_preferences")]),
        extraction("modify_preferences", activity_preferences=["food"], text_preferences=FOOD,
                   clarifications=[{"field": field, "quote": confirm}
                                   for field in ("activity_preferences", "text_preferences")]),
        extraction("regenerate_itinerary", force_regeneration=True),
    ]
    service, _, planner = conversation(*provider_steps)
    first = say(service, "Spagna a marzo 2027, quattro giorni, due persone da MXP, 500 euro a persona.")
    assert first.missing_fields == ["activity_preferences"]
    planner.generate.assert_not_called()
    quiet = say(service, "Ci piacciono i posti tranquilli, poco affollati, i giardini e le esperienze autentiche.", first.state)
    assert quiet.state.preferences.text_preferences == QUIET and planner.generate.call_count == 1
    updated = say(service, "In realtà preferiremmo esperienze gastronomiche e laboratori di cucina locale.", quiet.state)
    assert updated.state.preferences.activity_preferences == ["food"]
    assert updated.state.preferences.text_preferences == FOOD
    assert not updated.state.unresolved_fields and not updated.missing_fields
    assert planner.generate.call_count == 2 and not updated.reused_result
    assert updated.state.preferences.country == "ES" and updated.state.preferences.travelers == 2
    assert updated.state.preferences.budget_unit == "per_person"
    assert planner.generate.call_args.args[0].total_budget == 1000
    assert planner.generate.call_args.kwargs["text_preferences"] == tuple(sorted(FOOD))
    pending = say(service, "Non so se preferisco cultura o sport e non so quali esperienze tenere.", updated.state)
    assert set(pending.missing_fields) == {"activity_preferences", "text_preferences"}
    blocked = say(service, regenerate, pending.state)
    assert blocked.state.unresolved_fields == pending.state.unresolved_fields
    assert blocked.state.preferences == pending.state.preferences
    assert blocked.planning_result is None and not blocked.reused_result and planner.generate.call_count == 2
    clarified = say(service, confirm, blocked.state)
    assert not clarified.missing_fields and clarified.reused_result
    final = say(service, regenerate, clarified.state)
    assert planner.generate.call_count == 3 and not final.reused_result
    assert final.state.preferences.text_preferences == FOOD


@pytest.mark.parametrize("intent", ["update_preferences", "modify_preferences", "generate_itinerary", "regenerate_itinerary"])
def test_echoing_valid_old_values_does_not_resolve_ambiguity(intent):
    service, _, planner = conversation(
        extraction(**(COMPLETE | {"text_preferences": QUIET})),
        extraction(ambiguous=["text_preferences"]),
        extraction(intent, text_preferences=QUIET),
    )
    first = say(service)
    pending = say(service, "Non so quali interessi conservare", first.state)
    response = say(service, "Genera nuovamente gli itinerari.", pending.state)
    assert response.missing_fields == ["text_preferences"]
    assert response.state.preferences.text_preferences == QUIET
    assert response.planning_result is None and planner.generate.call_count == 1


@pytest.mark.parametrize("values,quote", [(QUIET, "posti tranquilli"), (FOOD, "gastronomia")])
def test_quote_from_context_or_invented_quote_cannot_resolve_ambiguity(values, quote):
    service, _, planner = conversation(extraction(**(COMPLETE | {"text_preferences": QUIET})),
                                       extraction(ambiguous=["text_preferences"]),
                                       extraction(text_preferences=values, clarifications=[{
                                           "field": "text_preferences", "quote": quote}]))
    first = say(service)
    pending = say(service, "Non so quali preferenze tenere", first.state)
    response = say(service, "Procedi per favore", pending.state)
    assert response.state.preferences.text_preferences == QUIET
    assert response.missing_fields == ["text_preferences"] and planner.generate.call_count == 1


def test_changed_value_without_actual_clarification_does_not_unlock_planning():
    service, _, planner = conversation(extraction(**COMPLETE), extraction(ambiguous=["travelers"]),
                                       extraction(travelers=99))
    first = say(service)
    pending = say(service, "Siamo due o quattro, non so", first.state)
    response = say(service, "Vai avanti", pending.state)
    assert response.state.preferences.travelers == 2 and response.missing_fields == ["travelers"]
    assert response.planning_result is None and planner.generate.call_count == 1


def test_pure_regeneration_ignores_all_unsolicited_provider_updates_but_refreshes_search():
    service, _, planner = conversation(extraction(**COMPLETE),
        extraction("regenerate_itinerary", travelers=99, budget_amount="1", activity_preferences=["sport"],
                   text_preferences=["inventato"], clear=["country"]))
    first = say(service)
    response = say(service, "Genera nuovamente gli itinerari.", first.state)
    assert response.state.preferences == first.state.preferences
    assert not response.reused_result and planner.generate.call_count == 2
    assert planner.generate.call_args.args[0].travelers == 2


def test_force_regeneration_can_accompany_a_real_clarification_with_unchanged_values():
    confirmation = "Confermo i posti tranquilli e voglio una nuova ricerca."
    service, _, planner = conversation(extraction(**(COMPLETE | {"text_preferences": QUIET})),
        extraction(ambiguous=["text_preferences"]), extraction(
            "modify_preferences", text_preferences=QUIET, force_regeneration=True,
            clarifications=[{"field": "text_preferences", "quote": confirmation}]))
    first = say(service)
    pending = say(service, "Non so piu cosa preferisco", first.state)
    response = say(service, confirmation, pending.state)
    assert not response.missing_fields and not response.reused_result and planner.generate.call_count == 2


@pytest.mark.parametrize("operation,categories,texts,expected_categories,expected_texts,calls", [
    ("replace", ["food"], FOOD, ["food"], FOOD, 2),
    ("add", ["culture"], ["visitare musei"], ["sport", "relax", "culture"], ["attivita sportive", "posti tranquilli", "visitare musei"], 2),
    ("remove", ["sport"], ["attivita sportive"], ["relax"], ["posti tranquilli"], 2),
    ("clear", [], [], [], [], 2),
    ("keep", [], [], ["sport", "relax"], ["attivita sportive", "posti tranquilli"], 1),
])
def test_explicit_operations_update_categories_and_text_consistently_without_changing_trip(
    operation, categories, texts, expected_categories, expected_texts, calls,
):
    service, _, planner = conversation(extraction(**(COMPLETE | {
        "activity_preferences": ["sport", "relax"], "text_preferences": ["attivita sportive", "posti tranquilli"]})),
        extraction("modify_preferences", activity_change=change(operation, categories), text_change=change(operation, texts)))
    first = say(service)
    response = say(service, state=first.state)
    prefs = response.state.preferences
    assert prefs.activity_preferences == expected_categories and prefs.text_preferences == expected_texts
    assert prefs.model_dump(exclude={"activity_preferences", "text_preferences"}) == first.state.preferences.model_dump(
        exclude={"activity_preferences", "text_preferences"})
    assert response.state.activity_preferences_known and not response.missing_fields
    assert planner.generate.call_count == calls


def test_explicit_no_preferences_resolves_uncertainty_only_with_real_confirmation():
    quote = "Non ho preferenze particolari."
    service, _, planner = conversation(extraction(**(COMPLETE | {"activity_preferences": None})),
        extraction(ambiguous=["activity_preferences"]),
        extraction(activity_change=change("clear"), text_change=change("clear"),
                   clarifications=[{"field": "activity_preferences", "quote": quote}]))
    first = say(service)
    pending = say(service, "Non so se cultura o sport", first.state)
    response = say(service, quote, pending.state)
    assert not response.missing_fields and response.state.activity_preferences_known
    assert response.state.preferences.activity_preferences == [] and response.state.preferences.text_preferences == []
    planner.generate.assert_called_once()


def test_clarification_quote_without_a_value_or_operation_does_not_clear_pending_field():
    quote = "Confermo le preferenze precedenti."
    service, _, planner = conversation(extraction(**COMPLETE), extraction(ambiguous=["travelers"]),
                                       extraction(clarifications=[{"field": "travelers", "quote": quote}]))
    first = say(service)
    pending = say(service, "Due o quattro?", first.state)
    response = say(service, quote, pending.state)
    assert response.missing_fields == ["travelers"] and response.planning_result is None
    assert planner.generate.call_count == 1


@pytest.mark.parametrize("operation,values", [("keep", ["food"]), ("clear", ["food"]), ("add", []), ("remove", [])])
def test_operation_contract_rejects_contradictory_payloads(operation, values):
    with pytest.raises(ValidationError):
        ListPreferenceChange(operation=operation, values=values)


def test_legacy_clear_and_replace_payload_is_not_an_allowed_extraction_contract():
    raw = extraction().model_dump()
    raw["clear_fields"] = ["text_preferences"]
    raw["values"]["text_preferences"] = FOOD
    with pytest.raises(ValidationError):
        PreferenceExtraction.model_validate(raw)
