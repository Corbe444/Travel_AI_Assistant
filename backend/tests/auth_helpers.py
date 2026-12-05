"""Ephemeral authentication fixtures, never application credentials."""

from datetime import datetime, timezone
import secrets
from types import SimpleNamespace

from pydantic import SecretStr

PASSWORD = "Password-test-locale-2026!"
PUBLIC_FIELDS = {"id", "name", "email", "created_at"}


def config(**changes):
    values = dict(jwt_secret_key=SecretStr(secrets.token_urlsafe(32)), jwt_access_token_expire_minutes=60)
    return SimpleNamespace(**(values | changes))


def user(**changes):
    values = dict(id=17, name="Utente Test", email="utente@example.com", password_hash="private-hash",
                  created_at=datetime(2026, 12, 5, tzinfo=timezone.utc))
    return SimpleNamespace(**(values | changes))
