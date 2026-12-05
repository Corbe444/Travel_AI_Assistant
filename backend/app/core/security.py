"""Argon2id passwords and narrowly scoped HS256 access tokens; no I/O or logging."""

from datetime import datetime, timezone
import re
import secrets

import jwt
from pwdlib import PasswordHash
from pwdlib.exceptions import PwdlibError
from pwdlib.hashers.argon2 import Argon2Hasher
from pydantic import SecretStr

JWT_ALGORITHM = "HS256"
JWT_ISSUER = "travel-ai-assistant"
JWT_AUDIENCE = "travel-ai-assistant-api"
REQUIRED_CLAIMS = ["sub", "iat", "exp", "iss", "aud"]
MAX_USER_ID = 2_147_483_647  # Existing PostgreSQL INTEGER primary key.
_password_hash = PasswordHash((Argon2Hasher(),))  # Argon2id, random salt per hash.
# Generated once per process, not a credential and not a predictable login value.
_dummy_password_hash = _password_hash.hash(secrets.token_urlsafe(32))


class SecurityConfigurationError(Exception):
    pass


class InvalidAccessToken(Exception):
    pass


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    candidate = password_hash or _dummy_password_hash
    try:
        valid = _password_hash.verify(password, candidate)
    except (PwdlibError, ValueError, TypeError):
        # Corrupt/unsupported stored hashes must not leak errors or skip the work.
        _password_hash.verify(password, _dummy_password_hash)
        return False
    return bool(password_hash) and valid


class JWTService:
    def __init__(self, secret_key: SecretStr | None, expire_minutes: int = 60):
        if not isinstance(secret_key, SecretStr):
            raise SecurityConfigurationError()
        key = secret_key.get_secret_value()
        if (len(key.encode("utf-8")) < 32 or key != key.strip() or len(set(key)) < 8
                or any(marker in key.casefold() for marker in ("change_me", "replace_me", "your_secret", "<", ">"))
                or type(expire_minutes) is not int or not 1 <= expire_minutes <= 1440):
            raise SecurityConfigurationError()
        self._secret = secret_key
        self.expires_in = expire_minutes * 60

    def create_access_token(self, user_id: int) -> str:
        if type(user_id) is not int or not 1 <= user_id <= MAX_USER_ID:
            raise ValueError("Invalid user identifier")
        issued = int(datetime.now(timezone.utc).timestamp())
        return jwt.encode({"sub": str(user_id), "iat": issued, "exp": issued + self.expires_in,
                           "iss": JWT_ISSUER, "aud": JWT_AUDIENCE},
                          self._secret.get_secret_value(), algorithm=JWT_ALGORITHM)

    def decode_access_token(self, token: str) -> int:
        try:
            if not isinstance(token, str) or not token or len(token) > 8192:
                raise InvalidAccessToken()
            claims = jwt.decode(token, self._secret.get_secret_value(), algorithms=[JWT_ALGORITHM],
                issuer=JWT_ISSUER, audience=JWT_AUDIENCE,
                options={"require": REQUIRED_CLAIMS, "strict_aud": True})
            subject = claims["sub"]
            if (not isinstance(subject, str) or re.fullmatch(r"[1-9][0-9]{0,9}", subject) is None
                    or not 1 <= int(subject) <= MAX_USER_ID
                    or type(claims["iat"]) is not int or type(claims["exp"]) is not int
                    or claims["iat"] < 0 or claims["exp"] <= claims["iat"]):
                raise InvalidAccessToken()
            return int(subject)
        except (jwt.PyJWTError, ValueError, TypeError, KeyError):
            raise InvalidAccessToken() from None
