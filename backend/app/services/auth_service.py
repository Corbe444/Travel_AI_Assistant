"""Registration transactions and generic credential checks; no HTTP concerns."""

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.security import JWTService, hash_password, verify_password
from app.repositories.user_repository import UserRepository
from app.schemas.auth import LoginRequest, PublicUser, RegisterRequest, TokenResponse


class EmailAlreadyRegistered(Exception):
    pass


class InvalidCredentials(Exception):
    pass


class AuthStorageError(Exception):
    pass


class AuthService:
    def __init__(self, session: Session):
        self.session = session
        self.users = UserRepository(session)

    def register(self, request: RegisterRequest) -> PublicUser:
        try:
            if self.users.get_by_email(request.email) is not None:
                raise EmailAlreadyRegistered()
            user = self.users.add(request.name, request.email, hash_password(request.password.get_secret_value()))
            public = PublicUser.model_validate(user)
            self.session.commit()
            return public
        except IntegrityError as error:
            self.session.rollback()
            original = error.orig
            if (getattr(original, "sqlstate", None) == "23505"
                    and getattr(getattr(original, "diag", None), "constraint_name", None) == "users_email_key"):
                raise EmailAlreadyRegistered() from None
            raise AuthStorageError() from None
        except SQLAlchemyError:
            self.session.rollback()
            raise AuthStorageError() from None

    def login(self, request: LoginRequest, tokens: JWTService) -> TokenResponse:
        try:
            user = self.users.get_by_email(request.email)
        except SQLAlchemyError:
            self.session.rollback()
            raise AuthStorageError() from None
        valid = verify_password(request.password.get_secret_value(), user.password_hash if user else None)
        if user is None or not valid:
            raise InvalidCredentials()
        return TokenResponse(access_token=tokens.create_access_token(user.id), expires_in=tokens.expires_in)
