"""Pure lifecycle contracts and net resource accounting; no DB or provider."""

from collections import Counter
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as N
from unittest.mock import Mock

import pytest

from app.repositories.booking_repository import BookingRepository
from app.schemas.booking import BookingReceipt
from app.schemas.chat import BookingModification, deserialize_document, serialize_state
from app.schemas.conversation import ConversationState
from app.schemas.persisted_itinerary import PersistedItinerary
from app.services.booking_modification_service import BookingModificationService, modification_intent
from app.services.booking_service import BookingConflict, exact_confirmation, make_pending
from test_booking_service import proposals


@pytest.mark.parametrize('message,expected', [
    ('Voglio mantenere la prenotazione precedente.', 'cancel_modification'),
    ('Preferisco il viaggio originale.', 'cancel_modification'),
    ('Annulla la modifica.', 'cancel_modification'),
    ('Ho cambiato idea, mantieni la prenotazione.', 'cancel_modification'),
    ('Per favore, annulla la procedura di modifica!', 'cancel_modification'),
    ('Annulla l’intera modifica', 'cancel_modification'),
    ('Annulla la selezione', 'cancel_selection'),
    ('Annulla solo la selezione dell’itinerario.', 'cancel_selection'),
    ('Solo la selezione', 'cancel_selection'),
    ('Annulla', 'clarify'),
    ('No', 'clarify'),
    ('Ho cambiato idea', 'clarify'),
    ('Annulla la prenotazione', 'clarify'),
    ('Non annullare la modifica', 'clarify'),
    ('Non voglio mantenere la prenotazione precedente', 'clarify'),
    ('Preferisco il viaggio originale?', 'clarify'),
    ('Se dico "Annulla la modifica", cosa succede?', 'clarify'),
    ('"Annulla la modifica"', 'clarify'),
    ('Annulla la selezione oppure la modifica', 'clarify'),
    ('Ho cambiato idea, mantieni la prenotazione ma cambia le date', 'clarify'),
    ('Preferisco un hotel con piscina', None),
    ('Ho cambiato idea, preferisco la Spagna', None),
    ('Rimuovi la preferenza sui musei', None),
])
def test_modification_language_requires_unambiguous_whole_message_evidence(message, expected):
    assert modification_intent(message) == expected


def modification():
    p = proposals()[0]
    original = PersistedItinerary.model_validate(p.model_dump() | dict(itinerary_id=101,
        conversation_id=1, status='booked', total_price=p.costs.total))
    return BookingModification(modification_id='aabbcc112233', booking_id=88, original_itinerary=original,
        original_state=ConversationState(), original_receipt=BookingReceipt(booking_id=88, itinerary_id=101,
            confirmation_message='Original confirmation'))


def test_additive_jsonb_roundtrip_preserves_original_snapshot_and_preferences_without_touching_legacy():
    change = modification()
    encoded = serialize_state(ConversationState(), modification=change, booking_receipt=change.original_receipt)
    decoded = deserialize_document(encoded)
    assert decoded.modification == change and decoded.booking_receipt == change.original_receipt
    assert 'modification' not in serialize_state(ConversationState())
    assert deserialize_document(serialize_state(ConversationState())).modification is None


def test_challenge_binds_original_booking_original_itinerary_new_itinerary_and_operation():
    change = modification()
    pending = make_pending(proposals()[0], modification=change)
    for token in ('88', '101', '102', change.modification_id, pending.confirmation_code):
        assert token in pending.confirmation_message
    other = make_pending(proposals()[0], modification=change.model_copy(update={'modification_id': '112233aabbcc'}))
    assert not exact_confirmation(other.confirmation_message, pending.confirmation_message)
    assert not exact_confirmation('Confermo', pending.confirmation_message)


@pytest.mark.parametrize('message', ['Confermo', 'quoted', 'wrong_operation'])
def test_service_rejects_nonmatching_or_rebound_challenge_before_cas(message):
    change = modification()
    pending = make_pending(proposals()[0], modification=change)
    document = deserialize_document(serialize_state(ConversationState(), pending_booking=pending, modification=change))
    phrase = pending.confirmation_message
    if message == 'quoted':
        phrase = '"' + phrase + '"'
    elif message == 'wrong_operation':
        document.modification = change.model_copy(update={'modification_id': '112233aabbcc'})
    else:
        phrase = message
    service = BookingModificationService(Mock())
    service.conversations = Mock()
    with pytest.raises(BookingConflict):
        service.confirm(7, N(state='booking_in_progress'), document, phrase)
    service.conversations.replace_if_version.assert_not_called()


def test_net_delta_updates_shared_resources_once_and_handles_release_and_acquisition():
    session = Mock()
    repository = BookingRepository(session)
    previous = (Counter({1: 2, 2: 2}), Counter({3: 1}), Counter({4: 2}))
    requested = (Counter({1: 3, 5: 3}), Counter({3: 1}), Counter({6: 3}))
    resources = ({1: N(available_seats=5), 2: N(available_seats=5), 5: N(available_seats=5)},
        {3: N(available_rooms=0)}, {4: N(available_slots=0), 6: N(available_slots=3)})
    repository.apply_delta(previous, requested, resources)
    assert [resources[0][i].available_seats for i in (1, 2, 5)] == [4, 7, 2]
    assert resources[1][3].available_rooms == 0
    assert resources[2][4].available_slots == 2 and resources[2][6].available_slots == 0
    session.flush.assert_called_once()
    session.commit.assert_not_called()


@pytest.mark.parametrize('offset,expected', [(-1, False), (0, True), (1, True)])
def test_started_check_uses_departure_instant_and_conservative_original_snapshot(offset, expected):
    departure = datetime(2027, 3, 1, tzinfo=timezone.utc)
    service = BookingModificationService(Mock(), clock=lambda: departure + timedelta(seconds=offset))
    service.itineraries = Mock()
    service.itineraries.detail.return_value = N(outbound_flight=N(departure_at=departure + timedelta(days=1)))
    assert service._started(object(), N(outbound_flight=N(departure_at=departure))) is expected
