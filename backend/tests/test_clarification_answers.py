"""Current answers must resolve pending fields without relying on LLM quote metadata."""

from decimal import Decimal

import pytest
import httpx

from app.schemas.chat import deserialize_state, serialize_state
from app.schemas.conversation import ConversationState, PartialPreferences, RecentMessage
from app.services.preference_service import FIELD_QUESTIONS
from test_conversation_service import COMPLETE, conversation, extraction
from test_groq_provider import envelope, provider
from test_conversation_naturalness import AIRPORTS


def pending(field="duration_days"):
    values = COMPLETE | {field: [] if field.endswith("preferences") else None}
    return ConversationState(preferences=PartialPreferences(**values), activity_preferences_known=True,
        unresolved_fields=[field], previous_question=FIELD_QUESTIONS[field])


def test_reported_duration_loop_with_valid_structured_values_but_missing_clarification_quotes():
    first_message = "3 giorni voglio stare via 1000 a testa di budget, vorrei che sia una vacanza rilassante"
    first_raw = extraction(duration_days=3, budget_amount="1000", budget_unit="per_person",
                           activity_preferences=["relax"])
    second_raw = extraction(duration_days=3)
    engine, extractor, _ = conversation(first_raw, second_raw)
    first = engine.respond(first_message, pending())
    second = engine.respond("3 giorni", first.state, recent_messages=[
        RecentMessage(role="user", content=first_message),
        RecentMessage(role="assistant", content=first.message),
    ])
    # These are schema-valid structured outputs: only optional semantic evidence
    # is missing, not the requested duration or conversational history.
    assert first_raw.values.duration_days == second_raw.values.duration_days == 3
    assert first_raw.clarifications == second_raw.clarifications == []
    assert extractor.calls[1][1].recent_messages[0].content == first_message
    assert second.state.preferences.duration_days == 3
    assert "duration_days" not in second.state.unresolved_fields
    assert "duration_days" not in second.missing_fields
    assert first.state.preferences.duration_days == 3


def test_real_sdk_structured_response_without_quotes_does_not_drop_a_direct_answer():
    # Exercise strict Groq JSON validation using HTTP transport, without network.
    raw = extraction(duration_days=3)
    with provider(lambda request: httpx.Response(200, json=envelope(raw.model_dump_json()))) as groq:
        engine, _, _ = conversation()
        engine.provider = groq
        result = engine.respond("3 giorni", pending())
    assert result.error is None
    assert result.state.preferences.duration_days == 3
    assert not result.state.unresolved_fields


@pytest.mark.parametrize("answer,expected", [
    ("3", 3), ("3 giorni", 3), ("tre giorni", 3), ("una settimana", 7),
    ("3 notti", 4), ("due notti", 3), ("una notte", 2), ("due settimane", 14),
    ("stavo pensando a 3 giorni", 3), ("Vorrei stare via tre giorni", 3),
])
@pytest.mark.parametrize("llm_value", [None, 3])
def test_short_and_colloquial_duration_answers_do_not_require_provider_quote_metadata(answer, expected, llm_value):
    engine, _, planner = conversation(extraction(duration_days=llm_value))
    result = engine.respond(answer, pending())
    assert result.error is None and result.state.preferences.duration_days == expected
    assert not result.state.unresolved_fields and "duration_days" not in result.missing_fields
    assert planner.generate.call_args.args[0].duration_days == expected


@pytest.mark.parametrize("field,answer,expected", [
    ("travelers", "3", 3), ("travelers", "tre", 3), ("travelers", "siamo in tre", 3),
    ("travelers", "in tre", 3), ("travelers", "due persone", 2), ("travelers", "da solo", 1),
    ("month", "marzo", 3), ("month", "3", 3), ("year", "2027", 2027),
    ("budget_amount", "1000", Decimal("1000")),
    ("budget_amount", "1000,50 euro", Decimal("1000.50")),
    ("budget_unit", "a testa", "per_person"), ("budget_unit", "complessivo", "total"),
    ("country", "Spagna", "ES"), ("country", "FR", "FR"),
    ("departure_airport", "Malpensa", "MXP"), ("departure_airport", "FCO", "FCO"),
    ("activity_preferences", "cucina", ["food"]),
    ("activity_preferences", "relax", ["relax"]),
])
def test_direct_answers_for_other_fields_can_recover_omitted_values_and_quotes(field, answer, expected):
    engine, _, _ = conversation(extraction())
    engine.airports = AIRPORTS
    result = engine.respond(answer, pending(field))
    assert getattr(result.state.preferences, field) == expected
    assert field not in result.state.unresolved_fields and field not in result.missing_fields


def test_current_literal_qualitative_preferences_are_evidence_without_quote_metadata():
    engine, _, _ = conversation(extraction(text_preferences=["posti tranquilli"]))
    result = engine.respond("posti tranquilli", pending("text_preferences"))
    assert result.state.preferences.text_preferences == ["posti tranquilli"]
    assert "text_preferences" not in result.state.unresolved_fields


def test_explicit_no_preferences_is_a_real_answer_even_without_list_operations_from_the_model():
    engine, _, _ = conversation(extraction())
    result = engine.respond("Non ho preferenze particolari", pending("activity_preferences"))
    assert result.state.activity_preferences_known and result.state.preferences.activity_preferences == []
    assert not result.state.unresolved_fields


@pytest.mark.parametrize("answer", [
    "1 giorno", "0 giorni", "15 giorni", "14 notti", "-3 giorni", "3.5 giorni", "3,5 giorni",
    "forse 3 giorni", "3 o 4 giorni", "tra tre e quattro giorni", "non 3 giorni",
    '"3 giorni"', '“3 giorni”', "Prima avevo detto 3 giorni", "partiamo tra due settimane",
    "procedi", "genera nuovamente", "confermo", "il numero di prima",
])
def test_invalid_ambiguous_negated_quoted_and_control_answers_do_not_clear_pending_duration(answer):
    engine, _, planner = conversation(extraction())
    result = engine.respond(answer, pending())
    assert result.state.preferences.duration_days is None
    assert result.state.unresolved_fields == ["duration_days"]
    planner.generate.assert_not_called()


@pytest.mark.parametrize("field,answer", [("travelers", "0"), ("travelers", "-3"),
    ("travelers", "siamo 3.5"), ("month", "13"), ("year", "10000"),
    ("budget_amount", "-100 euro"), ("budget_amount", "1000,001 euro"),
    ("budget_amount", "10000000000 euro"), ("budget_amount", "NaN"),
    ("budget_amount", "1000 USD (1000 euro)")])
def test_recovered_answers_still_obey_existing_field_validation(field, answer):
    engine, _, planner = conversation(extraction())
    result = engine.respond(answer, pending(field))
    assert getattr(result.state.preferences, field) is None
    assert field in result.state.unresolved_fields
    planner.generate.assert_not_called()


def test_bare_number_with_multiple_numeric_questions_does_not_follow_the_models_arbitrary_choice():
    state = pending().model_copy(update={
        "preferences": pending().preferences.model_copy(update={"travelers": None}),
        "unresolved_fields": ["duration_days", "travelers"], "asked_fields": ["duration_days", "travelers"],
    })
    engine, _, planner = conversation(extraction(duration_days=3, clarifications=[{"field": "duration_days", "quote": "3"}]))
    result = engine.respond("3", state)
    assert result.state.preferences.duration_days is None and result.state.preferences.travelers is None
    assert set(result.state.unresolved_fields) == {"duration_days", "travelers"}
    planner.generate.assert_not_called()


def test_history_is_not_evidence_but_a_new_literal_answer_survives_jsonb_restart():
    engine, provider, _ = conversation(extraction(duration_days=3), extraction(duration_days=3))
    history = [RecentMessage(role="user", content="3 giorni")]
    first = engine.respond("Procedi", pending(), recent_messages=history)
    assert first.state.preferences.duration_days is None and first.state.unresolved_fields == ["duration_days"]
    restored = deserialize_state(serialize_state(first.state))
    assert restored.asked_fields == ["duration_days"]
    second = engine.respond("3", restored, recent_messages=history)
    assert second.state.preferences.duration_days == 3 and not second.state.unresolved_fields
    assert provider.calls[1][1].asked_fields == ["duration_days"]


def test_literal_duration_can_correct_a_spurious_model_ambiguity_without_weakening_clear_conflicts():
    engine, _, _ = conversation(extraction(duration_days=3, ambiguous=["duration_days"]))
    assert engine.respond("3 giorni", pending()).state.preferences.duration_days == 3
    engine, _, planner = conversation(extraction(duration_days=3, clear=["duration_days"]))
    result = engine.respond("3 giorni", pending())
    assert result.state.preferences.duration_days is None and result.state.unresolved_fields == ["duration_days"]
    planner.generate.assert_not_called()


def test_total_of_travelers_does_not_confirm_the_budget_unit_even_if_both_were_asked():
    state = pending("travelers").model_copy(update={
        "preferences": pending("travelers").preferences.model_copy(update={"budget_unit": None}),
        "unresolved_fields": ["travelers", "budget_unit"], "asked_fields": ["travelers", "budget_unit"],
    })
    engine, _, planner = conversation(extraction())
    result = engine.respond("3 in totale", state)
    assert result.state.preferences.travelers == 3 and result.state.preferences.budget_unit is None
    assert result.state.unresolved_fields == ["budget_unit"]
    planner.generate.assert_not_called()


def test_money_precision_is_validated_before_the_recovered_amount_is_formatted():
    engine, _, _ = conversation(extraction())
    result = engine.respond("500 euro", pending("budget_amount"))
    assert str(result.state.preferences.budget_amount) == "500.00"
