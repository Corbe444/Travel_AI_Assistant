"""Deterministic two-step booking; no provider, planner search or external I/O."""

from dataclasses import dataclass
from datetime import datetime, timezone
import re
from secrets import token_hex

from app.repositories.booking_repository import BookingRepository
from app.repositories.conversation_repository import ConversationRepository
from app.schemas.booking import (BookingDetail, BookingPage, BookingPreview, BookingProblem,
                                 BookingReceipt, BookingSummary, PendingBooking)
from app.schemas.chat import serialize_state, without_cached_proposals
from app.services.itinerary_persistence_service import ItineraryPersistenceService
from app.services.itinerary_planner import utc
from app.services.preference_service import PreferenceService


class BookingConflict(Exception):
    pass


def exact_confirmation(message, expected):
    # Full-string comparison: no stripping quotes, embedded instructions or prose.
    return message.strip().casefold() == expected.casefold()


def explicit_rejection(message):
    # A literal refusal can discard a pending selection without asking an LLM.
    return bool(re.fullmatch(r"(?:no|annulla(?: la (?:selezione|prenotazione))?|rifiuto(?: la prenotazione)?|"
        r"non voglio(?: più| piu)? prenotare|non confermo(?: la prenotazione.*)?)[.!]*",
        message.strip().casefold()))


def resolve_selection(selection, message, proposals):
    """Verify literal evidence and resolve ONLY within ordered server proposals.

    Contradictory selectors and equal cheapest totals require clarification.
    LLM output proposes a selector; it never supplies a trusted resource or price.
    """
    if selection is None or not selection.quote.strip() or selection.quote not in message:
        return None
    text = message.casefold()
    groups = []
    explicit_ids = {int(value) for value in re.findall(r"\bitinerario\s+(?:numero\s+)?([0-9]+)\b", text)}
    if explicit_ids:
        if len(explicit_ids) != 1:
            return None
        groups.append({p.itinerary_id for p in proposals if p.itinerary_id in explicit_ids})
    positions = set()
    for index, stem in enumerate(("prim", "second", "terz"), 1):
        if re.search(rf"\b{stem}[oa]\b", text):
            positions.add(index)
    positions.update(int(value) for value in re.findall(r"\bproposta\s+([1-3])\b", text))
    if positions:
        if len(positions) != 1:
            return None
        groups.append({p.itinerary_id for i, p in enumerate(proposals, 1) if i in positions})
    destination_ids = {p.itinerary_id for p in proposals
        if re.search(rf"(?<!\w){re.escape(p.destination.name.casefold())}(?!\w)", text)}
    if destination_ids:
        groups.append(destination_ids)
    cheapest = bool(re.search(r"\bpi[uù]\s+economic[oa]\b|\bmeno\s+car[oa]\b", text))
    if cheapest and proposals:
        lowest = min(p.costs.total for p in proposals)
        groups.append({p.itinerary_id for p in proposals if p.costs.total == lowest})
    # The model's value must itself have supporting literal evidence.
    if selection.kind == "itinerary_id":
        if not selection.value.isdecimal() or int(selection.value) not in explicit_ids:
            return None
    elif selection.kind == "position":
        if not selection.value.isdecimal() or int(selection.value) not in positions:
            return None
    elif selection.kind == "destination":
        if not selection.value.strip() or selection.value.casefold() not in text or not any(
                selection.value.casefold() == p.destination.name.casefold() for p in proposals):
            return None
    elif not cheapest:
        return None
    if not groups or any(not group for group in groups):
        return None
    # Multiple criteria may narrow a destination shared by several proposals.
    candidates = set.intersection(*groups)
    return next((p for p in proposals if p.itinerary_id in candidates), None) if len(candidates) == 1 else None


def preview(pending):
    return BookingPreview(itinerary_id=pending.itinerary_id, proposal=pending.proposal,
                          confirmation_message=pending.confirmation_message)


def selection_message(pending):
    p = pending.proposal
    flights = "; ".join(f"{f.departure_airport.code}-{f.arrival_airport.code} "
        f"{f.departure_at.isoformat()} / {f.arrival_at.isoformat()}" for f in (p.outbound_flight, p.return_flight))
    activities = "; ".join(f"{d.date}: {d.activity.name}, {d.activity.start_at.isoformat()} - "
        f"{d.activity.end_at.isoformat()}" for d in p.days)
    return (f"Prenotazione SIMULATA nel catalogo locale. Itinerario {pending.itinerary_id}: {p.destination.name}, "
        f"{p.start_date} - {p.end_date}, {p.travelers} viaggiatori. Voli: {flights}. "
        f"Albergo: {p.hotel.name}, {p.hotel.rooms} camere, {len(p.hotel.nights)} notti. "
        f"Attivita: {activities}. Totale EUR {p.costs.total:.2f}. Nessuna disponibilita riservata. "
        f"Per confermare invia esattamente: {pending.confirmation_message}")


def make_pending(proposal, *, original=None, modification=None):
    # Preserve the ORIGINAL proposal, including its original schedules, not a
    # detail reconstructed later from mutable catalogue metadata.
    from app.schemas.itinerary import ItineraryProposal
    return PendingBooking(itinerary_id=proposal.itinerary_id,
        proposal=original if original is not None else ItineraryProposal.model_validate(
            proposal.model_dump(exclude={"itinerary_id", "status"})),
        confirmation_code=token_hex(6),
        **({"modification_id": modification.modification_id, "booking_id": modification.booking_id,
            "original_itinerary_id": modification.original_itinerary.itinerary_id} if modification is not None else {}))


@dataclass
class BookingTransition:
    snapshot: object
    document: object
    problem: BookingProblem | None = None


class BookingService:
    def __init__(self, session, *, clock=None):
        self.session = session
        self.repository = BookingRepository(session)
        self.conversations = ConversationRepository(session)
        self.itineraries = ItineraryPersistenceService(session)
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def project(self, row, *, detail=False):
        itinerary = self.itineraries.detail(row.itinerary) if detail else self.itineraries.summary(row.itinerary)
        model = BookingDetail if detail else BookingSummary
        return model(booking_id=row.id, status=row.status, created_at=row.created_at, itinerary=itinerary)

    def get(self, user_id, booking_id):
        row = self.repository.get_owned(user_id, booking_id)
        return self.project(row, detail=True) if row is not None else None

    def list(self, user_id, limit=20, offset=0):
        rows, total = self.repository.list_owned(user_id, limit, offset)
        return BookingPage(items=[self.project(row) for row in rows], total=total, limit=limit, offset=offset)

    def _check(self, selected, pending, state, quantities, resources, credits=None):
        p = pending.proposal
        preferences, missing = PreferenceService().to_travel_preferences(state)
        if missing or preferences != state.last_planned_preferences:
            return "proposal_changed"
        for requested, rows in zip(quantities, resources):
            if not set(requested).issubset(rows) or (credits is None and set(requested) != set(rows)):
                return "resources_unavailable"
        flights, nights, activities = resources
        if any(utc(flights[identifier].departure_at) <= self.clock() for identifier in quantities[0]):
            return "departure_passed"
        for associations, rows, key, price_field in (
            (selected.itinerary_flights, flights, "flight_id", "price"),
            (selected.itinerary_hotels, nights, "availability_id", "price_per_night"),
            (selected.itinerary_activities, activities, "availability_id", "price"),
        ):
            if any(getattr(rows[getattr(item, key)], price_field) != item.price_snapshot for item in associations):
                return "price_changed"
        if any(getattr(rows[identifier], attribute) + credit.get(identifier, 0) < quantity
               for requested, rows, attribute, credit in zip(quantities, resources,
                    ("available_seats", "available_rooms", "available_slots"), credits or ({}, {}, {}))
               for identifier, quantity in requested.items()):
            return "resources_unavailable"
        try:
            catalog = self.itineraries.repository.catalog([p])
            self.itineraries.validate(p, preferences, catalog)
            current = self.itineraries.detail(selected)
            if not self.itineraries.matches(p, current):
                return "proposal_changed"
            # Additional essential catalogue attributes not checked by planner.
            if ((p.hotel.name, p.hotel.stars, p.hotel.room_capacity) !=
                    (current.hotel.name, current.hotel.stars, current.hotel.room_capacity)
                    or [(d.activity.name, d.activity.category, d.activity.target_audience) for d in p.days] !=
                       [(d.activity.name, d.activity.category, d.activity.target_audience) for d in current.days]
                    or p.outbound_flight.departure_airport != current.outbound_flight.departure_airport
                    or p.outbound_flight.arrival_airport != current.outbound_flight.arrival_airport):
                return "proposal_changed"
        except (ValueError, KeyError, IndexError, TypeError):
            return "proposal_changed"
        return None

    def confirm(self, user_id, snapshot, document, message):
        """Recheck exact authority here too. Writes only; caller commits once."""
        pending = document.pending_booking
        if (pending is None or snapshot.state != "booking_in_progress"
                or not exact_confirmation(message, pending.confirmation_message)):
            raise BookingConflict()
        saved = self.conversations.replace_if_version(user_id, snapshot,
            document.model_dump(mode="json"), "booking_in_progress")
        if saved is None:
            raise BookingConflict()
        rows = self.repository.lock_itineraries(user_id, snapshot.id)
        # This check under the conversation lock enforces one booking per
        # conversation without introducing a schema change.
        if self.repository.for_conversation(user_id, snapshot.id) is not None or any(row.status == "booked" for row in rows):
            raise BookingConflict()
        selected = next((row for row in rows if row.id == pending.itinerary_id), None)
        state = document.conversation_state
        originals = state.last_result.itineraries if state.last_result is not None else []
        valid = (selected is not None and selected.status == "proposed"
            and pending.itinerary_id in document.itinerary_ids
            and len(originals) == len(document.itinerary_ids)
            and originals[document.itinerary_ids.index(pending.itinerary_id)] == pending.proposal)
        problem = "proposal_changed"
        if valid:
            quantities, resources = self.repository.lock_resources(selected)
            problem = self._check(selected, pending, state, quantities, resources)
        if problem:
            if selected is not None and selected.status == "proposed":
                selected.status = "unavailable"
            for row in rows:
                if row.status == "proposed":
                    row.status = "superseded"
            state = without_cached_proposals(state)
            payload = serialize_state(state)
            text = {"price_changed": "Prezzi cambiati: genera nuove proposte e conferma nuovamente.",
                "resources_unavailable": "Risorse non piu disponibili: genera nuove proposte.",
                "departure_passed": "La partenza e gia avvenuta: genera nuove proposte.",
                "proposal_changed": "La proposta o i suoi orari sono cambiati: genera nuove proposte."}[problem]
            issue = BookingProblem(code=problem, message=text)
            phase = "collecting_requirements"
        else:
            self.repository.decrement(quantities, resources)
            row = self.repository.insert(user_id, selected.id)
            selected.status = "booked"
            for other in rows:
                if other.status == "proposed":
                    other.status = "superseded"
            receipt = BookingReceipt(booking_id=row.id, itinerary_id=selected.id,
                                     confirmation_message=pending.confirmation_message)
            payload = serialize_state(without_cached_proposals(state), booking_receipt=receipt)
            issue, phase = None, "booked"
        self.session.flush()
        saved = self.conversations.complete_claimed(user_id, saved, payload, phase)
        from app.schemas.chat import deserialize_document
        return BookingTransition(saved, deserialize_document(payload), issue)
