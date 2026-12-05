"""Public JSON registration/login and authenticated public profile."""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.security import JWTService
from app.database import get_db
from app.dependencies.auth import get_current_user, get_jwt_service
from app.models import User
from app.schemas.auth import LoginRequest, PublicUser, RegisterRequest, TokenResponse
from app.services.auth_service import AuthService, EmailAlreadyRegistered, InvalidCredentials

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication"])
UNAVAILABLE = "Servizio di autenticazione non disponibile."


@router.post("/register", response_model=PublicUser, status_code=201,
    summary="Registra un utente", description="Password di 12-128 caratteri, salvata esclusivamente come hash Argon2id.",
    responses={409: {"description": "Email gia registrata."}, 503: {"description": UNAVAILABLE}})
def register(
    request: Annotated[RegisterRequest, Body(openapi_examples={"utente": {"value": {
        "name": "Mario Rossi", "email": "mario@example.com", "password": "Esempio-solo-docs-2026"}}})],
    db: Annotated[Session, Depends(get_db)],
) -> PublicUser:
    try:
        return AuthService(db).register(request)
    except EmailAlreadyRegistered:
        raise HTTPException(status_code=409, detail="Email gia registrata.") from None
    except Exception:
        raise HTTPException(status_code=503, detail=UNAVAILABLE) from None


@router.post("/login", response_model=TokenResponse, summary="Ottieni un access token",
    description="Credenziali JSON; token Bearer HS256. Nessun refresh token.",
    responses={401: {"description": "Credenziali non valide."}, 503: {"description": UNAVAILABLE}})
def login(
    request: LoginRequest,
    tokens: Annotated[JWTService, Depends(get_jwt_service)],
    db: Annotated[Session, Depends(get_db)],
) -> TokenResponse:
    try:
        return AuthService(db).login(request, tokens)
    except InvalidCredentials:
        raise HTTPException(status_code=401, detail="Credenziali non valide.", headers={"WWW-Authenticate": "Bearer"}) from None
    except Exception:
        raise HTTPException(status_code=503, detail=UNAVAILABLE) from None


@router.get("/me", response_model=PublicUser, summary="Profilo dell'utente autenticato",
            responses={401: {"description": "Bearer Token assente o non valido."}, 503: {"description": UNAVAILABLE}})
def me(user: Annotated[User, Depends(get_current_user)]) -> PublicUser:
    return PublicUser.model_validate(user)
