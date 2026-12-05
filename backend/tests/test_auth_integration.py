"""Existing PostgreSQL users table; savepoint rollback and owned race-row cleanup.

No schema/catalogue changes. PostgreSQL sequences naturally advance on inserts,
including rolled-back ones; existing users and catalogue rows remain unchanged.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import logging
from threading import Barrier
from uuid import uuid4

from fastapi.testclient import TestClient
import jwt
import pytest
from sqlalchemy import delete, event, select, text
from sqlalchemy.orm import Session

from app.core.security import JWTService, verify_password
from app.database import get_db
from app.dependencies.auth import get_settings
from app.main import app
from app.models import User
from app.repositories.user_repository import UserRepository
from app.routers import itineraries
from app.schemas.auth import RegisterRequest
from app.schemas.itinerary import PlanningResult
from app.services.auth_service import AuthService, EmailAlreadyRegistered
from app.services.itinerary_service import ItineraryService
from auth_helpers import PASSWORD, PUBLIC_FIELDS, config
from test_itineraries_endpoint import REQUEST

pytestmark = pytest.mark.integration
BASE = "/api/v1/auth"


def fingerprint(connection):
    digest = hashlib.sha256()
    for row in connection.execute(select(User.__table__).order_by(User.id)):
        digest.update(repr(tuple(row)).encode())
    return digest.hexdigest()


@pytest.fixture
def auth_api():
    from app.database import engine

    settings = config()
    previous = app.dependency_overrides.copy()
    with engine.connect() as connection:
        transaction = connection.begin()
        before = fingerprint(connection)
        try:
            # AuthService.commit() releases only the savepoint in these tests.
            with Session(bind=connection, autoflush=False, expire_on_commit=False,
                         join_transaction_mode="create_savepoint") as session:
                app.dependency_overrides[get_db] = lambda: session
                app.dependency_overrides[get_settings] = lambda: settings
                with TestClient(app) as client:
                    yield client, session, settings
        finally:
            app.dependency_overrides.clear()
            app.dependency_overrides.update(previous)
            transaction.rollback()
        assert fingerprint(connection) == before


def registration():
    return {"name": "Utente sintetico autenticazione", "email": f"auth-{uuid4().hex}@example.com", "password": PASSWORD}


def register_and_login(client):
    request = registration()
    registered = client.post(BASE + "/register", json=request)
    assert registered.status_code == 201
    logged = client.post(BASE + "/login", json={"email": request["email"], "password": PASSWORD})
    assert logged.status_code == 200
    return request, registered.json(), logged.json()


def test_registration_login_and_me_with_real_argon2id_and_postgres(auth_api, caplog):
    client, session, settings = auth_api
    request = registration()
    # Even explicitly enabled SQL diagnostics must not print credential values.
    caplog.set_level(logging.INFO, logger="sqlalchemy.engine.Engine")
    registered = client.post(BASE + "/register", json=request | {"email": request["email"].upper()})
    assert registered.status_code == 201 and set(registered.json()) == PUBLIC_FIELDS
    account = session.get(User, registered.json()["id"])
    assert account.email == request["email"] and account.password_hash.startswith("$argon2id$")
    assert account.password_hash != PASSWORD and verify_password(PASSWORD, account.password_hash)
    assert account.created_at.tzinfo is not None
    logged = client.post(BASE + "/login", json={"email": " " + request["email"].upper() + " ", "password": PASSWORD})
    assert logged.status_code == 200 and logged.json()["expires_in"] == 3600
    token = logged.json()["access_token"]
    assert JWTService(settings.jwt_secret_key).decode_access_token(token) == account.id
    profile = client.get(BASE + "/me", headers={"Authorization": "Bearer " + token})
    assert profile.status_code == 200 and profile.json() == registered.json()
    assert set(profile.json()) == PUBLIC_FIELDS
    assert PASSWORD not in caplog.text and account.password_hash not in caplog.text and token not in caplog.text
    assert account.password_hash not in registered.text + logged.text + profile.text


def test_duplicate_email_case_variants_and_wrong_login_are_generic(auth_api):
    client, _, _ = auth_api
    request, _, _ = register_and_login(client)
    assert client.post(BASE + "/register", json=request | {"email": request["email"].upper()}).status_code == 409
    wrong = client.post(BASE + "/login", json={"email": request["email"], "password": PASSWORD + "wrong"})
    unknown = client.post(BASE + "/login", json={"email": f"missing-{uuid4().hex}@example.com", "password": PASSWORD})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "Credenziali non valide."}
    assert wrong.headers["www-authenticate"] == unknown.headers["www-authenticate"] == "Bearer"


def test_legacy_mixed_case_email_is_found_without_rewriting_existing_rows(auth_api):
    client, session, _ = auth_api
    request = registration()
    from app.core.security import hash_password

    account = User(name=request["name"], email=request["email"].upper(), password_hash=hash_password(PASSWORD))
    session.add(account)
    session.flush()
    assert client.post(BASE + "/register", json=request).status_code == 409
    assert client.post(BASE + "/login", json={"email": request["email"], "password": PASSWORD}).status_code == 200
    assert account.email == request["email"].upper()


def test_valid_token_for_nonexistent_user_is_rejected_by_postgres_lookup(auth_api):
    client, session, settings = auth_api
    assert session.get(User, 2_147_483_647) is None
    token = JWTService(settings.jwt_secret_key).create_access_token(2_147_483_647)
    response = client.get(BASE + "/me", headers={"Authorization": "Bearer " + token})
    assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"


def test_authenticated_generation_still_obeys_existing_planner_constraints(auth_api, monkeypatch):
    client, session, _ = auth_api
    _, _, logged = register_and_login(client)

    class FixedClock(ItineraryService):
        def generate(self, preferences):
            return super().generate(preferences, now=datetime(2026, 12, 1, tzinfo=timezone.utc))

    monkeypatch.setattr(itineraries, "ItineraryService", FixedClock)
    monkeypatch.setattr(itineraries, "get_semantic_search", lambda: None)
    statements = []

    def observe(connection, cursor, statement, parameters, context, executemany):
        assert statement.lstrip().upper().startswith("SELECT")
        statements.append(statement)

    connection = session.connection()
    event.listen(connection, "before_cursor_execute", observe)
    try:
        response = client.post("/api/v1/itineraries/generate", json=REQUEST,
                               headers={"Authorization": "Bearer " + logged["access_token"]})
    finally:
        event.remove(connection, "before_cursor_execute", observe)
    assert response.status_code == 200
    result = PlanningResult.model_validate(response.json())
    assert len(result.itineraries) == 3 and len(statements) <= 9  # User lookup + original eight planner reads.
    assert all(len(trip.days) == 4 and len(trip.hotel.nights) == 3 and trip.costs.total <= trip.total_budget
               for trip in result.itineraries)
    assert not session.new and not session.dirty and not session.deleted


def test_expired_token_for_real_user_is_rejected(auth_api):
    client, _, settings = auth_api
    _, account, logged = register_and_login(client)
    original = jwt.decode(logged["access_token"], settings.jwt_secret_key.get_secret_value(),
                          algorithms=["HS256"], audience="travel-ai-assistant-api")
    token = jwt.encode(original | {"iat": 1, "exp": 2}, settings.jwt_secret_key.get_secret_value(), algorithm="HS256")
    response = client.get(BASE + "/me", headers={"Authorization": "Bearer " + token})
    assert response.status_code == 401 and str(account["email"]) not in response.text


def test_real_concurrent_registrations_one_success_one_conflict_and_no_remaining_test_user():
    from app.database import SessionLocal, engine

    request = RegisterRequest(**registration())
    barrier = Barrier(2)
    with engine.connect() as connection:
        before = fingerprint(connection)
    # Both pre-checks see absence before either insert. PostgreSQL must arbitrate.
    class RacingRepository(UserRepository):
        def get_by_email(self, email):
            value = super().get_by_email(email)
            assert value is None
            barrier.wait(timeout=10)
            return value

    def attempt():
        with SessionLocal() as session:
            session.execute(text("SET LOCAL lock_timeout = '10s'"))
            service = AuthService(session)
            service.users = RacingRepository(session)
            try:
                account = service.register(request)
                return 201, account.id
            except EmailAlreadyRegistered:
                # The failed transaction must have been rolled back and reusable.
                assert session.scalar(select(User.id).where(User.email == request.email)) is not None
                return 409, None

    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: attempt(), range(2)))
        assert sorted(status for status, _ in results) == [201, 409]
        with SessionLocal() as session:
            assert len(session.scalars(select(User).where(User.email == request.email)).all()) == 1
    finally:
        # Only the cryptographically unique test-owned email can be removed.
        # This real race needs one committed winner; cleanup is unconditional.
        with SessionLocal() as session:
            session.execute(delete(User).where(User.email == request.email))
            session.commit()
    with engine.connect() as connection:
        assert fingerprint(connection) == before
