"""HTTP authentication boundaries with real JWTs and isolated persistence mocks."""

from types import SimpleNamespace
from unittest.mock import Mock

from fastapi.testclient import TestClient
from pydantic import SecretStr
import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.core.security import JWTService
from app.database import get_db
from app.dependencies.auth import get_settings
from app.main import app
from app.routers import auth, itineraries
from app.schemas.auth import PublicUser, TokenResponse
from app.schemas.itinerary import PlanningResult
from app.services.auth_service import EmailAlreadyRegistered, InvalidCredentials
from auth_helpers import PASSWORD, PUBLIC_FIELDS, config, user
from test_itineraries_endpoint import REQUEST

BASE = "/api/v1/auth"
GENERATE = "/api/v1/itineraries/generate"
REGISTER = {"name": "Utente Test", "email": "utente@example.com", "password": PASSWORD}


@pytest.fixture
def api(monkeypatch):
    settings = config()
    tokens = JWTService(settings.jwt_secret_key)
    account = user()
    session = Mock()
    session.get.side_effect = lambda model, identifier: account if identifier == account.id else None
    service = Mock()
    service.register.return_value = PublicUser.model_validate(account)
    service.login.return_value = TokenResponse(access_token=tokens.create_access_token(account.id), expires_in=3600)
    monkeypatch.setattr(auth, "AuthService", Mock(return_value=service))
    planner = Mock()
    planner.generate.return_value = PlanningResult()
    factory = Mock(return_value=planner)
    monkeypatch.setattr(itineraries, "ItineraryService", factory)
    monkeypatch.setattr(itineraries, "get_semantic_search", lambda: None)
    previous = app.dependency_overrides.copy()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_db] = lambda: session
    try:
        with TestClient(app) as client:
            yield SimpleNamespace(client=client, settings=settings, tokens=tokens, session=session, service=service,
                                  planner=planner, factory=factory, account=account)
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)


def headers(api, identifier=17):
    return {"Authorization": "Bearer " + api.tokens.create_access_token(identifier)}


def test_registration_public_response_and_status(api):
    response = api.client.post(BASE + "/register", json=REGISTER)
    assert response.status_code == 201 and set(response.json()) == PUBLIC_FIELDS
    assert PASSWORD not in response.text and "private-hash" not in response.text


def test_duplicate_registration_is_409(api):
    api.service.register.side_effect = EmailAlreadyRegistered()
    assert api.client.post(BASE + "/register", json=REGISTER).status_code == 409


def test_login_response_has_only_token_fields(api):
    response = api.client.post(BASE + "/login", json={"email": REGISTER["email"], "password": PASSWORD})
    assert response.status_code == 200 and set(response.json()) == {"access_token", "token_type", "expires_in"}
    assert response.json()["token_type"] == "bearer" and response.json()["expires_in"] == 3600
    assert api.tokens.decode_access_token(response.json()["access_token"]) == api.account.id


def test_login_error_is_generic_401_with_bearer_challenge(api):
    api.service.login.side_effect = InvalidCredentials()
    response = api.client.post(BASE + "/login", json={"email": REGISTER["email"], "password": PASSWORD})
    assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"
    assert response.json() == {"detail": "Credenziali non valide."}


@pytest.mark.parametrize("path", [BASE + "/me", GENERATE])
@pytest.mark.parametrize("authorization", [None, "Basic abc", "Bearer", "Bearer broken.token"])
def test_protected_routes_reject_missing_or_invalid_tokens(api, path, authorization):
    kwargs = {"headers": {"Authorization": authorization}} if authorization else {}
    response = (api.client.post(path, json=REQUEST, **kwargs) if path == GENERATE else api.client.get(path, **kwargs))
    assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"
    api.planner.generate.assert_not_called()
    api.session.get.assert_not_called()


def test_current_user_and_generate_accept_a_real_valid_token(api):
    response = api.client.get(BASE + "/me", headers=headers(api))
    assert response.status_code == 200 and set(response.json()) == PUBLIC_FIELDS
    assert response.json()["id"] == api.account.id and "private-hash" not in response.text
    generated = api.client.post(GENERATE, json=REQUEST, headers=headers(api))
    assert generated.status_code == 200 and generated.json()["itineraries"] == []
    api.factory.assert_called_once_with(api.session, semantic_search=None)
    api.planner.generate.assert_called_once()


def test_deleted_or_unknown_user_is_unauthorized(api):
    response = api.client.get(BASE + "/me", headers=headers(api, 999))
    assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"
    assert "999" not in response.text


@pytest.mark.parametrize("secret", [None, SecretStr(""), SecretStr("short"), SecretStr("change_me" * 10)])
def test_missing_or_invalid_configuration_fails_closed_but_health_and_registration_remain_public(api, secret):
    api.settings.jwt_secret_key = secret
    login = api.client.post(BASE + "/login", json={"email": REGISTER["email"], "password": PASSWORD})
    profile = api.client.get(BASE + "/me", headers=headers(api))
    generated = api.client.post(GENERATE, json=REQUEST, headers=headers(api))
    assert login.status_code == profile.status_code == generated.status_code == 503
    assert api.client.get(BASE + "/me").status_code == 401
    assert api.client.get("/health").status_code == 200
    assert api.client.post(BASE + "/register", json=REGISTER).status_code == 201
    api.service.login.assert_not_called()
    api.session.get.assert_not_called()
    api.planner.generate.assert_not_called()


@pytest.mark.parametrize("field,value", [("name", " "), ("name", 12), ("email", "bad-address"),
    ("password", "TOPSECRET"), ("password", "TOPSECRET" * 20), ("password_hash", "PRIVATE_HASH")])
def test_validation_never_echoes_sensitive_input(api, field, value):
    response = api.client.post(BASE + "/register", json=REGISTER | {field: value})
    assert response.status_code == 422
    assert PASSWORD not in response.text and "TOPSECRET" not in response.text and "PRIVATE_HASH" not in response.text
    assert all(set(error) == {"loc", "msg", "type"} for error in response.json()["detail"])
    api.service.register.assert_not_called()


def test_malformed_json_does_not_echo_password_body(api):
    response = api.client.post(BASE + "/login", content='{"password":"PRIVATE_PASSWORD",',
                               headers={"Content-Type": "application/json"})
    assert response.status_code == 422 and "PRIVATE_PASSWORD" not in response.text
    api.service.login.assert_not_called()


@pytest.mark.parametrize("path", ["register", "login", "me"])
def test_internal_errors_never_expose_credentials_or_sql(api, path, caplog):
    secret = "PRIVATE_AUTH_DB_PASSWORD"
    if path == "me":
        api.session.get.side_effect = SQLAlchemyError(secret)
        response = api.client.get(BASE + "/me", headers=headers(api))
    else:
        getattr(api.service, path).side_effect = RuntimeError(secret)
        response = api.client.post(BASE + "/" + path, json=REGISTER if path == "register" else {
            "email": REGISTER["email"], "password": PASSWORD})
    assert response.status_code == 503 and secret not in response.text + caplog.text


def test_swagger_bearer_security_and_public_operations(api):
    schema = api.client.get("/openapi.json").json()
    security = schema["components"]["securitySchemes"]["BearerAuth"]
    assert security["type"] == "http" and security["scheme"] == "bearer"
    for path, verb in [(BASE + "/me", "get"), (GENERATE, "post")]:
        assert schema["paths"][path][verb]["security"] == [{"BearerAuth": []}]
    for path, verb in [(BASE + "/register", "post"), (BASE + "/login", "post"), ("/health", "get")]:
        assert not schema["paths"][path][verb].get("security")
    public = schema["components"]["schemas"]["PublicUser"]["properties"]
    assert set(public) == PUBLIC_FIELDS
    password = schema["components"]["schemas"]["RegisterRequest"]["properties"]["password"]
    assert password["writeOnly"] and password["minLength"] == 12 and password["maxLength"] == 128
    assert api.client.get("/docs").status_code == 200
