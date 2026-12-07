"""Deterministic budget inference and provenance across conversational turns."""

import json
from decimal import Decimal

import pytest

from app.schemas.chat import deserialize_state, serialize_state
from app.schemas.conversation import ConversationState, PartialPreferences
from app.services.preference_service import _mentions_total_budget
from test_conversation_service import COMPLETE, conversation, extraction, say

SINGLE = COMPLETE | {"travelers": 1, "budget_unit": None}

TOTAL_BUDGET_CASES = [
    ("1000 euro in tutto", True),
    ("1000 euro per tutto il viaggio", True),
    ("In tutto 1000 euro per due persone", True),
    ("Siamo due e il budget complessivo e 1000 euro", True),
    ("Complessivamente 1000 euro per due persone", True),
    ("1000 complessivi per due persone", True),
    ("1000 per tutti", True),
    ("Intendevo totale", True),
    ("Non per persona ma 1000 euro in tutto", True),
    ("1000 euro in totale, non per persona", True),
    ("Non siamo due; il budget totale e 1000 euro", True),
    ("Non siamo due e il budget totale e 1000 euro", True),
    ("1000,50 euro in tutto", True),
    ("Budget 1000 euro e in totale siamo due", False),
    ("Budget 1000 euro e siamo due in totale", False),
    ("Siamo in totale due con un budget di 1000 euro", False),
    ("Siamo complessivamente due e il budget e 1000 euro", False),
    ("Budget 1000 euro e complessivamente siamo due", False),
    ("Budget 1000 euro e siamo due complessivamente", False),
    ("Budget 1000 euro e complessivamente saremo due", False),
    ("Budget 1000 euro e viaggeremo in totale in due", False),
    ("Complessivamente due persone con budget 1000 euro", False),
    ("1000 euro e viaggiamo in tutto in due", False),
    ("Budget 1000 euro e il viaggio dura in totale cinque giorni", False),
    ("Il budget non e complessivo", False),
    ("Non intendo un budget complessivo di 1000 euro", False),
    ("1000 euro non in totale ma per persona", False),
    ("Non sono 1000 euro in tutto", False),
    ("Non sono 1000.50 euro in totale", False),
    ("Non sono 1000,50 euro in totale", False),
    ("1000 euro non per tutto il viaggio", False),
    ("Non intendevo complessivamente, ma per persona", False),
    ("1000 euro per persona", False),
]


@pytest.mark.parametrize("message,expected", TOTAL_BUDGET_CASES)
def test_total_budget_expression_requires_affirmative_budget_context(message, expected):
    assert _mentions_total_budget(message) is expected


@pytest.mark.parametrize("message,explicit", TOTAL_BUDGET_CASES)
def test_budget_expression_controls_provenance_despite_provider_echo(message, explicit):
    service, _, planner = conversation(extraction(**SINGLE),
                                       extraction(travelers=2, budget_unit="total"))
    initial = say(service)
    response = say(service, message, initial.state)
    assert not response.state.budget_unit_inferred
    if explicit:
        assert response.state.preferences.budget_unit == "total"
        assert not response.missing_fields
        assert planner.generate.call_count == 2
    else:
        assert response.state.preferences.budget_unit is None
        assert response.missing_fields == ["budget_unit"]
        assert response.planning_result is None
        assert planner.generate.call_count == 1


@pytest.mark.parametrize("ambiguous", [[], ["budget_unit"]])
def test_single_traveler_amount_without_unit_generates_without_clarification(ambiguous):
    service, _, planner = conversation(extraction(**SINGLE, ambiguous=ambiguous))
    response = say(service, "Viaggio da solo, budget 1000 euro")
    assert response.state.preferences.budget_unit == "total"
    assert response.state.budget_unit_inferred
    assert not response.questions and not response.missing_fields
    assert not response.state.unresolved_fields
    assert response.planning_result is not None
    assert planner.generate.call_args.args[0].total_budget == Decimal("1000.00")


@pytest.mark.parametrize("first,second", [
    ({"travelers": None}, {"travelers": 1}),
    ({"budget_amount": None}, {"budget_amount": "1000.00"}),
])
def test_single_traveler_and_amount_can_arrive_in_separate_turns(first, second):
    service, _, planner = conversation(extraction(**(SINGLE | first)), extraction(**second))
    initial = say(service)
    assert not initial.state.budget_unit_inferred
    planner.generate.assert_not_called()
    response = say(service, state=initial.state)
    assert response.state.budget_unit_inferred and not response.missing_fields
    planner.generate.assert_called_once()


@pytest.mark.parametrize("unit,expected", [("total", "1000"), ("per_person", "2000")])
def test_explicit_single_traveler_unit_survives_later_traveler_change(unit, expected):
    service, _, planner = conversation(extraction(**(SINGLE | {"budget_unit": unit})),
                                       extraction(travelers=2))
    initial = say(service, "1000 euro complessivi" if unit == "total" else "1000 euro per persona")
    assert initial.state.preferences.budget_unit == unit
    assert not initial.state.budget_unit_inferred
    response = say(service, "Ora siamo due", initial.state)
    assert not response.missing_fields and response.state.preferences.budget_unit == unit
    assert planner.generate.call_args.args[0].total_budget == Decimal(expected)
    assert planner.generate.call_count == 2


@pytest.mark.parametrize("echo", [None, "total"])
@pytest.mark.parametrize("message", ["Ora siamo due", "In totale siamo due persone",
                                     "Siamo due in totale, budget 1000 euro",
                                     "Budget 1000 euro, in totale siamo due"])
def test_inferred_unit_is_not_promoted_by_echo_on_traveler_change(echo, message):
    service, provider, planner = conversation(extraction(**SINGLE),
                                             extraction(travelers=2, budget_unit=echo))
    initial = say(service)
    # Exercise the actual persisted envelope, including its JSON-compatible form.
    restored = deserialize_state(json.loads(json.dumps(serialize_state(initial.state))))
    assert restored.budget_unit_inferred
    response = say(service, message, restored)
    assert response.state.preferences.budget_unit is None
    assert not response.state.budget_unit_inferred
    assert response.missing_fields == ["budget_unit"]
    assert response.planning_result is None and not response.reused_result
    assert response.state.preferences.budget_amount == Decimal("1000.00")
    assert provider.calls[1][1].preferences.budget_unit is None
    assert initial.state.preferences.budget_unit == "total"
    assert planner.generate.call_count == 1


def test_echo_on_unrelated_turn_does_not_make_inferred_unit_explicit():
    service, _, planner = conversation(extraction(**SINGLE),
        extraction(duration_days=5, budget_unit="total"), extraction(travelers=3))
    initial = say(service)
    changed = say(service, "Preferisco cinque giorni", initial.state)
    assert changed.state.budget_unit_inferred
    response = say(service, "Siamo tre", changed.state)
    assert response.missing_fields == ["budget_unit"]
    assert response.planning_result is None and planner.generate.call_count == 2


@pytest.mark.parametrize("unit,message", [
    ("total", "Il budget e complessivo"),
    ("total", "1000 euro complessivi"),
    ("total", "1000 complessivi per due persone"),
    ("total", "1000 per tutti"),
    ("total", "Intendevo totale"),
    ("total", "Siamo due, il budget resta totale"),
    ("per_person", "Il budget e per persona"),
])
@pytest.mark.parametrize("same_turn", [False, True])
def test_explicit_unit_replaces_assumption_before_or_during_traveler_change(unit, message, same_turn):
    steps = [extraction(**SINGLE), extraction(budget_unit=unit, **({"travelers": 2} if same_turn else {}))]
    if not same_turn:
        steps.append(extraction(travelers=2))
    service, _, planner = conversation(*steps)
    initial = say(service)
    response = say(service, message, initial.state)
    assert not response.state.budget_unit_inferred
    if not same_turn:
        response = say(service, "Ora siamo due", response.state)
    assert not response.missing_fields
    assert response.state.preferences.budget_unit == unit
    assert planner.generate.call_args.args[0].total_budget == (1000 if unit == "total" else 2000)


def test_provider_assumption_on_first_turn_is_not_an_explicit_unit():
    service, _, planner = conversation(extraction(**(SINGLE | {"budget_unit": "total"})),
                                       extraction(travelers=2))
    initial = say(service, "Viaggio da solo, budget 1000 euro")
    assert initial.state.budget_unit_inferred
    response = say(service, "Ora siamo due", initial.state)
    assert response.missing_fields == ["budget_unit"]
    assert planner.generate.call_count == 1


def test_total_duration_does_not_confirm_inferred_budget_unit():
    service, _, _ = conversation(extraction(**SINGLE),
        extraction(duration_days=5, budget_unit="total"), extraction(travelers=2))
    initial = say(service)
    changed = say(service, "Il viaggio dura in totale cinque giorni", initial.state)
    assert changed.state.budget_unit_inferred
    response = say(service, "Ora siamo due", changed.state)
    assert response.missing_fields == ["budget_unit"]


@pytest.mark.parametrize("change,missing", [
    (extraction(clear=["travelers"]), ["travelers", "budget_unit"]),
    (extraction(ambiguous=["travelers"]), ["travelers", "budget_unit"]),
    (extraction(travelers=0), ["travelers", "budget_unit"]),
    (extraction(clear=["budget_amount"]), ["budget_amount", "budget_unit"]),
    (extraction(budget_amount="1000.001"), ["budget_amount", "budget_unit"]),
])
def test_inference_requires_valid_known_travelers_and_amount(change, missing):
    service, _, planner = conversation(extraction(**SINGLE), change)
    initial = say(service)
    response = say(service, state=initial.state)
    assert response.state.preferences.budget_unit is None
    assert not response.state.budget_unit_inferred
    assert response.missing_fields == missing and response.planning_result is None
    assert planner.generate.call_count == 1


def test_ambiguous_multiple_traveler_budget_becomes_inferred_for_single_traveler():
    service, _, planner = conversation(
        extraction(**(COMPLETE | {"budget_unit": None}), ambiguous=["budget_unit"]),
        extraction(travelers=1), extraction(travelers=2),
        extraction(budget_unit="per_person"),
    )
    initial = say(service)
    assert initial.missing_fields == ["budget_unit"]
    planner.generate.assert_not_called()
    single = say(service, "Alla fine viaggio da solo", initial.state)
    assert single.state.budget_unit_inferred and not single.missing_fields
    multiple = say(service, "Si aggiunge un amico", single.state)
    assert multiple.missing_fields == ["budget_unit"]
    assert multiple.planning_result is None and planner.generate.call_count == 1
    explicit = say(service, "1000 euro per persona", multiple.state)
    assert not explicit.missing_fields and not explicit.state.budget_unit_inferred
    assert planner.generate.call_args.args[0].total_budget == 2000


@pytest.mark.parametrize("intent", ["generate_itinerary", "regenerate_itinerary"])
def test_generation_command_does_not_promote_inferred_unit(intent):
    service, _, planner = conversation(extraction(**SINGLE), extraction(intent, budget_unit="total"),
                                       extraction(travelers=2))
    initial = say(service)
    generated = say(service, "Genera nuovamente", initial.state)
    assert generated.state.budget_unit_inferred
    calls = planner.generate.call_count
    response = say(service, "Ora siamo due", generated.state)
    assert response.missing_fields == ["budget_unit"]
    assert planner.generate.call_count == calls


def test_existing_persisted_unit_without_provenance_remains_explicit():
    service, _, planner = conversation(extraction(**(SINGLE | {"budget_unit": "per_person"})),
                                       extraction(travelers=2))
    initial = say(service)
    payload = serialize_state(initial.state)
    del payload["conversation_state"]["budget_unit_inferred"]
    restored = deserialize_state(payload)
    assert not restored.budget_unit_inferred
    response = say(service, "Ora siamo due", restored)
    assert not response.missing_fields
    assert planner.generate.call_args.args[0].total_budget == 2000


@pytest.mark.parametrize("intent", ["generate_itinerary", "regenerate_itinerary"])
def test_generation_normalizes_old_single_traveler_state_without_accepting_patches(intent):
    # Conversations collected before this fix may still be waiting for a unit.
    saved = ConversationState(preferences=PartialPreferences(**SINGLE),
                              unresolved_fields=["budget_unit"])
    service, _, planner = conversation(extraction(intent, travelers=3, budget_unit="per_person"))
    response = say(service, "Genera gli itinerari", saved)
    assert response.state.preferences.travelers == 1
    assert response.state.preferences.budget_unit == "total"
    assert response.state.budget_unit_inferred and not response.missing_fields
    assert planner.generate.call_args.args[0].total_budget == 1000
    assert saved.preferences.budget_unit is None
