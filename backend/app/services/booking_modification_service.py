"""Server-owned modification lifecycle. Caller owns the single commit/rollback."""

from secrets import token_hex
import re
from typing import Literal

from app.schemas.booking import BookingProblem, BookingReceipt
from app.schemas.chat import (BookingModification, ModificationRecord, deserialize_document,
                              serialize_state, without_cached_proposals)
from app.services.booking_service import BookingConflict, BookingService, BookingTransition, exact_confirmation, explicit_rejection
from app.services.itinerary_planner import utc


def modification_intent(message: str) -> Literal["cancel_modification", "cancel_selection", "clarify"] | None:
    """Literal whole-message authority, only inside an active modification.

    Negated, quoted, conditional and mixed requests never authorize cancellation.
    Unknown natural language still goes through extraction, with clarification
    rather than an implicit cancellation if the model signals cancel_booking.
    """
    text = " ".join(message.casefold().replace("’", "'").split()).rstrip(".!")
    text = re.sub(r"^per favore,? |,? per favore$", "", text).strip()
    if re.fullmatch(
        r"(?:(?:voglio|vorrei|desidero) (?:mantenere|tenere|conservare) la prenotazione (?:precedente|originale)|"
        r"(?:mantieni|tieni|conserva) la prenotazione (?:precedente|originale)|"
        r"(?:preferisco|voglio|vorrei) il viaggio (?:originale|precedente)|"
        r"(?:annulla|interrompi) (?:la (?:procedura di )?modifica|l'intera modifica|le modifiche)|"
        r"ho cambiato idea[,;:]? (?:mantieni|tieni|conserva) la prenotazione)", text):
        return "cancel_modification"
    if re.fullmatch(
        r"(?:(?:annulla|rimuovi|cancella) (?:(?:solo|soltanto) )?la selezione(?: dell'itinerario)?|"
        r"(?:solo|soltanto) la selezione)", text):
        return "cancel_selection"
    if (explicit_rejection(message) or text in {"cancella", "ho cambiato idea"}
            or (re.search(r"\b(?:annull\w*|cancell\w*|manten\w*|mantien\w*|prefer\w*)\b", text)
                and re.search(r"\b(?:modific\w*|prenotazion\w*|selezion\w*|viaggio (?:originale|precedente))\b", text))):
        return "clarify"
    return None


class ModificationFailure(Exception):
    def __init__(self, status, code, message):
        self.status, self.code, self.message = status, code, message
        super().__init__(code)


class ModificationRejected(Exception):
    def __init__(self, code):
        messages = {
            "price_changed": "Prezzi cambiati: genera nuove proposte e conferma nuovamente. La prenotazione originale resta valida.",
            "resources_unavailable": "Disponibilita insufficienti. La prenotazione originale resta valida; genera nuove proposte.",
            "departure_passed": "Il viaggio e gia iniziato: modifica non consentita. La prenotazione originale resta valida.",
            "proposal_changed": "Proposta o prenotazione cambiate: ricarica e genera nuove proposte. La prenotazione originale resta valida.",
        }
        self.problem = BookingProblem(code=code, message=messages[code])
        super().__init__(code)


class BookingModificationService(BookingService):
    changed = False
    def _owned_conversation(self, user_id, booking_id):
        booking = self.repository.get_owned(user_id, booking_id)
        if booking is None:
            raise ModificationFailure(404, "not_found", "Prenotazione non trovata.")
        conversation_id = booking.itinerary.conversation_id
        # Release auth/read snapshots before serializing on the conversation.
        self.session.rollback()
        snapshot = self.conversations.lock_owned(user_id, conversation_id)
        if snapshot is None:
            raise ModificationFailure(404, "not_found", "Prenotazione non trovata.")
        row = self.repository.lock_owned(user_id, booking_id)
        rows = self.repository.lock_itineraries(user_id, conversation_id)
        original = next((it for it in rows if it.id == row.itinerary_id), None) if row is not None else None
        if original is None or original.status != "booked" or row.status != "confirmed":
            raise ModificationFailure(409, "booking_changed", "Prenotazione modificata: ricarica lo stato.")
        return snapshot, deserialize_document(snapshot.preferences), row, rows, original

    def _started(self, original, saved_original=None):
        detail = self.itineraries.detail(original)
        departures = [detail.outbound_flight.departure_at]
        if saved_original is not None:
            departures.append(saved_original.outbound_flight.departure_at)
        return any(utc(value) <= self.clock() for value in departures)

    def begin(self, user_id, booking_id, expected_itinerary_id):
        snapshot, document, row, _, original = self._owned_conversation(user_id, booking_id)
        if original.id != expected_itinerary_id:
            raise ModificationFailure(409, "booking_changed", "Prenotazione modificata: ricarica lo stato.")
        if self._started(original):
            raise ModificationFailure(409, "departure_passed", "Il viaggio e gia iniziato: modifica non consentita.")
        if document.modification is not None:
            if document.modification.booking_id != booking_id:
                raise BookingConflict()
            return BookingTransition(snapshot, document)
        receipt = document.booking_receipt
        if (snapshot.state != "booked" or receipt is None or receipt.booking_id != row.id
                or receipt.itinerary_id != original.id):
            raise ModificationFailure(409, "unsupported_state", "Stato della conversazione non compatibile.")
        modification = BookingModification(modification_id=token_hex(6), booking_id=row.id,
            original_itinerary=self.itineraries.detail(original), original_state=document.conversation_state,
            original_receipt=receipt)
        payload = serialize_state(without_cached_proposals(document.conversation_state), booking_receipt=receipt,
            modification=modification, modification_history=document.modification_history)
        saved = self.conversations.replace_if_version(user_id, snapshot, payload, "collecting_requirements")
        if saved is None:
            raise BookingConflict()
        self.changed = True
        return BookingTransition(saved, deserialize_document(payload))

    def _record(self, modification, *, new=None):
        return ModificationRecord(modification_id=modification.modification_id, booking_id=modification.booking_id,
            original_itinerary_id=modification.original_itinerary.itinerary_id,
            new_itinerary_id=new.id if new is not None else None,
            original_total=str(modification.original_itinerary.total_price),
            new_total=str(new.total_price) if new is not None else None,
            outcome="confirmed" if new is not None else "cancelled", completed_at=self.clock())

    def cancel(self, user_id, booking_id, modification_id, *, expected_version=None):
        snapshot, document, _, rows, original = self._owned_conversation(user_id, booking_id)
        if expected_version is not None and snapshot.updated_at != expected_version:
            raise BookingConflict()
        modification = document.modification
        if modification is None:
            if any(record.modification_id == modification_id and record.outcome == "cancelled"
                   for record in document.modification_history):
                return BookingTransition(snapshot, document)
            raise ModificationFailure(409, "modification_changed", "Modifica non piu attiva: ricarica lo stato.")
        if (modification.modification_id != modification_id or modification.booking_id != booking_id
                or modification.original_itinerary.itinerary_id != original.id):
            raise ModificationFailure(409, "modification_changed", "Modifica cambiata: ricarica lo stato.")
        for itinerary in rows:
            if itinerary.status == "proposed":
                itinerary.status = "superseded"
        payload = serialize_state(modification.original_state, booking_receipt=modification.original_receipt,
            modification_history=[*document.modification_history, self._record(modification)])
        saved = self.conversations.replace_if_version(user_id, snapshot, payload, "booked")
        if saved is None:
            raise BookingConflict()
        self.session.flush()
        self.changed = True
        return BookingTransition(saved, deserialize_document(payload))

    def confirm(self, user_id, snapshot, document, message):
        modification, pending = document.modification, document.pending_booking
        if (modification is None or pending is None or snapshot.state != "booking_in_progress"
                or not exact_confirmation(message, pending.confirmation_message)
                or (pending.modification_id, pending.booking_id, pending.original_itinerary_id) !=
                   (modification.modification_id, modification.booking_id, modification.original_itinerary.itinerary_id)):
            raise BookingConflict()
        saved = self.conversations.replace_if_version(user_id, snapshot, document.model_dump(mode="json"), "booking_in_progress")
        if saved is None:
            raise BookingConflict()
        try:
            return self._confirm_claimed(user_id, saved, document)
        except ModificationRejected as error:
            # Validation precedes every booking/inventory write. Persist the
            # invalidation under the SAME CAS lock: never reopen a stale challenge
            # through rollback, or overwrite a concurrent selection after it.
            return self._invalidate_claimed(user_id, saved, document, error.problem)

    def _invalidate_claimed(self, user_id, saved, document, problem):
        rows = self.repository.lock_itineraries(user_id, saved.id)
        for row in rows:
            if row.status == "proposed":
                row.status = "unavailable" if row.id == document.pending_booking.itinerary_id else "superseded"
        payload = serialize_state(without_cached_proposals(document.conversation_state),
            booking_receipt=document.booking_receipt, modification=document.modification,
            modification_history=document.modification_history)
        self.session.flush()
        saved = self.conversations.complete_claimed(user_id, saved, payload, "collecting_requirements")
        return BookingTransition(saved, deserialize_document(payload), problem)

    def _confirm_claimed(self, user_id, saved, document):
        modification, pending = document.modification, document.pending_booking
        booking = self.repository.lock_owned(user_id, modification.booking_id)
        rows = self.repository.lock_itineraries(user_id, saved.id)
        old = next((row for row in rows if row.id == modification.original_itinerary.itinerary_id), None)
        selected = next((row for row in rows if row.id == pending.itinerary_id), None)
        if (booking is None or old is None or old.status != "booked" or booking.status != "confirmed"
                or booking.itinerary_id != old.id or selected is None or selected.status != "proposed"
                or pending.itinerary_id not in document.itinerary_ids):
            raise ModificationRejected("proposal_changed")
        state = document.conversation_state
        originals = state.last_result.itineraries if state.last_result is not None else []
        if (len(originals) != len(document.itinerary_ids)
                or originals[document.itinerary_ids.index(selected.id)] != pending.proposal):
            raise ModificationRejected("proposal_changed")
        quantities, resources = self.repository.lock_resources(selected, old)
        previous = self.repository.quantities(old)
        if any(not set(requested).issubset(rows) for requested, rows in zip(previous, resources)):
            raise ModificationRejected("resources_unavailable")
        if self._started(old, modification.original_itinerary):
            raise ModificationRejected("departure_passed")
        if not self.itineraries.matches(modification.original_itinerary, self.itineraries.detail(old)):
            raise ModificationRejected("proposal_changed")
        problem = self._check(selected, pending, state, quantities, resources, credits=previous)
        if problem:
            raise ModificationRejected(problem)
        self.repository.apply_delta(previous, quantities, resources)
        # Assign relationship as well as FK: do not project a cached original itinerary.
        booking.itinerary = selected
        old.status, selected.status = "superseded", "booked"
        for other in rows:
            if other.status == "proposed":
                other.status = "superseded"
        receipt = BookingReceipt(booking_id=booking.id, itinerary_id=selected.id,
                                 confirmation_message=pending.confirmation_message)
        payload = serialize_state(without_cached_proposals(state), booking_receipt=receipt,
            modification_history=[*document.modification_history, self._record(modification, new=selected)])
        self.session.flush()
        saved = self.conversations.complete_claimed(user_id, saved, payload, "booked")
        return BookingTransition(saved, deserialize_document(payload))
