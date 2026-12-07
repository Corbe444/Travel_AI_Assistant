"""Persisted public transcript, real PostgreSQL transactions and mocked Groq."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier, Event
from time import monotonic, sleep

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import SessionLocal, engine
from app.main import app
from app.models import Conversation, Message
from app.llm.client import ProviderError
from app.repositories.message_repository import MessageRepository
from app.repositories.conversation_repository import ConversationRepository
from app.services.conversation_persistence_service import ConversationPersistenceService
from app.services.booking_service import BookingService
from test_bookings_api import booking_api, confirmed, generated, select_first, stocks
from test_conversation_service import extraction
from test_conversations_api import BASE, api, create, say

pytestmark = pytest.mark.integration


def history(a, cid, query="", headers=None):
    return a.client.get(f"{BASE}/{cid}/messages{query}", headers=headers or a.headers)


def test_public_turns_are_persistent_and_existing_endpoints_remain_compatible(api):
    cid = create(api)["id"]
    assert history(api, cid).json() == {"items": [], "limit": 50, "next_before_id": None}
    api.handler.side_effect = [extraction(country="IT"), extraction("information")]
    expected = []
    for message in ("Vorrei visitare l'Italia", "Quali dati ti servono?"):
        response = say(api, cid, message)
        assert response.status_code == 200, response.text
        body = response.json()
        pair = body["messages"]
        assert [m["role"] for m in pair] == ["user", "assistant"]
        assert [m["content"] for m in pair] == [message, body["message"]]
        assert all(m["conversation_id"] == cid and datetime.fromisoformat(m["created_at"].replace("Z", "+00:00")).tzinfo for m in pair)
        assert all(set(m) == {"id", "conversation_id", "role", "content", "created_at"} for m in pair)
        expected += pair
    assert history(api, cid).json()["items"] == expected
    assert api.client.get(f"{BASE}/{cid}", headers=api.headers).json()["preferences"]["country"] == "IT"
    api.assert_released()  # No history read transaction leaked into the provider.


def test_history_survives_new_service_client_and_connection_pool(api):
    cid = create(api)["id"]
    result = say(api, cid, "Un viaggio in Italia").json()
    # Independent engine/session: no service or frontend cache can supply rows.
    restarted = create_engine(engine.url, hide_parameters=True)
    try:
        with Session(restarted) as session:
            assert MessageRepository(session).page(cid).model_dump(mode="json")["items"] == result["messages"]
        with TestClient(app) as new_client:
            assert new_client.get(f"{BASE}/{cid}/messages", headers=api.headers).json()["items"] == result["messages"]
    finally:
        restarted.dispose()


def test_cursor_pagination_is_chronological_stable_on_ties_and_new_turns(api):
    cid = create(api)["id"]
    pairs = [say(api, cid, f"Messaggio {i}").json()["messages"] for i in range(3)]
    identifiers = [m["id"] for pair in pairs for m in pair]
    with SessionLocal() as session:
        session.execute(update(Message).where(Message.conversation_id == cid).values(
            created_at=datetime(2026, 12, 1, tzinfo=timezone.utc)))
        session.commit()
    latest = history(api, cid, "?limit=3").json()
    assert [m["id"] for m in latest["items"]] == identifiers[3:]
    assert latest["next_before_id"] == identifiers[3]
    say(api, cid, "Nuovo turno durante la paginazione")
    older = history(api, cid, f"?limit=3&before_id={latest['next_before_id']}").json()
    assert [m["id"] for m in older["items"]] == identifiers[:3]
    assert older["next_before_id"] is None
    empty = history(api, cid, f"?before_id={identifiers[0]}").json()
    assert empty["items"] == [] and empty["next_before_id"] is None
    # Ordering uses the timestamp first, even for explicitly nonmonotone IDs.
    with SessionLocal() as session:
        session.execute(update(Message).where(Message.id == identifiers[0]).values(
            created_at=datetime(2027, 1, 1, tzinfo=timezone.utc)))
        session.commit()
    assert history(api, cid, "?limit=1").json()["items"][0]["id"] == identifiers[0]


@pytest.mark.parametrize("future_previous", [False, True])
def test_turn_timestamps_follow_conversation_lock_order_not_transaction_start(api, future_previous):
    cid = create(api)["id"]
    with SessionLocal() as session:
        uid = session.get(Conversation, cid).user_id
    started, acquire, written, finish = (Event() for _ in range(4))
    early = {}

    def older_transaction():
        with SessionLocal() as session:
            early["start"], early["pid"] = session.execute(select(func.now(), func.pg_backend_pid())).one()
            started.set()
            assert acquire.wait(timeout=10)
            ConversationRepository(session).lock_owned(uid, cid)
            rows = MessageRepository(session).append_turn(cid, "Turno secondo", "Risposta seconda")
            written.set()
            assert finish.wait(timeout=10)
            session.commit()
            return rows

    with ThreadPoolExecutor(max_workers=1) as pool:
        worker = pool.submit(older_transaction)
        try:
            assert started.wait(timeout=10)
            with SessionLocal() as later:
                later_start = later.scalar(select(func.now()))
                assert later_start > early["start"]
                ConversationRepository(later).lock_owned(uid, cid)
                first = MessageRepository(later).append_turn(cid, "Turno primo", "Risposta prima")
                if future_previous:
                    # A forward stored timestamp also exercises the guard for
                    # a backwards wall clock: clock_timestamp() alone is insufficient.
                    later.execute(update(Message).where(Message.conversation_id == cid).values(
                        created_at=later_start + timedelta(days=1)))
                acquire.set()
                # Prove the older transaction really waits on the newer one's
                # row lock; no sleeps are used to choose the winning writer.
                deadline = monotonic() + 5
                with engine.connect() as observer:
                    while True:
                        waiting = observer.scalar(text(
                            "SELECT wait_event_type = 'Lock' FROM pg_stat_activity WHERE pid = :pid"),
                            {"pid": early["pid"]})
                        observer.rollback()  # Refresh the statistics snapshot.
                        if waiting:
                            break
                        assert monotonic() < deadline, "Older transaction did not wait for the conversation lock"
                        sleep(0.01)
                later.commit()
            assert written.wait(timeout=10)
            # The second pair is uncommitted: capture a real cursor on the first.
            first_page = history(api, cid, "?limit=1").json()
            assert first_page["items"][0]["id"] == first[-1].id
            finish.set()
            second = worker.result(timeout=10)
        finally:
            acquire.set()
            finish.set()

    all_messages = history(api, cid).json()["items"]
    assert [m["content"] for m in all_messages] == [
        "Turno primo", "Risposta prima", "Turno secondo", "Risposta seconda"]
    first_timestamp = datetime.fromisoformat(first_page["items"][0]["created_at"].replace("Z", "+00:00"))
    assert second[0].created_at > first_timestamp
    assert second[0].created_at == second[1].created_at
    latest = history(api, cid, "?limit=2").json()
    assert [m["id"] for m in latest["items"]] == [m.id for m in second]
    older = history(api, cid, f"?limit=2&before_id={latest['next_before_id']}").json()
    assert [m["id"] for m in older["items"]] == [m.id for m in first]
    assert older["next_before_id"] is None
    unchanged = history(api, cid, f"?before_id={first_page['next_before_id']}").json()
    # Later committed turns cannot slip behind a cursor captured before commit.
    assert [m["id"] for m in unchanged["items"]] == [first[0].id]
    assert unchanged["next_before_id"] is None


def test_authentication_ownership_cursor_isolation_and_query_validation(api):
    mine, foreign = create(api)["id"], create(api, api.other)["id"]
    foreign_id = say(api, foreign, headers=api.other).json()["messages"][0]["id"]
    assert api.client.get(f"{BASE}/{mine}/messages").status_code == 401
    responses = [history(api, identifier) for identifier in (foreign, 2_147_483_647)]
    assert [r.status_code for r in responses] == [404, 404]
    assert responses[0].json() == responses[1].json()
    invalid_cursors = [history(api, mine, f"?before_id={i}") for i in (foreign_id, 2_147_483_647)]
    assert [r.status_code for r in invalid_cursors] == [404, 404]
    assert invalid_cursors[0].json() == invalid_cursors[1].json()
    for query in ("limit=0", "limit=101", "before_id=0", "before_id=-1", "before_id=text"):
        assert history(api, mine, "?" + query).status_code == 422


@pytest.mark.parametrize("changes", [{"role": "system"}, {"role": ""}, {"role": None},
    {"content": ""}, {"content": " \t\r\n"}, {"content": None}, {"conversation_id": None}, {"conversation_id": 2_147_483_647}])
def test_database_constraints_reject_invalid_transcript_rows(api, changes):
    cid = create(api)["id"]
    with SessionLocal() as session:
        with pytest.raises(IntegrityError):
            session.add(Message(**({"conversation_id": cid, "role": "user", "content": "Testo valido"} | changes)))
            session.flush()
        session.rollback()
        assert session.scalar(select(func.count()).select_from(Message).where(Message.conversation_id == cid)) == 0


def test_legacy_empty_or_corrupt_state_does_not_invent_or_block_existing_history(api):
    cid = create(api)["id"]
    with SessionLocal() as session:
        session.execute(update(Conversation).where(Conversation.id == cid).values(preferences={}))
        session.commit()
    assert history(api, cid).json()["items"] == []
    public = say(api, cid, "Ciao").json()["messages"]
    with SessionLocal() as session:
        session.execute(update(Conversation).where(Conversation.id == cid).values(preferences={"schema_version": 999}))
        session.commit()
    assert history(api, cid).json()["items"] == public


def fail_after_record(monkeypatch):
    original = ConversationPersistenceService._record
    def fail(service, *args):
        original(service, *args)
        service.session.execute(text("SELECT 1 / 0"))
    monkeypatch.setattr(ConversationPersistenceService, "_record", fail)


def test_failed_message_insert_rolls_back_state_and_official_proposals(api, monkeypatch):
    from test_conversation_service import COMPLETE
    initial = create(api)
    api.handler.return_value = extraction(**COMPLETE)
    fail_after_record(monkeypatch)
    response = say(api, initial["id"], "Requisiti completi")
    assert response.status_code == 503 and "SELECT" not in response.text
    assert api.client.get(f"{BASE}/{initial['id']}", headers=api.headers).json() == initial
    assert history(api, initial["id"]).json()["items"] == []


def test_provider_errors_and_invalid_inputs_never_add_incomplete_turns(api):
    cid = create(api)["id"]
    expected = say(api, cid, "Ciao").json()["messages"]
    api.handler.return_value = ProviderError("timeout")
    assert say(api, cid, "Riprova").status_code == 504
    assert say(api, cid, " ").status_code == 422
    assert history(api, cid).json()["items"] == expected


def test_concurrent_turns_only_persist_the_winner(api):
    cid = create(api)["id"]
    barrier = Barrier(2, action=api.assert_released)
    api.parallel[0] = True
    def extract(message, context):
        barrier.wait(timeout=10)
        return extraction(country="IT" if message == "Italia" else "ES")
    api.handler.side_effect = extract
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda msg: say(api, cid, msg), ("Italia", "Spagna")))
    assert sorted(r.status_code for r in responses) == [200, 409]
    winner = next(r.json() for r in responses if r.status_code == 200)
    assert history(api, cid).json()["items"] == winner["messages"]


def test_selection_clarification_cancellation_confirmation_and_replay(booking_api):
    a = booking_api
    cid, first = generated(a)
    selected = select_first(a, cid)
    clarification = say(a, cid, "confermo").json()
    assert clarification["booking_problem"]["code"] == "confirmation_required"
    assert clarification["messages"][-1]["content"] == clarification["message"]
    cancelled = say(a, cid, "Annulla la selezione").json()
    assert cancelled["pending_booking"] is None and "annullata" in cancelled["messages"][-1]["content"]
    selected_again = select_first(a, cid)
    response = confirmed(a, cid, selected_again)
    assert response.status_code == 200
    final = response.json()
    expected = [m for turn in (first, selected, clarification, cancelled, selected_again, final) for m in turn["messages"]]
    assert history(a, cid).json()["items"] == expected
    after = stocks(a)
    replay = confirmed(a, cid, selected_again)
    assert replay.status_code == 200 and replay.json()["messages"] == []
    assert history(a, cid).json()["items"] == expected and stocks(a) == after
    # Booked conversations stay read-only, including their transcript.
    assert say(a, cid, "Un altro viaggio").json()["messages"] == []
    assert history(a, cid).json()["items"] == expected


def test_history_failure_rolls_back_booking_and_availability(booking_api, monkeypatch):
    a = booking_api
    cid, _ = generated(a)
    selected = select_first(a, cid)
    before = stocks(a)
    transcript = history(a, cid).json()
    fail_after_record(monkeypatch)
    assert confirmed(a, cid, selected).status_code == 503
    assert stocks(a) == before
    assert history(a, cid).json() == transcript
    resumed = a.client.get(f"{BASE}/{cid}", headers=a.headers).json()
    assert resumed["state"] == "booking_in_progress" and resumed["booking"] is None
    assert resumed["pending_booking"] == selected["pending_booking"]


def test_concurrent_idempotent_confirmations_have_exactly_one_persisted_pair(booking_api, monkeypatch):
    a = booking_api
    cid, _ = generated(a)
    selected = select_first(a, cid)
    original = BookingService.confirm
    barrier = Barrier(2, action=a.assert_released)
    a.parallel[0] = True
    def concurrent(service, *args):
        barrier.wait(timeout=10)
        return original(service, *args)
    monkeypatch.setattr(BookingService, "confirm", concurrent)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: confirmed(a, cid, selected), range(2)))
    assert [r.status_code for r in responses] == [200, 200]
    assert sorted(len(r.json()["messages"]) for r in responses) == [0, 2]
    messages = history(a, cid).json()["items"]
    assert len(messages) == 6 and len({m["id"] for m in messages}) == 6
    assert messages[-2]["content"] == selected["pending_booking"]["confirmation_message"]


def test_generation_information_modification_and_regeneration_record_only_public_responses(api):
    from test_conversation_service import COMPLETE
    cid = create(api)["id"]
    api.handler.side_effect = [extraction(**COMPLETE), extraction("information"),
        extraction("modify_preferences", travelers=3), extraction("regenerate_itinerary")]
    turns = [say(api, cid, message).json() for message in
        ("Requisiti completi", "Quanto costa?", "Ora siamo tre", "Rigenera gli itinerari")]
    assert all(len(turn["messages"]) == 2 for turn in turns)
    assert turns[1]["planning_result"] is None
    assert {p["itinerary_id"] for p in turns[0]["planning_result"]["itineraries"]}.isdisjoint(
        p["itinerary_id"] for p in turns[-1]["planning_result"]["itineraries"])
    assert history(api, cid).json()["items"] == [m for turn in turns for m in turn["messages"]]
    assert [turn["messages"][-1]["content"] for turn in turns] == [turn["message"] for turn in turns]


def test_commit_failure_removes_both_messages_and_conversation_change(api, monkeypatch):
    from sqlalchemy.exc import SQLAlchemyError
    initial = create(api)
    original = ConversationPersistenceService._record
    def record(service, *args):
        original(service, *args)
        def fail():
            raise SQLAlchemyError("PRIVATE_COMMIT_DETAIL")
        monkeypatch.setattr(service.session, "commit", fail)
    monkeypatch.setattr(ConversationPersistenceService, "_record", record)
    api.handler.return_value = extraction(country="ES")
    response = say(api, initial["id"])
    assert response.status_code == 503 and "PRIVATE" not in response.text
    assert history(api, initial["id"]).json()["items"] == []
    assert api.client.get(f"{BASE}/{initial['id']}", headers=api.headers).json() == initial


def test_migration_preserves_populated_legacy_tables_and_creates_empty_history(api):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect
    from app.database import Base
    initial = create(api)
    # DDL runs in an externally owned transaction: rollback restores the exact
    # starting schema/data, even if an assertion fails. Never touches development.
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            config = Config("alembic.ini")
            config.attributes["connection"] = connection
            names = sorted(set(Base.metadata.tables) - {"messages"})
            def fingerprints():
                return {name: tuple(connection.execute(text(
                    'SELECT count(*), md5(coalesce(jsonb_agg(to_jsonb(t) ORDER BY id)::text,\'[]\')) FROM "'
                    + name + '" t')).one()) for name in names}
            before = fingerprints()
            assert before["conversations"][0] > 0
            command.downgrade(config, "d90dd8a15d6a")
            assert not inspect(connection).has_table("messages")
            command.upgrade(config, "head")
            assert fingerprints() == before
            assert connection.scalar(select(func.count()).select_from(Message)) == 0
            assert connection.execute(select(Conversation.preferences).where(Conversation.id == initial["id"])).scalar_one()
            inspector = inspect(connection)
            assert {c["name"] for c in inspector.get_check_constraints("messages")} == {"ck_messages_role", "ck_messages_content_nonblank"}
            assert inspector.get_indexes("messages")[0]["column_names"] == ["conversation_id", "created_at", "id"]
            assert inspector.get_foreign_keys("messages")[0]["options"]["ondelete"] == "CASCADE"
        finally:
            transaction.rollback()
