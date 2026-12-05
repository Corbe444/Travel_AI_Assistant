"""HTTP Bearer authentication, reusable independently of any protected router."""

from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import Settings, settings
from app.core.security import InvalidAccessToken, JWTService, SecurityConfigurationError
from app.database import get_db
from app.models import User
from app.repositories.user_repository import UserRepository

bearer = HTTPBearer(auto_error=False, scheme_name="BearerAuth", description="Access token ottenuto da /api/v1/auth/login")


def get_settings() -> Settings:
    return settings


def unauthorized() -> HTTPException:
    return HTTPException(status_code=401, detail="Autenticazione non valida.", headers={"WWW-Authenticate": "Bearer"})


def get_jwt_service(config: Annotated[Settings, Depends(get_settings)]) -> JWTService:
    try:
        return JWTService(config.jwt_secret_key, config.jwt_access_token_expire_minutes)
    except SecurityConfigurationError:
        raise HTTPException(status_code=503, detail="Servizio di autenticazione non disponibile.") from None


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    db: Annotated[Session, Depends(get_db)],
    config: Annotated[Settings, Depends(get_settings)],
) -> User:
    if credentials is None:
        raise unauthorized()
    tokens = get_jwt_service(config)
    try:
        user_id = tokens.decode_access_token(credentials.credentials)
    except InvalidAccessToken:
        raise unauthorized() from None
    try:
        user = UserRepository(db).get_by_id(user_id)
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Servizio di autenticazione non disponibile.") from None
    if user is None:
        raise unauthorized()
    return user
