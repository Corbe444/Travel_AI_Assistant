from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.core.security import JWTService
from app.schemas.auth import LoginRequest, RegisterRequest
from app.services import auth_service
from app.services.auth_service import AuthService, AuthStorageError, EmailAlreadyRegistered, InvalidCredentials
from auth_helpers import PASSWORD, config, user


@pytest.fixture
def service():
    instance = AuthService(Mock())
    instance.users = Mock()
    instance.users.get_by_email.return_value = None
    instance.users.add.return_value = user()
    return instance


def request():
    return RegisterRequest(name="Utente Test", email="UTENTE@EXAMPLE.COM", password=PASSWORD)


def test_registration_never_sends_plain_password_to_repository(service, monkeypatch):
    hasher = Mock(return_value="$argon2id$test-hash")
    monkeypatch.setattr(auth_service, "hash_password", hasher)
    public = service.register(request())
    service.users.get_by_email.assert_called_once_with("utente@example.com")
    service.users.add.assert_called_once_with("Utente Test", "utente@example.com", "$argon2id$test-hash")
    service.session.commit.assert_called_once()
    hasher.assert_called_once_with(PASSWORD)
    assert "password" not in public.model_dump() and "password_hash" not in public.model_dump()


def test_duplicate_is_rejected_without_hash_or_insert(service, monkeypatch):
    service.users.get_by_email.return_value = user()
    hasher = Mock()
    monkeypatch.setattr(auth_service, "hash_password", hasher)
    with pytest.raises(EmailAlreadyRegistered):
        service.register(request())
    hasher.assert_not_called()
    service.users.add.assert_not_called()
    service.session.commit.assert_not_called()


@pytest.mark.parametrize("constraint,expected", [("users_email_key", EmailAlreadyRegistered),
                                               ("another_unique_constraint", AuthStorageError)])
def test_integrity_errors_rollback_and_only_email_conflicts_become_duplicates(service, constraint, expected):
    original = Exception("PRIVATE_DB_DETAIL")
    original.sqlstate = "23505"
    original.diag = SimpleNamespace(constraint_name=constraint)
    service.users.add.side_effect = IntegrityError("private query", {}, original)
    with pytest.raises(expected):
        service.register(request())
    service.session.rollback.assert_called_once()
    service.session.commit.assert_not_called()


@pytest.mark.parametrize("stage", ["lookup", "commit"])
def test_database_failures_are_safe_and_rollback(service, stage):
    (service.users.get_by_email if stage == "lookup" else service.session.commit).side_effect = SQLAlchemyError("PRIVATE")
    with pytest.raises(AuthStorageError) as error:
        service.register(request())
    service.session.rollback.assert_called_once()
    assert "PRIVATE" not in str(error.value)


@pytest.mark.parametrize("exists", [False, True])
def test_wrong_login_is_generic_and_runs_verifier_for_unknown_users(service, exists, monkeypatch):
    account = user() if exists else None
    service.users.get_by_email.return_value = account
    verifier = Mock(return_value=False)
    monkeypatch.setattr(auth_service, "verify_password", verifier)
    settings = config()
    tokens = JWTService(settings.jwt_secret_key)
    with pytest.raises(InvalidCredentials):
        service.login(LoginRequest(email="utente@example.com", password=PASSWORD), tokens)
    verifier.assert_called_once_with(PASSWORD, account.password_hash if account else None)
    service.session.commit.assert_not_called()
