"""Coordinate detached conversation processing with short owned transactions."""

from dataclasses import dataclass

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.repositories.conversation_repository import ConversationRepository
from app.schemas.chat import (
    ChatError, ChatMessage, ChatResponse, ConversationDetail, ConversationPage,
    ConversationSummary, PublicPlanningResult, deserialize_document, serialize_state, without_cached_proposals,
)
from app.schemas.conversation import ConversationResponse, ConversationState
from app.services.conversation_service import ERROR_MESSAGES
from app.services.preference_service import PreferenceService
from app.services.itinerary_persistence_service import ItineraryCacheConflict, ItineraryPersistenceService


class ConversationFailure(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message
        super().__init__(code)


def unavailable():
    return ConversationFailure(503, "persistence_error", "Conversazione temporaneamente non disponibile.")


@dataclass(frozen=True)
class MessageOutcome:
    response: ChatResponse
    status: int


class ConversationPersistenceService:
    def __init__(self, session, engine_factory):
        self.session = session
        self.repository = ConversationRepository(session)
        self.engine_factory = engine_factory
        self.preferences = PreferenceService()
        self.itineraries = ItineraryPersistenceService(session)

    def _context(self, snapshot, state, identifiers=()):
        travel, missing = self.preferences.to_travel_preferences(state)
        compatible = (not missing and state.last_result is not None
            and travel == state.last_planned_preferences
            and sorted(set(state.preferences.text_preferences)) == state.last_text_preferences)
        result = state.last_result if compatible else None
        linked = (self.itineraries.linked(self.user_id, snapshot.id, result.itineraries, identifiers)
                  if result is not None and result.itineraries else [])
        public = (PublicPlanningResult(itineraries=linked, issues=result.issues)
                  if result is not None and linked is not None else None)
        return ConversationDetail(id=snapshot.id,
            state="itinerary_proposed" if public is not None and public.itineraries else "collecting_requirements",
            created_at=snapshot.created_at, updated_at=snapshot.updated_at,
            preferences=state.preferences, activity_preferences_known=state.activity_preferences_known,
            year_inferred=state.year_inferred, missing_fields=missing,
            unresolved_fields=state.unresolved_fields, previous_question=state.previous_question,
            planning_result=public, requires_regeneration=not missing and (result is None or linked is None))

    def _decode(self, snapshot):
        try:
            return deserialize_document(snapshot.preferences)
        except (ValidationError, TypeError, ValueError):
            raise ConversationFailure(503, "invalid_state", "Impossibile riprendere la conversazione.") from None

    def create(self, user_id):
        self.user_id = user_id
        try:
            state = ConversationState()
            snapshot = self.repository.create(user_id, serialize_state(state))
            detail = self._context(snapshot, state)
            self.session.commit()
            return detail
        except SQLAlchemyError:
            self.session.rollback()
            raise unavailable() from None

    def list(self, user_id, limit=20, offset=0):
        self.user_id = user_id
        try:
            rows, total = self.repository.list_owned(user_id, limit, offset)
            items = []
            for row in rows:
                document = self._decode(row)
                items.append(ConversationSummary(**self._context(row, document.conversation_state,
                    document.itinerary_ids).model_dump()))
            return ConversationPage(items=items, total=total, limit=limit, offset=offset)
        except SQLAlchemyError:
            raise unavailable() from None
        finally:
            self.session.rollback()

    def _load(self, user_id, conversation_id):
        self.user_id = user_id
        try:
            snapshot = self.repository.get_owned(user_id, conversation_id)
            if snapshot is None:
                raise ConversationFailure(404, "not_found", "Conversazione non trovata.")
            document = self._decode(snapshot)
            state, identifiers = document.conversation_state, document.itinerary_ids
            if state.last_result is not None and state.last_result.itineraries:
                if self.itineraries.linked(user_id, conversation_id, state.last_result.itineraries, identifiers) is None:
                    state, identifiers = without_cached_proposals(state), []
            return snapshot, state, identifiers
        except SQLAlchemyError:
            raise unavailable() from None
        finally:
            # Also ends the get_current_user lookup transaction. Callers must
            # capture user.id before this rollback expires ORM auth instances.
            self.session.rollback()

    def get(self, user_id, conversation_id):
        snapshot, state, identifiers = self._load(user_id, conversation_id)
        try:
            return self._context(snapshot, state, identifiers)
        finally:
            self.session.rollback()

    def message(self, user_id, conversation_id, message):
        request = ChatMessage(message=message)
        snapshot, state, identifiers = self._load(user_id, conversation_id)
        if snapshot.state in {"booking_in_progress", "booked"}:
            raise ConversationFailure(409, "unsupported_state", "Operazione non disponibile per questa conversazione.")
        try:
            # No persistence/auth transaction is open here; the factory owns
            # provider lifetime and the planner owns separate short sessions.
            with self.engine_factory() as engine:
                raw = engine.respond(request.message, state)
            response = ConversationResponse.model_validate_json(raw.model_dump_json())
        except Exception:
            raise ConversationFailure(503, "provider_error", "Servizio conversazionale non disponibile.") from None
        new_state = response.state
        try:
            saved = self.repository.replace_if_version(user_id, snapshot, serialize_state(new_state), "collecting_requirements")
            if saved is None:
                raise ConversationFailure(409, "concurrent_update",
                    "Conversazione modificata da un'altra richiesta. Ricaricala prima di riprovare.")
            travel, missing = self.preferences.to_travel_preferences(new_state)
            identifiers = self.itineraries.synchronize(user_id, conversation_id, new_state, identifiers, response,
                travel if not missing else None)
            if missing:
                new_state = without_cached_proposals(new_state)
            context = self._context(saved, new_state, identifiers)
            self.repository.complete_claimed(user_id, saved, serialize_state(new_state, identifiers), context.state)
            self.session.commit()
        except ItineraryCacheConflict:
            self.session.rollback()
            raise ConversationFailure(409, "concurrent_update", "Proposte modificate. Ricaricare la conversazione.") from None
        except ConversationFailure:
            self.session.rollback()
            raise
        except Exception:
            self.session.rollback()
            raise unavailable() from None
        error = None
        status = 200
        if response.error is not None:
            text = ERROR_MESSAGES.get(response.error, "Impossibile generare le proposte. Riprova piu tardi.")
            error = ChatError(code=response.error, message=text)
            status = {"timeout": 504, "invalid_response": 502, "invalid_message": 422}.get(response.error, 503)
        # A current-turn error/question/information response never masquerades
        # as a successful generation by returning the internally retained cache.
        visible_result = context.planning_result if response.planning_result is not None else None
        return MessageOutcome(ChatResponse(**(context.model_dump() | {"planning_result": visible_result}),
            message=error.message if error else response.message, questions=response.questions,
            reused_result=response.reused_result if visible_result is not None else False,
            presentation_fallback=response.presentation_fallback, error=error), status)
