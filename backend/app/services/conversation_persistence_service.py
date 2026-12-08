"""Coordinate detached conversation processing with short owned transactions."""

from dataclasses import dataclass

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.repositories.conversation_repository import ConversationRepository
from app.repositories.message_repository import MessageRepository
from app.schemas.chat import (
    ChatError, ChatMessage, ChatResponse, ConversationDetail, ConversationPage,
    ConversationSummary, PublicPlanningResult, deserialize_document, serialize_state, without_cached_proposals,
)
from app.schemas.conversation import ConversationResponse, ConversationState
from app.services.conversation_service import ERROR_MESSAGES
from app.services.preference_service import PreferenceService
from app.services.itinerary_persistence_service import ItineraryCacheConflict, ItineraryPersistenceService
from app.schemas.booking import BookingProblem, ModificationPreview
from app.services.booking_modification_service import BookingModificationService, ModificationFailure, modification_intent
from app.services.booking_service import (BookingConflict, BookingService, exact_confirmation, explicit_rejection,
    make_pending, preview, resolve_selection, selection_message)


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
        self.messages = MessageRepository(session)
        self.engine_factory = engine_factory
        self.preferences = PreferenceService()
        self.itineraries = ItineraryPersistenceService(session)
        self.bookings = BookingService(session)

    def _context(self, snapshot, state, identifiers=(), *, pending=None, receipt=None, modification=None):
        travel, missing = self.preferences.to_travel_preferences(state)
        compatible = (not missing and state.last_result is not None
            and travel == state.last_planned_preferences
            and sorted(set(state.preferences.text_preferences)) == state.last_text_preferences)
        result = state.last_result if compatible else None
        linked = (self.itineraries.linked(self.user_id, snapshot.id, result.itineraries, identifiers)
                  if result is not None and result.itineraries else [])
        public = (PublicPlanningResult(itineraries=linked, issues=result.issues)
                  if result is not None and linked is not None else None)
        selected = (pending if pending is not None and public is not None
            and any(p.itinerary_id == pending.itinerary_id for p in public.itineraries)
            and pending.proposal == state.last_result.itineraries[identifiers.index(pending.itinerary_id)] else None)
        booking = self.bookings.get(self.user_id, receipt.booking_id) if receipt is not None else None
        if receipt is not None and (booking is None or booking.itinerary.itinerary_id != receipt.itinerary_id
                or booking.itinerary.conversation_id != snapshot.id):
            raise unavailable()
        phase = "itinerary_proposed" if public is not None and public.itineraries else "collecting_requirements"
        if selected is not None:
            phase = "booking_in_progress"
        if snapshot.state == "booked" and booking is not None:
            phase, public, selected = "booked", None, None
        change = None
        if modification is not None:
            if (booking is None or modification.booking_id != booking.booking_id
                    or modification.original_itinerary.itinerary_id != booking.itinerary.itinerary_id):
                raise unavailable()
            total = selected.proposal.costs.total if selected is not None else None
            change = ModificationPreview(modification_id=modification.modification_id, booking_id=booking.booking_id,
                original_itinerary=modification.original_itinerary, original_total=modification.original_itinerary.total_price,
                proposed_total=total, price_difference=total - modification.original_itinerary.total_price if total is not None else None)
        return ConversationDetail(id=snapshot.id,
            state=phase,
            created_at=snapshot.created_at, updated_at=snapshot.updated_at,
            preferences=state.preferences, activity_preferences_known=state.activity_preferences_known,
            year_inferred=state.year_inferred, missing_fields=missing,
            unresolved_fields=state.unresolved_fields, previous_question=state.previous_question,
            planning_result=public, requires_regeneration=phase != "booked" and not missing and (result is None or linked is None),
            pending_booking=preview(selected) if selected is not None else None, booking=booking, modification=change)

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
                    document.itinerary_ids, pending=document.pending_booking, receipt=document.booking_receipt,
                    modification=document.modification).model_dump()))
            return ConversationPage(items=items, total=total, limit=limit, offset=offset)
        except SQLAlchemyError:
            raise unavailable() from None
        finally:
            self.session.rollback()

    def _load(self, user_id, conversation_id, *, with_history=False):
        self.user_id = user_id
        try:
            snapshot = self.repository.get_owned(user_id, conversation_id)
            if snapshot is None:
                raise ConversationFailure(404, "not_found", "Conversazione non trovata.")
            document = self._decode(snapshot)
            self.recent_messages = self.messages.recent(conversation_id) if with_history else []
            self.document = document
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
            return self._context(snapshot, state, identifiers, pending=self.document.pending_booking,
                                 receipt=self.document.booking_receipt, modification=self.document.modification)
        finally:
            self.session.rollback()

    def history(self, user_id, conversation_id, limit=50, before_id=None):
        try:
            if self.repository.get_owned(user_id, conversation_id) is None:
                raise ConversationFailure(404, "not_found", "Conversazione non trovata.")
            page = self.messages.page(conversation_id, limit, before_id)
            if page is None:
                raise ConversationFailure(404, "not_found", "Messaggio non trovato.")
            return page
        except SQLAlchemyError:
            raise unavailable() from None
        finally:
            self.session.rollback()

    def modify_booking(self, user_id, booking_id, *, expected_itinerary_id=None, modification_id=None):
        self.user_id = user_id
        service = BookingModificationService(self.session)
        try:
            if modification_id is None:
                transition = service.begin(user_id, booking_id, expected_itinerary_id)
            else:
                transition = service.cancel(user_id, booking_id, modification_id)
            doc = transition.document
            context = self._context(transition.snapshot, doc.conversation_state, doc.itinerary_ids,
                pending=doc.pending_booking, receipt=doc.booking_receipt, modification=doc.modification)
            if service.changed:
                self.messages.append_turn(context.id,
                    "Modifica prenotazione" if modification_id is None else "Annulla modifica prenotazione",
                    "Modalita modifica attiva. La prenotazione originale resta valida fino alla conferma esplicita."
                    if modification_id is None else "Modifica annullata. Prenotazione originale e preferenze ripristinate.")
            self.session.commit()
            return context
        except ModificationFailure as error:
            self.session.rollback()
            raise ConversationFailure(error.status, error.code, error.message) from None
        except BookingConflict:
            self.session.rollback()
            raise ConversationFailure(409, "concurrent_update", "Stato modificato: ricarica la conversazione.") from None
        except Exception:
            self.session.rollback()
            raise unavailable() from None

    def message(self, user_id, conversation_id, message):
        request = ChatMessage(message=message)
        snapshot, state, identifiers = self._load(user_id, conversation_id, with_history=True)
        document = self.document
        if snapshot.state == "booked" and document.modification is None:
            if document.booking_receipt is None:
                raise ConversationFailure(409, "unsupported_state", "Operazione non disponibile per questa conversazione.")
            return self._booked_outcome(snapshot, document, request.message)
        if document.pending_booking is not None and exact_confirmation(request.message,
                document.pending_booking.confirmation_message):
            return self._confirm(user_id, snapshot, document, request.message)
        action = modification_intent(request.message) if document.modification is not None else None
        if action in {"cancel_modification", "clarify"}:
            return self._modification_reply(user_id, snapshot, document, request.message, cancel=action == "cancel_modification")
        rejected = (action == "cancel_selection" if document.modification is not None
            else document.pending_booking is not None and explicit_rejection(request.message))
        # A confirmation without an active matching challenge cannot be turned
        # into authority by an LLM, even if it is embedded/quoted in another text.
        if not rejected and ("confermo la prenotazione" in request.message.casefold()
                or "confermo la modifica" in request.message.casefold()
                or (document.pending_booking is not None and request.message.strip().casefold()
                    in {"si", "sì", "confermo", "ok", "procedi"})):
            try:
                saved = self.repository.lock_owned(user_id, conversation_id)
                if saved is None:
                    raise ConversationFailure(404, "not_found", "Conversazione non trovata.")
                current = self._decode(saved)
                if saved.state == "booked":
                    if current.booking_receipt is None:
                        raise unavailable()
                    return self._booked_outcome(saved, current, request.message)
                context = self._context(saved, current.conversation_state, current.itinerary_ids, pending=current.pending_booking,
                    receipt=current.booking_receipt, modification=current.modification)
                text = (selection_message(current.pending_booking) if context.pending_booking is not None
                    else "Nessuna selezione valida: scegli una proposta e attendi il riepilogo prima di confermare.")
                if current.modification is not None and context.pending_booking is not None:
                    text = self._modification_selection(context, current.pending_booking)
                outcome = self._outcome(context, text, problem=BookingProblem(code="confirmation_required", message=text))
                self._record(outcome, request.message)
                self.session.commit()
                return outcome
            except ConversationFailure:
                self.session.rollback()
                raise
            except Exception:
                self.session.rollback()
                raise unavailable() from None
        try:
            # No persistence/auth transaction is open here; the factory owns
            # provider lifetime and the planner owns separate short sessions.
            if rejected:
                response = ConversationResponse(state=state, message="", cancel_booking=True)
            else:
                with self.engine_factory() as engine:
                    raw = engine.respond(request.message, state, recent_messages=self.recent_messages)
                response = ConversationResponse.model_validate_json(raw.model_dump_json())
        except Exception:
            raise ConversationFailure(503, "provider_error", "Servizio conversazionale non disponibile.") from None
        if document.modification is not None and response.cancel_booking and not rejected:
            # The model cannot choose between cancelling a selection and the
            # whole modification without literal evidence from this message.
            return self._modification_reply(user_id, snapshot, document, request.message, cancel=False)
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
            context = self._context(saved, new_state, identifiers, receipt=document.booking_receipt, modification=document.modification)
            pending = document.pending_booking
            changed = (new_state.preferences != state.preferences or new_state.unresolved_fields != state.unresolved_fields
                or new_state.activity_preferences_known != state.activity_preferences_known
                or identifiers != document.itinerary_ids or response.cancel_booking
                or (response.planning_result is not None and not response.reused_result))
            if changed or context.planning_result is None or not context.planning_result.itineraries:
                pending = None
            booking_text, problem = None, None
            if response.booking_requested:
                selected = resolve_selection(response.booking_selection, request.message,
                    context.planning_result.itineraries if context.planning_result is not None else [])
                # Selection is never combined with an initial confirmation.
                pending = None
                if selected is not None:
                    pending = make_pending(selected,
                        original=new_state.last_result.itineraries[identifiers.index(selected.itinerary_id)], modification=document.modification)
                    booking_text = selection_message(pending)
                else:
                    booking_text = "Selezione assente o ambigua: indica una sola proposta valida, per posizione, destinazione o ID."
                    problem = BookingProblem(code="selection_required", message=booking_text)
            elif response.cancel_booking:
                booking_text = "Selezione annullata. Nessuna prenotazione eseguita; nessuna disponibilita riservata."
            elif pending is not None:
                booking_text = selection_message(pending)
            context = self._context(saved, new_state, identifiers, pending=pending,
                receipt=document.booking_receipt, modification=document.modification)
            if document.modification is not None:
                if pending is not None:
                    booking_text = self._modification_selection(context, pending)
                elif response.cancel_booking:
                    booking_text = "Selezione annullata. Modifica ancora attiva; la prenotazione originale resta valida."
            self.repository.complete_claimed(user_id, saved,
                serialize_state(new_state, identifiers, pending_booking=pending, booking_receipt=document.booking_receipt,
                    modification=document.modification, modification_history=document.modification_history), context.state)
            outcome = self._response(context, response, booking_text, problem)
            self._record(outcome, request.message)
            self.session.commit()
            return outcome
        except ItineraryCacheConflict:
            self.session.rollback()
            raise ConversationFailure(409, "concurrent_update", "Proposte modificate. Ricaricare la conversazione.") from None
        except ConversationFailure:
            self.session.rollback()
            raise
        except Exception:
            self.session.rollback()
            raise unavailable() from None

    def _modification_reply(self, user_id, snapshot, document, message, *, cancel):
        try:
            if cancel:
                transition = BookingModificationService(self.session).cancel(user_id,
                    document.modification.booking_id, document.modification.modification_id,
                    expected_version=snapshot.updated_at)
                saved, current = transition.snapshot, transition.document
                text = "Modifica annullata. Prenotazione originale mantenuta e preferenze precedenti ripristinate."
            else:
                saved = self.repository.lock_owned(user_id, snapshot.id)
                if saved is None or saved.updated_at != snapshot.updated_at:
                    raise BookingConflict()
                current = self._decode(saved)
                if (current.modification is None
                        or current.modification.modification_id != document.modification.modification_id):
                    raise BookingConflict()
                text = ("Vuoi annullare l'intera modifica e mantenere il viaggio originale, oppure solo la selezione "
                    "dell'itinerario? Scrivi 'Annulla la modifica' oppure 'Annulla la selezione'. "
                    "La prenotazione originale non viene cancellata.")
            context = self._context(saved, current.conversation_state, current.itinerary_ids,
                pending=current.pending_booking, receipt=current.booking_receipt, modification=current.modification)
            outcome = self._outcome(context, text)
            if not cancel:
                outcome.response.questions = ["Vuoi annullare l'intera modifica oppure solo la selezione dell'itinerario?"]
            self._record(outcome, message)
            self.session.commit()
            return outcome
        except ModificationFailure as error:
            self.session.rollback()
            raise ConversationFailure(error.status, error.code, error.message) from None
        except BookingConflict:
            self.session.rollback()
            raise ConversationFailure(409, "concurrent_update", "Stato modificato: ricarica la conversazione.") from None
        except ConversationFailure:
            self.session.rollback()
            raise
        except Exception:
            self.session.rollback()
            raise unavailable() from None

    @staticmethod
    def _modification_selection(context, pending):
        change = context.modification
        return (f"Modifica SIMULATA della prenotazione {change.booking_id}. Originale ancora valido: "
            f"{change.original_itinerary.destination.name}, {change.original_itinerary.start_date} - {change.original_itinerary.end_date}, "
            f"EUR {change.original_total:.2f}. Nuova proposta: {pending.proposal.destination.name}, "
            f"{pending.proposal.start_date} - {pending.proposal.end_date}, {pending.proposal.travelers} viaggiatori, "
            f"EUR {change.proposed_total:.2f}. Differenza EUR {change.price_difference:+.2f}. "
            f"Nessun pagamento reale. Per confermare invia esattamente: {pending.confirmation_message}")

    @staticmethod
    def _response(context, response, booking_text, problem):
        error = None
        status = 200
        if response.error is not None:
            text = ERROR_MESSAGES.get(response.error, "Impossibile generare le proposte. Riprova piu tardi.")
            error = ChatError(code=response.error, message=text)
            status = {"timeout": 504, "invalid_response": 502, "invalid_message": 422}.get(response.error, 503)
        # A current-turn error/question/information response never masquerades
        # as a successful generation by returning the internally retained cache.
        visible_result = context.planning_result if response.planning_result is not None or response.booking_requested else None
        return MessageOutcome(ChatResponse(**(context.model_dump() | {"planning_result": visible_result}),
            message=error.message if error else booking_text or response.message, questions=response.questions,
            reused_result=response.reused_result if visible_result is not None else False,
            presentation_fallback=response.presentation_fallback, error=error, booking_problem=problem), status)

    def _record(self, outcome, user_content):
        # Errors may retain safely acquired requirements, but are never a
        # completed transcript turn. All public validation precedes commit.
        if outcome.status == 200:
            outcome.response.messages = self.messages.append_turn(
                outcome.response.id, user_content, outcome.response.message)

    @staticmethod
    def _outcome(context, text, *, problem=None, status=200):
        return MessageOutcome(ChatResponse(**context.model_dump(), message=text, questions=[], reused_result=False,
            presentation_fallback=False, error=None, booking_problem=problem), status)

    def _booked_outcome(self, snapshot, document, message):
        try:
            context = self._context(snapshot, document.conversation_state, receipt=document.booking_receipt)
            same = exact_confirmation(message, document.booking_receipt.confirmation_message)
            text = (f"Prenotazione SIMULATA {context.booking.booking_id} confermata nel catalogo locale. "
                f"Itinerario {context.booking.itinerary.itinerary_id}, EUR {context.booking.itinerary.total_price:.2f}. "
                "Per un altro viaggio crea una nuova conversazione.")
            return self._outcome(context, text, problem=None if same else BookingProblem(code="already_booked", message=text))
        finally:
            self.session.rollback()

    def _confirm(self, user_id, snapshot, document, message):
        try:
            service = BookingModificationService(self.session) if document.modification is not None else self.bookings
            transition = service.confirm(user_id, snapshot, document, message)
            doc = transition.document
            context = self._context(transition.snapshot, doc.conversation_state, doc.itinerary_ids,
                                    pending=doc.pending_booking, receipt=doc.booking_receipt, modification=doc.modification)
            if transition.problem is not None:
                outcome = self._outcome(context, transition.problem.message, problem=transition.problem, status=409)
            else:
                text = (f"Prenotazione SIMULATA {context.booking.booking_id} confermata nel catalogo locale. "
                    f"Itinerario {doc.booking_receipt.itinerary_id}, totale EUR {context.booking.itinerary.total_price:.2f}.")
                outcome = self._outcome(context, text)
            self._record(outcome, message)
            self.session.commit()
            return outcome
        except BookingConflict:
            self.session.rollback()
            fresh, _, _ = self._load(user_id, snapshot.id)
            receipt = self.document.booking_receipt
            if fresh.state == "booked" and receipt is not None and exact_confirmation(message, receipt.confirmation_message):
                return self._booked_outcome(fresh, self.document, message)
            raise ConversationFailure(409, "concurrent_update", "Selezione modificata. Ricaricare la conversazione.") from None
        except ConversationFailure:
            self.session.rollback()
            raise
        except Exception:
            self.session.rollback()
            raise unavailable() from None
