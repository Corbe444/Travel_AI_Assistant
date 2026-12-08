"""JWT-protected reads and modification lifecycle; confirmation stays in chat."""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import get_current_user
from app.models import User
from app.schemas.booking import BookingDetail, BookingPage
from app.services.booking_service import BookingService
from app.dependencies.conversations import get_conversation_service
from app.schemas.booking import StartModification, CancelModification
from app.schemas.chat import ConversationDetail
from app.services.conversation_persistence_service import ConversationPersistenceService
from app.routers.conversations import execute

router = APIRouter(prefix="/api/v1/bookings", tags=["Bookings"])
CurrentUser = Annotated[User, Depends(get_current_user)]
Database = Annotated[Session, Depends(get_db)]
Service = Annotated[ConversationPersistenceService, Depends(get_conversation_service)]
BookingId = Annotated[int, Path(ge=1, le=2_147_483_647)]


@router.post("/{booking_id}/modification", response_model=ConversationDetail,
    summary="Avvia o riprendi la modifica di una prenotazione simulata",
    description="Il viaggio originale resta valido. expected_itinerary_id protegge da prenotazioni cambiate. "
        "Preferenze e conferma passano dalla Chat API. Non disponibile dopo la partenza.",
    responses={404: {"description": "Prenotazione non accessibile."}, 409: {"description": "Prenotazione cambiata o viaggio iniziato."}})
def start_modification(booking_id: BookingId, request: Annotated[StartModification, Body()], user: CurrentUser, service: Service):
    return execute(lambda: service.modify_booking(user.id, booking_id, expected_itinerary_id=request.expected_itinerary_id))


@router.post("/{booking_id}/modification/cancel", response_model=ConversationDetail,
    summary="Annulla solo la procedura di modifica",
    description="Ripristina preferenze e stato originali; conserva prenotazione e storico. "
        "modification_id deve corrispondere alla procedura corrente. Non cancella la prenotazione.",
    responses={404: {"description": "Prenotazione non accessibile."}, 409: {"description": "Procedura cambiata."}})
def cancel_modification(booking_id: BookingId, request: Annotated[CancelModification, Body()], user: CurrentUser, service: Service):
    return execute(lambda: service.modify_booking(user.id, booking_id, modification_id=request.modification_id))


@router.get("", response_model=BookingPage, summary="Elenca le proprie prenotazioni simulate",
    description="Solo prenotazioni dell'utente; ordine created_at DESC, id DESC; prezzi confermati snapshot.")
def list_bookings(user: CurrentUser, db: Database,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0):
    try:
        return BookingService(db).list(user.id, limit, offset)
    except Exception:
        raise HTTPException(503, detail="Prenotazioni temporaneamente non disponibili.") from None
    finally:
        db.rollback()


@router.get("/{booking_id}", response_model=BookingDetail, summary="Recupera una prenotazione simulata",
    description="Prezzi confermati dagli snapshot; descrizioni e orari dal catalogo corrente. Nessun fornitore reale coinvolto.",
    responses={404: {"description": "Prenotazione inesistente o non accessibile."}})
def booking_detail(booking_id: Annotated[int, Path(ge=1, le=2_147_483_647)], user: CurrentUser, db: Database):
    try:
        result = BookingService(db).get(user.id, booking_id)
        if result is None:
            raise HTTPException(404, detail="Prenotazione non trovata.")
        return result
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, detail="Prenotazione temporaneamente non disponibile.") from None
    finally:
        db.rollback()
