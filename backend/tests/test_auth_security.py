from datetime import datetime, timezone
import secrets
from unittest.mock import Mock

import jwt
import pytest
from pydantic import SecretStr, ValidationError

from app.core import security
from app.core.security import (
    InvalidAccessToken, JWTService, JWT_AUDIENCE, JWT_ISSUER, REQUIRED_CLAIMS,
    SecurityConfigurationError, hash_password, verify_password,
)
from app.schemas.auth import LoginRequest, RegisterRequest
from auth_helpers import PASSWORD


@pytest.fixture
def tokens():
    return JWTService(SecretStr(secrets.token_urlsafe(48)))


def claims(**changes):
    now = int(datetime.now(timezone.utc).timestamp())
    return dict(sub="17", iat=now, exp=now + 3600, iss=JWT_ISSUER, aud=JWT_AUDIENCE) | changes


def signed(tokens, payload, algorithm="HS256"):
    return jwt.encode(payload, tokens._secret.get_secret_value(), algorithm=algorithm)


def test_argon2id_salted_hash_and_password_verification():
    first, second = hash_password(PASSWORD), hash_password(PASSWORD)
    assert first.startswith("$argon2id$") and second.startswith("$argon2id$")
    assert first != second and PASSWORD not in first and len(first) <= 255
    assert verify_password(PASSWORD, first)
    assert not verify_password(PASSWORD + "x", first)
    assert not verify_password(PASSWORD, None)
    assert not verify_password(PASSWORD, "corrupt-stored-hash")


def test_unknown_user_verifies_a_real_dummy_hash(monkeypatch):
    verifier = Mock(return_value=False)
    monkeypatch.setattr(security._password_hash, "verify", verifier)
    assert not verify_password(PASSWORD, None)
    verifier.assert_called_once_with(PASSWORD, security._dummy_password_hash)
    assert security._dummy_password_hash.startswith("$argon2id$")


def test_jwt_round_trip_and_minimal_claims(tokens):
    token = tokens.create_access_token(17)
    assert tokens.decode_access_token(token) == 17
    raw = jwt.decode(token, tokens._secret.get_secret_value(), algorithms=["HS256"], audience=JWT_AUDIENCE)
    assert set(raw) == set(REQUIRED_CLAIMS) and raw["sub"] == "17"
    assert raw["iss"] == JWT_ISSUER and raw["exp"] - raw["iat"] == tokens.expires_in == 3600
    assert jwt.get_unverified_header(token)["alg"] == "HS256"
    assert PASSWORD not in token


@pytest.mark.parametrize("missing", REQUIRED_CLAIMS)
def test_missing_required_claims_are_rejected(tokens, missing):
    payload = claims()
    payload.pop(missing)
    with pytest.raises(InvalidAccessToken):
        tokens.decode_access_token(signed(tokens, payload))


@pytest.mark.parametrize("changes", [
    {"exp": 1}, {"iat": 4_000_000_000, "exp": 4_000_003_600},
    {"iat": "1"}, {"exp": "4000000000"}, {"iat": True}, {"iat": -1},
    {"iss": "other-app"}, {"aud": "other-api"}, {"aud": [JWT_AUDIENCE]},
    {"sub": 17}, {"sub": "0"}, {"sub": "-1"}, {"sub": "0017"},
    {"sub": "2147483648"}, {"sub": "9" * 100}, {"sub": "alice@example.com"},
])
def test_invalid_claims_and_dates_are_rejected(tokens, changes):
    with pytest.raises(InvalidAccessToken):
        tokens.decode_access_token(signed(tokens, claims(**changes)))


@pytest.mark.parametrize("kind", ["tampered", "wrong-key", "wrong-algorithm", "unsigned", "malformed", "oversized"])
def test_untrusted_tokens_are_rejected(tokens, kind):
    if kind == "tampered":
        head, body, signature = tokens.create_access_token(17).split(".")
        token = f"{head}.{body}.{'A' if signature[0] != 'A' else 'B'}{signature[1:]}"
    elif kind == "wrong-key":
        token = jwt.encode(claims(), secrets.token_urlsafe(32), algorithm="HS256")
    elif kind == "wrong-algorithm":
        token = signed(tokens, claims(), algorithm="HS384")
    elif kind == "unsigned":
        token = jwt.encode(claims(), key=None, algorithm="none")
    else:
        token = "bad.token" if kind == "malformed" else "x" * 8193
    with pytest.raises(InvalidAccessToken):
        tokens.decode_access_token(token)


@pytest.mark.parametrize("key", [None, "not-a-SecretStr", SecretStr(""), SecretStr("short"),
    SecretStr("x" * 64), SecretStr("replace_me_with_a_real_secret_key_of_32_bytes"),
    SecretStr(" " + secrets.token_urlsafe(32))])
def test_missing_or_weak_secret_is_rejected(key):
    with pytest.raises(SecurityConfigurationError):
        JWTService(key)


@pytest.mark.parametrize("minutes", [0, -1, 1441, "60", True])
def test_invalid_token_lifetime_is_rejected(minutes):
    with pytest.raises(SecurityConfigurationError):
        JWTService(SecretStr(secrets.token_urlsafe(32)), minutes)


@pytest.mark.parametrize("password", ["x" * 11, "x" * 129])
def test_registration_password_limits(password):
    with pytest.raises(ValidationError):
        RegisterRequest(name="Nome", email="nome@example.com", password=password)


@pytest.mark.parametrize("password", ["x" * 12, "x" * 128])
def test_registration_password_boundaries_and_masking(password):
    request = RegisterRequest(name="  Marco   Rossi  ", email=" MARCO@EXAMPLE.COM ", password=password)
    assert request.name == "Marco Rossi" and request.email == "marco@example.com"
    assert request.password.get_secret_value() == password and password not in repr(request)
    assert password not in request.model_dump_json()


@pytest.mark.parametrize("field,value", [("name", " "), ("name", "x" * 256), ("name", 42),
    ("name", "Marco\nRossi"), ("email", "not-an-email"), ("email", "a@"), ("email", 42)])
def test_invalid_registration_data(field, value):
    with pytest.raises(ValidationError):
        RegisterRequest(**({"name": "Nome", "email": "nome@example.com", "password": PASSWORD} | {field: value}))


def test_password_whitespace_is_not_normalized():
    raw = "  password-con-spazi  "
    request = LoginRequest(email="nome@example.com", password=raw)
    assert request.password.get_secret_value() == raw
