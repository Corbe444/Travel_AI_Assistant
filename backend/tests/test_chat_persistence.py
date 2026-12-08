"""Serialization, public boundaries and failure atomicity without database I/O."""

from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from unittest.mock import Mock

import pytest
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.repositories.conversation_repository import ConversationSnapshot
from app.schemas.chat import ChatMessage, deserialize_state, serialize_state
from app.schemas.conversation import ConversationState, PartialPreferences
from app.services.conversation_persistence_service import ConversationFailure, ConversationPersistenceService
from test_conversation_service import COMPLETE, conversation, extraction
from test_itinerary_planner import plan


def snapshot(state=None):
    now = datetime.now(timezone.utc)
    return ConversationSnapshot(1, serialize_state(state or ConversationState()), "collecting_requirements", now, now)


def persistence(*steps, result=None):
    engine, provider, planner = conversation(*steps, result=result)
    session = Mock()
    closed = []
    @contextmanager
    def factory():
        # Loading/auth must finish before an engine is constructed or invoked.
        session.rollback.assert_called_once()
        try:
            yield engine
        finally:
            closed.append(True)
    service = ConversationPersistenceService(session, factory)
    service.messages = Mock()
    service.messages.recent.return_value = []
    service.messages.append_turn.return_value = []
    service.itineraries = Mock()
    service.itineraries.synchronize.return_value = []
    service.repository = Mock()
    original = snapshot()
    service.repository.get_owned.return_value = original
    service.repository.replace_if_version.side_effect = lambda uid, old, payload, phase: replace(
        old, preferences=payload, state=phase, updated_at=old.updated_at + timedelta(microseconds=1))
    return service, session, provider, planner, closed


def test_jsonb_round_trip_preserves_decimals_dates_semantic_context_and_cache():
    engine, _, _ = conversation(extraction(**(COMPLETE | {"text_preferences": ["giardini", "cucina locale"]})), result=plan())
    response = engine.respond("Tutti i requisiti")
    state = response.state.model_copy(update={"unresolved_fields": ["text_preferences"], "previous_question": "Quali interessi?"})
    encoded = serialize_state(state)
    assert set(encoded) == {"schema_version", "conversation_state", "itinerary_ids", "pending_booking", "booking_receipt"}
    restored = deserialize_state(json.loads(json.dumps(encoded)))
    assert restored == state and restored.preferences.budget_amount == Decimal("1000.00")
    assert isinstance(restored.last_result.itineraries[0].costs.total, Decimal)
    assert restored.last_result.itineraries[0].days[0].activity.start_at.utcoffset() is not None
    assert restored.unresolved_fields == ["text_preferences"] and restored.previous_question == "Quali interessi?"
    assert restored.preferences.text_preferences == ["giardini", "cucina locale"]
    encoded["conversation_state"]["preferences"]["text_preferences"].append("altro")
    assert state.preferences.text_preferences == ["giardini", "cucina locale"]


@pytest.mark.parametrize("payload", [{"schema_version": 99, "conversation_state": {}},
    {"schema_version": 1, "conversation_state": {"unexpected": "PRIVATE"}}, {"garbage": True}])
def test_unknown_or_corrupt_envelope_is_not_silently_reset(payload):
    with pytest.raises(ValidationError):
        deserialize_state(payload)
    assert deserialize_state({}) == ConversationState()


@pytest.mark.parametrize("message", ["", " \n\t ", "x" * 8001, 42])
def test_invalid_message_rejected_before_provider_or_persistence(message):
    service, _, provider, planner, _ = persistence()
    with pytest.raises(ValidationError):
        service.message(7, 1, message)
    service.repository.get_owned.assert_not_called()
    assert not provider.calls
    planner.generate.assert_not_called()


def test_exact_message_limit_is_accepted():
    assert len(ChatMessage(message="x" * 8000).message) == 8000


def test_success_closes_processing_resources_and_atomically_replaces_the_whole_jsonb():
    service, session, _, _, closed = persistence(extraction(country="ES", text_preferences=["posti tranquilli"]))
    result = service.message(7, 1, "Spagna, posti tranquilli")
    assert result.status == 200 and result.response.preferences.country == "ES"
    args = service.repository.replace_if_version.call_args.args
    assert args[0] == 7 and args[3] == "collecting_requirements"
    assert args[2] is not args[1].preferences and deserialize_state(args[2]).preferences.text_preferences == ["posti tranquilli"]
    assert closed == [True] and result.response.updated_at > args[1].updated_at
    session.commit.assert_called_once()
    assert "last_result" not in result.response.model_dump()


def test_owned_history_is_detached_before_engine_and_only_public_text_is_forwarded():
    from app.schemas.conversation import RecentMessage

    service, session, provider, _, _ = persistence(extraction(travelers=2))
    history = [RecentMessage(role="user", content="Da Malpensa"), RecentMessage(role="assistant", content="In quanti?")]
    service.messages.recent.return_value = history
    result = service.message(7, 1, "Siamo in coppia")
    assert result.status == 200 and result.response.preferences.travelers == 2
    service.messages.recent.assert_called_once_with(1)
    assert provider.calls[0][1].recent_messages == history
    session.commit.assert_called_once()


def test_version_conflict_rolls_back_without_retrying_provider():
    service, session, provider, _, closed = persistence(extraction(country="ES"))
    service.repository.replace_if_version.side_effect = None
    service.repository.replace_if_version.return_value = None
    with pytest.raises(ConversationFailure) as error:
        service.message(7, 1, "Spagna")
    assert error.value.status == 409 and error.value.code == "concurrent_update"
    assert len(provider.calls) == 1 and closed == [True]
    session.commit.assert_not_called()
    assert session.rollback.call_count == 2


@pytest.mark.parametrize("stage", ["update", "commit"])
def test_persistence_failure_never_commits_partial_state_or_returns_new_preferences(stage):
    service, session, _, _, closed = persistence(extraction(country="ES"))
    target = service.repository.replace_if_version if stage == "update" else session.commit
    target.side_effect = SQLAlchemyError("PRIVATE_DB_DETAIL")
    with pytest.raises(ConversationFailure) as error:
        service.message(7, 1, "Spagna")
    assert error.value.status == 503 and error.value.code == "persistence_error"
    assert "PRIVATE_DB_DETAIL" not in str(error.value) and closed == [True]
    assert session.rollback.call_count == 2


def test_not_owned_conversation_never_constructs_engine():
    service, session, provider, _, closed = persistence()
    service.repository.get_owned.return_value = None
    with pytest.raises(ConversationFailure) as error:
        service.message(99, 1, "Spagna")
    assert error.value.status == 404 and not provider.calls and not closed
    session.rollback.assert_called_once()


def test_planning_failure_preserves_acquired_requirements_without_stale_proposals():
    service, session, _, planner, _ = persistence(extraction(**COMPLETE))
    planner.generate.side_effect = RuntimeError("PRIVATE_PLANNER")
    outcome = service.message(7, 1, "Requisiti completi")
    saved = deserialize_state(service.repository.replace_if_version.call_args.args[2])
    assert outcome.status == 503 and outcome.response.error.code == "planning_error"
    assert outcome.response.state == "collecting_requirements" and outcome.response.planning_result is None
    assert saved.preferences.budget_amount == Decimal("1000") and saved.last_result is None
    assert "PRIVATE_PLANNER" not in outcome.response.model_dump_json()
    session.commit.assert_called_once()


def test_missing_requirements_hide_internally_cached_offers_and_reset_phase():
    engine, _, _ = conversation(extraction(**COMPLETE), result=plan())
    previous = engine.respond("Requisiti completi").state
    state = previous.model_copy(update={"unresolved_fields": ["text_preferences"]})
    service, _, _, _, _ = persistence()
    service.repository.get_owned.return_value = snapshot(state)
    detail = service.get(7, 1)
    assert detail.state == "collecting_requirements" and detail.planning_result is None
    assert detail.missing_fields == ["text_preferences"]
    assert "last_result" not in detail.model_dump_json() and "retrieved_activities" not in detail.model_dump_json()


def test_booking_states_cannot_be_advanced_through_chat():
    service, _, provider, _, _ = persistence()
    service.repository.get_owned.return_value = replace(snapshot(), state="booked")
    with pytest.raises(ConversationFailure) as error:
        service.message(7, 1, "Prenota")
    assert error.value.status == 409 and not provider.calls
