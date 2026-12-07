"""Authenticated owned conversation resources; clients only supply messages."""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query, Response

from app.dependencies.auth import get_current_user
from app.dependencies.conversations import get_conversation_service
from app.models import User
from app.schemas.chat import ChatMessage, ChatResponse, ConversationCreate, ConversationDetail, ConversationPage
from app.schemas.message import MessagePage
from app.services.conversation_persistence_service import ConversationFailure, ConversationPersistenceService

router = APIRouter(prefix="/api/v1/conversations", tags=["Conversations"])
CurrentUser = Annotated[User, Depends(get_current_user)]
Service = Annotated[ConversationPersistenceService, Depends(get_conversation_service)]
ConversationId = Annotated[int, Path(ge=1, le=2_147_483_647)]


def execute(operation):
    try:
        return operation()
    except ConversationFailure as error:
        raise HTTPException(error.status, detail={"code": error.code, "message": error.message}) from None
    except Exception:
        raise HTTPException(503, detail={"code": "persistence_error", "message": "Conversazione temporaneamente non disponibile."}) from None


@router.post("", response_model=ConversationDetail, status_code=201, summary="Crea una conversazione",
    description="Crea un contesto vuoto per l'utente autenticato. Nessuna chiamata LLM; nessun user_id accettato.")
def create(user: CurrentUser, service: Service, request: Annotated[ConversationCreate, Body()] = ConversationCreate()):
    return execute(lambda: service.create(user.id))


@router.get("", response_model=ConversationPage, summary="Elenca le proprie conversazioni",
    description="Paginazione limit/offset; ordine updated_at DESC, id DESC. Nessuna conversazione di altri utenti.")
def list_conversations(user: CurrentUser, service: Service,
                       limit: Annotated[int, Query(ge=1, le=100)] = 20,
                       offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0):
    return execute(lambda: service.list(user.id, limit, offset))


@router.get("/{conversation_id}", response_model=ConversationDetail, summary="Riprendi una conversazione",
            responses={404: {"description": "Conversazione inesistente o non accessibile."}})
def detail(conversation_id: ConversationId, user: CurrentUser, service: Service):
    return execute(lambda: service.get(user.id, conversation_id))


@router.get("/{conversation_id}/messages", response_model=MessagePage, summary="Leggi lo storico della conversazione",
    description="Ultimi 50 messaggi (limit 1–100), restituiti in ordine created_at ASC, id ASC. "
        "Usare next_before_id come before_id per caricare la pagina precedente. "
        "Un cursore di un'altra conversazione o inesistente restituisce 404. Nessuna chiamata LLM.",
    responses={404: {"description": "Conversazione o cursore inesistente o non accessibile."}})
def history(conversation_id: ConversationId, user: CurrentUser, service: Service,
            limit: Annotated[int, Query(ge=1, le=100)] = 50,
            before_id: Annotated[int | None, Query(ge=1, le=2_147_483_647)] = None):
    return execute(lambda: service.history(user.id, conversation_id, limit, before_id))


@router.post("/{conversation_id}/messages", response_model=ChatResponse, summary="Invia un messaggio",
    description="Genera proposte, seleziona un itinerario e conferma prenotazioni SIMULATE nel catalogo locale. "
        "La selezione restituisce pending_booking con riepilogo e confirmation_message: copiarlo esattamente in una richiesta successiva. "
        "Un semplice si, una citazione o un ID senza codice non confermano. Nessuna riserva durante la selezione. "
        "Su 409 ricaricare il contesto: nessun retry LLM automatico. Prezzi/orari/risorse cambiati richiedono nuove proposte. "
        "Conversazioni booked restituiscono la prenotazione esistente; per un altro viaggio creare una nuova conversazione.",
    responses={404: {"description": "Conversazione inesistente o non accessibile."},
        409: {"description": "Conflitto di versione (detail) oppure proposta/prezzi/risorse cambiati (ChatResponse con booking_problem)."},
        502: {"model": ChatResponse, "description": "Risposta del provider non valida."},
        503: {"description": "Provider, generazione o persistenza non disponibili."},
        504: {"model": ChatResponse, "description": "Timeout del provider."}})
def message(conversation_id: ConversationId, request: Annotated[ChatMessage, Body(openapi_examples={
    "spagna": {"summary": "Inizio del dialogo", "value": {"message": "Vorrei andare in Spagna a giugno"}},
    "selezione": {"summary": "Selezione senza prenotazione", "value": {"message": "Vorrei prenotare il primo itinerario."}},
    "conferma": {"summary": "Copiare ID/codice da pending_booking.confirmation_message della propria selezione",
        "value": {"message": "Confermo la prenotazione dell'itinerario 102, codice a1b2c3d4e5f6."}}})],
    user: CurrentUser, service: Service, response: Response):
    outcome = execute(lambda: service.message(user.id, conversation_id, request.message))
    response.status_code = outcome.status
    return outcome.response
