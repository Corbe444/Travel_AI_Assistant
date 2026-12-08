"""Isolated PostgreSQL inventory, JWT, fake providers and modification races."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from threading import Barrier, Event

import pytest
from sqlalchemy import select, text

from app.database import SessionLocal
from app.models import Booking, Conversation, Flight, HotelAvailability, ActivityAvailability, Itinerary, Message
from app.repositories.booking_repository import BookingRepository
from app.repositories.conversation_repository import ConversationRepository
from app.services.booking_modification_service import BookingModificationService
from app.services.booking_service import BookingService
from test_bookings_api import api, booking_api, generated, select_first, confirmed, stocks
from test_conversation_service import extraction
from test_conversations_api import say
from test_images_api import vision_api, analyze

pytestmark = pytest.mark.integration
BASE = "/api/v1/bookings"


def initial(a):
    cid, _ = generated(a)
    response = confirmed(a, cid, select_first(a, cid))
    assert response.status_code == 200, response.text
    return cid, response.json()["booking"]


def begin(a, booking, headers=None):
    return a.client.post(f"{BASE}/{booking['booking_id']}/modification", headers=headers or a.headers,
        json={"expected_itinerary_id": booking["itinerary"]["itinerary_id"]})


def start(a, booking):
    response = begin(a, booking)
    assert response.status_code == 200, response.text
    return response.json()


def cancel(a, booking, context, headers=None):
    return a.client.post(f"{BASE}/{booking['booking_id']}/modification/cancel", headers=headers or a.headers,
        json={"modification_id": context["modification"]["modification_id"]})


def alternatives(a, cid):
    a.handler.return_value = extraction("generate_itinerary")
    response = say(a, cid, "Genera alternative")
    assert response.status_code == 200, response.text
    assert response.json()["planning_result"]["itineraries"]
    return response.json()


def context(a, cid):
    return a.client.get(f"/api/v1/conversations/{cid}", headers=a.headers).json()


def expected_delta(before, old, new):
    result = before.copy()
    for proposal, sign in ((old, 1), (new, -1)):
        for field in ("outbound_flight", "return_flight"):
            item = proposal[field]
            result["Flight", item["flight_id"]] += sign * item["passengers"]
        for item in proposal["hotel"]["nights"]:
            result["HotelAvailability", item["availability_id"]] += sign * item["rooms"]
        for day in proposal["days"]:
            item = day["activity"]
            result["ActivityAvailability", item["availability_id"]] += sign * item["participants"]
    return result


def change_travelers(a, cid, travelers):
    from app.schemas.itinerary import ItineraryProposal
    p = a.result.itineraries[0].model_dump()
    p['travelers'], p['total_budget'] = travelers, Decimal('5000.00')
    for flight in (p['outbound_flight'], p['return_flight']):
        flight['passengers'] = travelers
        flight['total_price'] = flight['price_per_passenger'] * travelers
    rooms = (travelers + p['hotel']['room_capacity'] - 1) // p['hotel']['room_capacity']
    p['hotel']['rooms'] = rooms
    for night in p['hotel']['nights']:
        night['rooms'], night['total_price'] = rooms, night['price_per_room'] * rooms
    for day in p['days']:
        day['activity']['participants'] = travelers
        day['activity']['total_price'] = day['activity']['price_per_participant'] * travelers
    costs = p['costs']
    costs['flights'] = p['outbound_flight']['total_price'] + p['return_flight']['total_price']
    costs['hotels'] = sum(n['total_price'] for n in p['hotel']['nights'])
    costs['activities'] = sum(d['activity']['total_price'] for d in p['days'])
    costs['total'] = costs['flights'] + costs['hotels'] + costs['activities']
    costs['remaining_budget'] = p['total_budget'] - costs['total']
    a.result.itineraries[:] = [ItineraryProposal.model_validate(p)]
    a.handler.return_value = extraction(travelers=travelers, budget_amount='5000.00', budget_unit='total')
    response = say(a, cid, f'Siamo {travelers}, budget totale 5000 euro')
    assert response.status_code == 200, response.text
    return select_first(a, cid)


def test_begin_is_persistent_idempotent_owned_and_keeps_original_active(booking_api):
    a = booking_api
    cid, booking = initial(a)
    before, calls = stocks(a), a.handler.call_count
    old = context(a, cid)
    started = start(a, booking)
    assert started["state"] == "collecting_requirements" and started["modification"]
    assert started["booking"] == booking and started["preferences"] == old["preferences"]
    assert started["requires_regeneration"] and started["planning_result"] is None
    assert context(a, cid) == started == start(a, booking)
    assert stocks(a) == before and a.handler.call_count == calls
    with SessionLocal() as session:
        row = session.get(Conversation, cid)
        assert row.preferences["modification"]["original_state"]["preferences"] == old["preferences"]
        assert session.get(Itinerary, booking["itinerary"]["itinerary_id"]).status == "booked"
        assert len(session.scalars(select(Message).where(Message.conversation_id == cid)).all()) == 8
    assert begin(a, booking, a.other).status_code == 404
    assert cancel(a, booking, started, a.other).status_code == 404
    assert a.client.post(f"{BASE}/{booking['booking_id']}/modification",
        json={"expected_itinerary_id": booking['itinerary']['itinerary_id']}).status_code == 401
    assert a.client.post(f"{BASE}/{booking['booking_id']}/modification", headers=a.headers,
        json={"expected_itinerary_id": True}).status_code == 422
    schema = a.client.get('/openapi.json').json()
    for suffix in ('modification', 'modification/cancel'):
        assert schema['paths'][f'{BASE}/{{booking_id}}/{suffix}']['post']['security'] == [{'BearerAuth': []}]


@pytest.mark.parametrize("position", [1, 2, 3])
def test_success_preserves_id_history_prices_and_exact_net_inventory(booking_api, position):
    a = booking_api
    cid, booking = initial(a)
    start(a, booking)
    before = stocks(a)
    alternatives(a, cid)
    pending = select_first(a, cid, position=position)
    change = pending["modification"]
    proposed = pending["pending_booking"]["proposal"]
    assert Decimal(change["price_difference"]) == Decimal(proposed["costs"]["total"]) - Decimal(booking["itinerary"]["total_price"])
    assert "Confermo la modifica" in pending["pending_booking"]["confirmation_message"]
    assert str(booking["booking_id"]) in pending["pending_booking"]["confirmation_message"]
    expected = expected_delta(before, booking["itinerary"], proposed)
    result = confirmed(a, cid, pending)
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["state"] == "booked" and body["modification"] is None
    assert body["booking"]["booking_id"] == booking["booking_id"]
    assert body["booking"]["itinerary"]["itinerary_id"] == pending["pending_booking"]["itinerary_id"]
    saved = context(a, cid)
    assert stocks(a) == expected and saved == {k: v for k, v in body.items() if k in saved}
    again = confirmed(a, cid, pending)
    assert again.status_code == 200 and again.json()["booking"] == body["booking"]
    assert again.json()["messages"] == [] and stocks(a) == expected
    with SessionLocal() as session:
        old = session.get(Itinerary, booking["itinerary"]["itinerary_id"])
        assert old.status == "superseded" and str(old.total_price) == booking["itinerary"]["total_price"]
        records = session.get(Conversation, cid).preferences["modification_history"]
        assert records[-1]["outcome"] == "confirmed" and records[-1]["new_itinerary_id"] == pending["pending_booking"]["itinerary_id"]
        assert len(session.scalars(select(Booking).join(Itinerary).where(Itinerary.conversation_id == cid)).all()) == 1
    detail = a.client.get(f"{BASE}/{booking['booking_id']}", headers=a.headers).json()
    assert detail == body["booking"]
    assert a.client.get(BASE, headers=a.headers).json()["items"][0]["itinerary"]["itinerary_id"] == detail["itinerary"]["itinerary_id"]
    assert begin(a, booking).status_code == 409  # stale dashboard cannot start against the new booking


def test_reserved_shared_resources_can_be_reused_with_zero_free_stock_at_confirmation(booking_api):
    a = booking_api
    cid, booking = initial(a)
    start(a, booking)
    alternatives(a, cid)
    pending = select_first(a, cid)
    with SessionLocal() as session:
        for model, field in ((Flight, 'available_seats'), (HotelAvailability, 'available_rooms'), (ActivityAvailability, 'available_slots')):
            for identifier in a.resource_ids[model]:
                setattr(session.get(model, identifier), field, 0)
        session.commit()
    before = stocks(a)
    response = confirmed(a, cid, pending)
    assert response.status_code == 200, response.text
    assert stocks(a) == before


@pytest.mark.parametrize("travelers", [1, 3])
def test_changed_travelers_releases_or_acquires_only_quantity_differences(booking_api, travelers):
    a = booking_api
    cid, booking = initial(a)
    start(a, booking)
    pending = change_travelers(a, cid, travelers)
    before = stocks(a)
    result = confirmed(a, cid, pending)
    assert result.status_code == 200, result.text
    assert stocks(a) == expected_delta(before, booking['itinerary'], pending['pending_booking']['proposal'])


@pytest.mark.parametrize("kind", ["flight_stock", "hotel_stock", "activity_stock", "flight_price", "hotel_price", "activity_price", "schedule", "started"])
def test_failed_checks_invalidate_selection_but_preserve_original_history_and_inventory(booking_api, monkeypatch, kind):
    a = booking_api
    cid, booking = initial(a)
    start(a, booking)
    if kind.endswith('stock'):
        pending = change_travelers(a, cid, 3)
    else:
        alternatives(a, cid)
        pending = select_first(a, cid, position=2)
    p = pending['pending_booking']['proposal']
    with SessionLocal() as session:
        model, identifier, field = (Flight, p['outbound_flight']['flight_id'], 'price')
        if kind.startswith('hotel'):
            model, identifier, field = HotelAvailability, p['hotel']['nights'][0]['availability_id'], 'price_per_night'
        elif kind.startswith('activity'):
            model, identifier, field = ActivityAvailability, p['days'][0]['activity']['availability_id'], 'price'
        row = session.get(model, identifier)
        if kind.endswith('stock'):
            # Three travelers require more than the original two-traveler credit.
            setattr(row, {'Flight':'available_seats', 'HotelAvailability':'available_rooms', 'ActivityAvailability':'available_slots'}[type(row).__name__], 0)
        elif kind.endswith('price'):
            setattr(row, field, getattr(row, field) + Decimal('0.01'))
        elif kind == 'schedule':
            from datetime import timedelta
            row.arrival_at += timedelta(minutes=5)
        session.commit()
    if kind == 'started':
        monkeypatch.setattr(BookingModificationService, '_started', lambda *args: True)
    before, saved = stocks(a), context(a, cid)
    with SessionLocal() as session:
        history_before = [(m.id, m.content) for m in session.scalars(select(Message).where(Message.conversation_id == cid))]
    result = confirmed(a, cid, pending)
    assert result.status_code == 409, result.text
    assert result.json()['booking_problem']['code'] == ('price_changed' if kind.endswith('price') else
        'resources_unavailable' if kind.endswith('stock') else 'departure_passed' if kind == 'started' else 'proposal_changed')
    updated = context(a, cid)
    assert stocks(a) == before and updated['booking'] == saved['booking'] == booking
    assert updated['state'] == 'collecting_requirements' and updated['requires_regeneration']
    assert updated['planning_result'] is None and updated['pending_booking'] is None
    assert updated['preferences'] == saved['preferences']
    assert updated['modification']['modification_id'] == saved['modification']['modification_id']
    assert updated['modification']['proposed_total'] is None and updated['modification']['price_difference'] is None
    assert updated['updated_at'] != saved['updated_at']
    assert result.json()['pending_booking'] is None and result.json()['requires_regeneration']
    with SessionLocal() as session:
        assert session.get(Booking, booking['booking_id']).itinerary_id == booking['itinerary']['itinerary_id']
        document = session.get(Conversation, cid).preferences
        assert document['pending_booking'] is None and document['itinerary_ids'] == []
        assert document['conversation_state']['last_result'] is None
        assert session.get(Itinerary, pending['pending_booking']['itinerary_id']).status == 'unavailable'
        assert session.get(Itinerary, booking['itinerary']['itinerary_id']).status == 'booked'
        assert [(m.id, m.content) for m in session.scalars(select(Message).where(Message.conversation_id == cid))] == history_before


def test_cancel_restores_preferences_invalidates_alternatives_and_keeps_transcript(booking_api):
    a = booking_api
    cid, booking = initial(a)
    original = context(a, cid)
    started = start(a, booking)
    alternatives(a, cid)
    pending = select_first(a, cid)
    a.handler.return_value = extraction(country='ES', month=7, clear=['departure_airport'])
    changed = say(a, cid, "Invece Spagna a luglio; cancella l'aeroporto, devo ancora sceglierlo")
    assert changed.status_code == 200, changed.text
    assert changed.json()['preferences']['country'] == 'ES'
    assert changed.json()['preferences']['departure_airport'] is None
    assert context(a, cid)['preferences'] == changed.json()['preferences']
    before = stocks(a)
    response = cancel(a, booking, started)
    assert response.status_code == 200, response.text
    restored = response.json()
    assert restored['state'] == 'booked' and restored['modification'] is None
    assert restored['preferences'] == original['preferences'] and restored['booking'] == booking
    assert restored['pending_booking'] is None and restored['planning_result'] is None and stocks(a) == before
    assert cancel(a, booking, started).json() == restored
    assert confirmed(a, cid, pending).json()['booking'] == booking and stocks(a) == before
    restarted = start(a, booking)
    assert restarted['modification']['modification_id'] != started['modification']['modification_id']
    assert cancel(a, booking, started).status_code == 409  # stale cancel must not cancel the new operation
    assert context(a, cid)['modification'] == restarted['modification']
    with SessionLocal() as session:
        assert session.get(Itinerary, pending['pending_booking']['itinerary_id']).status == 'superseded'
        messages = session.scalars(select(Message).where(Message.conversation_id == cid)).all()
        assert any('Modifica annullata' in m.content for m in messages)


def test_generic_quoted_stale_and_replaced_challenges_never_modify_booking(booking_api):
    a = booking_api
    cid, booking = initial(a)
    start(a, booking)
    alternatives(a, cid)
    old = select_first(a, cid)
    pending = select_first(a, cid, position=2)
    before, calls = stocks(a), a.handler.call_count
    for message in ('Confermo', 'Ok', 'Procedi', 'Confermo la modifica',
                    'Dico: ' + pending['pending_booking']['confirmation_message'], old['pending_booking']['confirmation_message']):
        response = say(a, cid, message)
        assert response.status_code == 200 and response.json()['booking'] == booking
        assert response.json()['pending_booking'] == pending['pending_booking']
    assert stocks(a) == before and a.handler.call_count == calls


def test_failure_after_inventory_or_transcript_write_rolls_back_everything(booking_api, monkeypatch):
    from app.repositories.message_repository import MessageRepository
    a = booking_api
    cid, booking = initial(a)
    start(a, booking)
    alternatives(a, cid)
    pending = select_first(a, cid, position=2)
    before, saved = stocks(a), context(a, cid)
    original = MessageRepository.append_turn
    def broken(repository, *args):
        original(repository, *args)
        repository.session.execute(text('SELECT 1 / 0'))
    monkeypatch.setattr(MessageRepository, 'append_turn', broken)
    result = confirmed(a, cid, pending)
    assert result.status_code == 503 and stocks(a) == before and context(a, cid) == saved
    assert 'SELECT' not in result.text
    with SessionLocal() as session:
        assert session.get(Booking, booking['booking_id']).itinerary_id == booking['itinerary']['itinerary_id']


def test_concurrent_duplicate_modification_confirmations_are_idempotent(booking_api, monkeypatch):
    a = booking_api
    cid, booking = initial(a)
    start(a, booking)
    alternatives(a, cid)
    pending = select_first(a, cid, position=2)
    before = stocks(a)
    barrier = Barrier(2, action=a.assert_released)
    original = BookingModificationService.confirm
    def synchronized(service, *args):
        barrier.wait(timeout=15)
        return original(service, *args)
    monkeypatch.setattr(BookingModificationService, 'confirm', synchronized)
    a.parallel[0] = True
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: confirmed(a, cid, pending), range(2)))
    assert [r.status_code for r in results] == [200, 200], [r.text for r in results]
    assert results[0].json()['booking'] == results[1].json()['booking']
    assert stocks(a) == expected_delta(before, booking['itinerary'], pending['pending_booking']['proposal'])
    assert sorted(len(r.json()['messages']) for r in results) == [0, 2]


@pytest.mark.parametrize('winner', ['cancel', 'confirmation'])
def test_cancel_and_confirmation_serialize_on_conversation_without_partial_changes(booking_api, monkeypatch, winner):
    a = booking_api
    cid, booking = initial(a)
    started = start(a, booking)
    alternatives(a, cid)
    pending = select_first(a, cid, position=2)
    before = stocks(a)
    entered, release = Event(), Event()
    method = 'confirm' if winner == 'cancel' else 'cancel'
    original = getattr(BookingModificationService, method)
    def delayed(service, *args):
        entered.set()
        assert release.wait(15)
        return original(service, *args)
    monkeypatch.setattr(BookingModificationService, method, delayed)
    a.parallel[0] = True
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(confirmed, a, cid, pending) if winner == 'cancel' else executor.submit(cancel, a, booking, started)
        assert entered.wait(15)
        try:
            result = cancel(a, booking, started) if winner == 'cancel' else confirmed(a, cid, pending)
            assert result.status_code == 200, result.text
        finally:
            release.set()
        loser = future.result(15)
    assert loser.status_code == 409
    assert stocks(a) == (before if winner == 'cancel' else expected_delta(before, booking['itinerary'], pending['pending_booking']['proposal']))


def test_modification_and_new_booking_compete_for_shared_stock_without_overbooking(booking_api, monkeypatch):
    a = booking_api
    cid, booking = initial(a)
    start(a, booking)
    alternatives(a, cid)
    pending = select_first(a, cid, position=2)
    other_cid, _ = generated(a, a.other)
    other = select_first(a, other_cid, a.other, position=2)
    # Candidate-only resource is contested by both transactions.
    old_ids = {d['activity']['availability_id'] for d in booking['itinerary']['days']}
    candidate = next(d['activity']['availability_id'] for d in pending['pending_booking']['proposal']['days'] if d['activity']['availability_id'] not in old_ids)
    with SessionLocal() as session:
        session.get(ActivityAvailability, candidate).available_slots = 2
        session.commit()
    barrier = Barrier(2, action=a.assert_released)
    for cls in (BookingService, BookingModificationService):
        original = cls.confirm
        def synchronized(service, *args, original=original):
            barrier.wait(timeout=15)
            return original(service, *args)
        monkeypatch.setattr(cls, 'confirm', synchronized)
    a.parallel[0] = True
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(confirmed, a, cid, pending), executor.submit(confirmed, a, other_cid, other, a.other)]
        results = [f.result(20) for f in futures]
    assert sorted(r.status_code for r in results) == [200, 409], [r.text for r in results]
    assert stocks(a)['ActivityAvailability', candidate] == 0 and min(stocks(a).values()) >= 0


def test_started_trips_cannot_begin_modification_and_stale_clients_cannot_overwrite(booking_api, monkeypatch):
    a = booking_api
    cid, booking = initial(a)
    before, saved = stocks(a), context(a, cid)
    monkeypatch.setattr(BookingModificationService, '_started', lambda *args: True)
    response = begin(a, booking)
    assert response.status_code == 409 and response.json()['detail']['code'] == 'departure_passed'
    assert stocks(a) == before and context(a, cid) == saved


def test_images_work_in_modification_until_selection_and_history_remains_accessible(booking_api, vision_api):
    a = booking_api
    cid, booking = initial(a)
    assert analyze(a, cid).status_code == 409
    started = start(a, booking)
    before = stocks(a)
    response = analyze(a, cid)
    assert response.status_code == 200 and stocks(a) == before and context(a, cid) == started
    assert a.vision_handler.call_count == 1
    alternatives(a, cid)
    select_first(a, cid)
    assert analyze(a, cid).status_code == 409 and a.vision_handler.call_count == 1
    history = a.client.get(f'/api/v1/conversations/{cid}/messages?limit=2', headers=a.headers).json()
    assert len(history['items']) == 2 and history['next_before_id'] is not None
    previous = a.client.get(f"/api/v1/conversations/{cid}/messages?before_id={history['next_before_id']}", headers=a.headers).json()
    assert previous['items'][-1]['id'] < history['items'][0]['id']
    assert cancel(a, booking, started).status_code == 200
    assert analyze(a, cid).status_code == 409


def test_price_change_requires_fresh_proposals_and_a_new_explicit_challenge(booking_api):
    a = booking_api
    cid, booking = initial(a)
    start(a, booking)
    alternatives(a, cid)
    old = select_first(a, cid)
    identifier = old['pending_booking']['proposal']['outbound_flight']['flight_id']
    with SessionLocal() as session:
        session.get(Flight, identifier).price += Decimal('1.00')
        session.commit()
    assert confirmed(a, cid, old).status_code == 409
    # Fake planner now observes the updated catalog price, without rewriting snapshots.
    p = a.result.itineraries[0]
    outbound = p.outbound_flight.model_copy(update={'price_per_passenger': p.outbound_flight.price_per_passenger + 1,
        'total_price': p.outbound_flight.total_price + p.travelers})
    costs = p.costs.model_copy(update={'flights': p.costs.flights + p.travelers,
        'total': p.costs.total + p.travelers, 'remaining_budget': p.costs.remaining_budget - p.travelers})
    a.result.itineraries[:] = [p.model_copy(update={'outbound_flight': outbound, 'costs': costs})]
    a.handler.return_value = extraction('regenerate_itinerary')
    fresh = say(a, cid, 'Rigenera con prezzi aggiornati')
    assert fresh.status_code == 200, fresh.text
    pending = select_first(a, cid)
    assert old['pending_booking']['confirmation_message'] != pending['pending_booking']['confirmation_message']
    assert old['pending_booking']['itinerary_id'] != pending['pending_booking']['itinerary_id']
    before = stocks(a)
    assert confirmed(a, cid, old).json()['booking'] == booking and stocks(a) == before
    assert confirmed(a, cid, pending).status_code == 200


def test_price_returning_to_original_never_revives_failed_challenge_or_old_proposals(booking_api):
    a = booking_api
    cid, booking = initial(a)
    started = start(a, booking)
    proposals = alternatives(a, cid)['planning_result']['itineraries']
    old = select_first(a, cid)
    identifier = old['pending_booking']['proposal']['outbound_flight']['flight_id']
    with SessionLocal() as session:
        flight = session.get(Flight, identifier)
        original_price = flight.price
        flight.price += Decimal('1.00')
        session.commit()
    before = stocks(a)
    failed = confirmed(a, cid, old)
    assert failed.status_code == 409 and failed.json()['booking_problem']['code'] == 'price_changed'
    saved = context(a, cid)
    assert saved['pending_booking'] is None and saved['planning_result'] is None
    assert saved['requires_regeneration'] and saved['booking'] == booking
    assert saved['modification']['modification_id'] == started['modification']['modification_id']
    with SessionLocal() as session:
        session.get(Flight, identifier).price = original_price
        session.commit()
        assert all(session.get(Itinerary, p['itinerary_id']).status != 'proposed' for p in proposals)
    # New HTTP requests/services read persisted invalidation, even after price recovery.
    for _ in range(2):
        response = confirmed(a, cid, old)
        assert response.status_code == 200 and response.json()['booking_problem']['code'] == 'confirmation_required'
        assert response.json()['booking'] == booking and response.json()['pending_booking'] is None
        assert context(a, cid)['requires_regeneration'] and stocks(a) == before
    a.handler.return_value = extraction('book', selection={'kind': 'itinerary_id',
        'value': str(old['pending_booking']['itinerary_id']), 'quote': f"itinerario {old['pending_booking']['itinerary_id']}"})
    refused = say(a, cid, f"Prenota itinerario {old['pending_booking']['itinerary_id']}")
    assert refused.status_code == 200 and refused.json()['pending_booking'] is None
    fresh = alternatives(a, cid)
    assert not {p['itinerary_id'] for p in proposals} & {p['itinerary_id'] for p in fresh['planning_result']['itineraries']}
    pending = select_first(a, cid)
    assert old['pending_booking']['confirmation_message'] != pending['pending_booking']['confirmation_message']
    assert confirmed(a, cid, old).json()['pending_booking'] == pending['pending_booking']
    assert stocks(a) == before
    assert confirmed(a, cid, pending).status_code == 200


@pytest.mark.parametrize('winner', ['selection', 'regeneration', 'cancel'])
def test_failed_stale_confirmation_never_invalidates_concurrent_winning_update(booking_api, monkeypatch, winner):
    a = booking_api
    cid, booking = initial(a)
    started = start(a, booking)
    alternatives(a, cid)
    pending = select_first(a, cid)
    with SessionLocal() as session:
        session.get(Flight, pending['pending_booking']['proposal']['outbound_flight']['flight_id']).price += Decimal('1.00')
        session.commit()
    before = stocks(a)
    entered, release = Event(), Event()
    original = BookingModificationService.confirm
    def delayed(service, *args):
        entered.set()
        assert release.wait(15)
        return original(service, *args)
    monkeypatch.setattr(BookingModificationService, 'confirm', delayed)
    a.parallel[0] = True
    with ThreadPoolExecutor(max_workers=1) as executor:
        # Another request may legitimately invoke extraction while this one waits.
        future = executor.submit(say, a, cid, pending['pending_booking']['confirmation_message'])
        assert entered.wait(15)
        try:
            if winner == 'selection':
                select_first(a, cid, position=2)
            elif winner == 'regeneration':
                a.handler.return_value = extraction('regenerate_itinerary')
                assert say(a, cid, 'Rigenera').status_code == 200
            else:
                assert cancel(a, booking, started).status_code == 200
            saved = context(a, cid)
        finally:
            release.set()
        loser = future.result(15)
    assert loser.status_code == 409 and loser.json()['detail']['code'] == 'concurrent_update'
    assert context(a, cid) == saved and stocks(a) == before


def test_invalidation_holds_cas_lock_and_blocks_stale_generation_from_overwriting_it(booking_api, monkeypatch):
    a = booking_api
    cid, booking = initial(a)
    start(a, booking)
    alternatives(a, cid)
    pending = select_first(a, cid)
    with SessionLocal() as session:
        session.get(Flight, pending['pending_booking']['proposal']['outbound_flight']['flight_id']).price += Decimal('1.00')
        session.commit()
    before = stocks(a)
    invalidating, attempted, release = Event(), Event(), Event()
    invalidate, replace = BookingModificationService._invalidate_claimed, ConversationRepository.replace_if_version
    def delayed(service, *args):
        invalidating.set()
        assert release.wait(15)
        return invalidate(service, *args)
    def observed(repository, user_id, snapshot, payload, phase):
        if snapshot.id == cid and phase == 'collecting_requirements':
            attempted.set()
        return replace(repository, user_id, snapshot, payload, phase)
    monkeypatch.setattr(BookingModificationService, '_invalidate_claimed', delayed)
    monkeypatch.setattr(ConversationRepository, 'replace_if_version', observed)
    a.parallel[0] = True
    a.handler.return_value = extraction('regenerate_itinerary')
    with ThreadPoolExecutor(max_workers=2) as executor:
        failure = executor.submit(say, a, cid, pending['pending_booking']['confirmation_message'])
        assert invalidating.wait(15)
        generation = executor.submit(say, a, cid, 'Rigenera mentre fallisce la conferma')
        try:
            assert attempted.wait(15)
        finally:
            release.set()
        rejected, stale = failure.result(15), generation.result(15)
    assert rejected.status_code == 409 and rejected.json()['booking_problem']['code'] == 'price_changed'
    assert stale.status_code == 409 and stale.json()['detail']['code'] == 'concurrent_update'
    updated = context(a, cid)
    assert updated['pending_booking'] is None and updated['planning_result'] is None and updated['requires_regeneration']
    assert updated['modification'] and updated['booking'] == booking and stocks(a) == before


def test_changes_to_all_preferences_use_existing_engine_without_altering_active_booking(booking_api, monkeypatch):
    from app.dependencies import conversations as composition
    from app.services.itinerary_service import ItineraryService
    a = booking_api
    cid, booking = initial(a)
    start(a, booking)
    before = stocks(a)
    class Planner(ItineraryService):
        def generate(self, preferences, **kwargs):
            return super().generate(preferences, now=datetime(2026, 12, 1, tzinfo=timezone.utc), **kwargs)
    monkeypatch.setattr(composition, 'ItineraryService', Planner)
    # Use an actual catalogue origin: Linate is not in the seeded catalogue.
    a.handler.return_value = extraction(country='ES', month=6, year=2027, departure_airport='BGY',
        duration_days=5, travelers=3, budget_amount='3000.00', budget_unit='total',
        activity_preferences=['nature'], text_preferences=['giardini tranquilli'])
    response = say(a, cid, 'Spagna giugno 2027, BGY, 5 giorni, 3 viaggiatori, budget totale 3000 euro, natura e giardini tranquilli')
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['preferences'] == dict(country='ES', month=6, year=2027, departure_airport='BGY',
        duration_days=5, travelers=3, budget_amount='3000.00', budget_unit='total',
        activity_preferences=['nature'], text_preferences=['giardini tranquilli'])
    assert body['booking'] == booking and body['modification'] and stocks(a) == before
    assert 'departure_airport' not in body['unresolved_fields']
    assert context(a, cid)['preferences'] == body['preferences']


@pytest.mark.parametrize('selected', [False, True])
def test_natural_language_cancels_whole_modification_and_restores_original_atomically(booking_api, selected):
    a = booking_api
    cid, booking = initial(a)
    original = context(a, cid)
    before = stocks(a)
    for message in ('Voglio mantenere la prenotazione precedente.', 'Preferisco il viaggio originale.',
                    'Annulla la modifica.', 'Ho cambiato idea, mantieni la prenotazione.'):
        started = start(a, booking)
        if selected:
            pending = change_travelers(a, cid, 3)
            identifier = pending['pending_booking']['itinerary_id']
        else:
            a.handler.return_value = extraction(country='ES', clear=['departure_airport'])
            changed = say(a, cid, "Spagna, cancella l'aeroporto precedente")
            assert changed.status_code == 200 and changed.json()['preferences'] != original['preferences']
        calls = a.handler.call_count
        response = say(a, cid, message)
        assert response.status_code == 200, response.text
        body = response.json()
        assert a.handler.call_count == calls
        assert body['state'] == 'booked' and body['modification'] is None
        assert body['pending_booking'] is None and body['planning_result'] is None
        assert body['preferences'] == original['preferences'] and body['booking'] == booking
        assert len(body['messages']) == 2 and body['messages'][0]['content'] == message
        assert 'originale mantenuta' in body['message'] and stocks(a) == before
        assert context(a, cid)['preferences'] == original['preferences']
        with SessionLocal() as session:
            record = session.get(Conversation, cid).preferences['modification_history'][-1]
            assert record['outcome'] == 'cancelled'
            assert record['modification_id'] == started['modification']['modification_id']
            assert session.get(Booking, booking['booking_id']).status == 'confirmed'
            assert session.get(Itinerary, booking['itinerary']['itinerary_id']).status == 'booked'
            if selected:
                assert session.get(Itinerary, identifier).status == 'superseded'
        # A fresh service/request cannot repeat cancellation or add another history pair.
        again = say(a, cid, message)
        assert again.status_code == 200 and again.json()['booking'] == booking and again.json()['messages'] == []
        assert stocks(a) == before


def test_ambiguous_chat_cancellation_preserves_selection_until_explicit_scope(booking_api):
    a = booking_api
    cid, booking = initial(a)
    start(a, booking)
    alternatives(a, cid)
    pending = select_first(a, cid)
    saved, before, calls = context(a, cid), stocks(a), a.handler.call_count
    for message in ('Annulla', 'Ho cambiato idea', 'Annulla la prenotazione',
                    'Non annullare la modifica', 'Preferisco il viaggio originale?',
                    'Annulla la selezione oppure la modifica'):
        response = say(a, cid, message)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body['questions'] and 'solo la selezione' in body['message']
        assert body['pending_booking'] == pending['pending_booking'] and body['modification'] == saved['modification']
        assert context(a, cid) == saved and stocks(a) == before and a.handler.call_count == calls
    # Even a model's cancel_booking intent is not authority to decide the scope.
    a.handler.return_value = extraction('cancel_booking')
    uncertain = say(a, cid, 'Lascia perdere')
    assert uncertain.status_code == 200 and uncertain.json()['questions']
    assert context(a, cid) == saved and stocks(a) == before
    calls = a.handler.call_count
    selection = say(a, cid, 'Annulla solo la selezione')
    assert selection.status_code == 200 and a.handler.call_count == calls
    assert selection.json()['pending_booking'] is None and selection.json()['modification'] is not None
    assert selection.json()['booking'] == booking and stocks(a) == before
    with SessionLocal() as session:
        assert session.get(Itinerary, pending['pending_booking']['itinerary_id']).status == 'proposed'
    assert confirmed(a, cid, pending).json()['booking_problem']['code'] == 'confirmation_required'
    assert say(a, cid, 'Annulla la modifica').json()['modification'] is None


def test_natural_language_cancellation_is_owned_and_rolls_back_if_transcript_write_fails(booking_api, monkeypatch):
    from app.repositories.message_repository import MessageRepository
    a = booking_api
    cid, booking = initial(a)
    start(a, booking)
    change_travelers(a, cid, 3)
    saved, before = context(a, cid), stocks(a)
    assert say(a, cid, 'Annulla la modifica', a.other).status_code == 404
    original = MessageRepository.append_turn
    def broken(repository, *args):
        original(repository, *args)
        repository.session.execute(text('SELECT 1 / 0'))
    monkeypatch.setattr(MessageRepository, 'append_turn', broken)
    response = say(a, cid, 'Voglio mantenere la prenotazione precedente.')
    assert response.status_code == 503 and 'SELECT' not in response.text
    assert context(a, cid) == saved and stocks(a) == before


@pytest.mark.parametrize('winner', ['selection', 'restart'])
def test_stale_natural_language_cancellation_cannot_cancel_concurrent_updates(booking_api, monkeypatch, winner):
    a = booking_api
    cid, booking = initial(a)
    started = start(a, booking)
    alternatives(a, cid)
    select_first(a, cid)
    before = stocks(a)
    entered, release = Event(), Event()
    original = BookingModificationService.cancel
    def delayed(service, *args, **kwargs):
        if kwargs.get('expected_version') is not None:
            entered.set()
            assert release.wait(15)
        return original(service, *args, **kwargs)
    monkeypatch.setattr(BookingModificationService, 'cancel', delayed)
    a.parallel[0] = True
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(say, a, cid, 'Preferisco il viaggio originale.')
        assert entered.wait(15)
        try:
            if winner == 'selection':
                select_first(a, cid, position=2)
            else:
                assert cancel(a, booking, started).status_code == 200
                start(a, booking)
            saved = context(a, cid)
        finally:
            release.set()
        rejected = future.result(15)
    assert rejected.status_code == 409 and rejected.json()['detail']['code'] == 'concurrent_update'
    assert context(a, cid) == saved and stocks(a) == before
