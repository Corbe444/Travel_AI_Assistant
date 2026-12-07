"""Authenticated saved itinerary reads and separate read-only generation."""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException, Path, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import get_current_user
from app.rag.factory import get_semantic_search
from app.schemas.itinerary import PlanningResult
from app.schemas.preferences import TravelPreferences
from app.services.itinerary_service import ItineraryService
from app.services.detached_semantic_search import detached_search
from app.models import User
from app.schemas.persisted_itinerary import ItineraryPage, ItineraryStatus, PersistedItinerary
from app.services.itinerary_persistence_service import ItineraryPersistenceService

router = APIRouter(prefix="/api/v1/itineraries", tags=["Itineraries"])


@router.get("", response_model=ItineraryPage, summary="Elenca i propri itinerari salvati",
    description="Snapshot relazionali, ordine id DESC. Filtri opzionali per conversazione e stato; nessuna prenotazione.")
def list_saved_itineraries(user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20, offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    conversation_id: Annotated[int | None, Query(ge=1, le=2_147_483_647)] = None,
    status: Annotated[ItineraryStatus | None, Query()] = None):
    try:
        return ItineraryPersistenceService(db).list(user.id, limit, offset, conversation_id, status)
    except Exception:
        raise HTTPException(503, detail="Itinerari temporaneamente non disponibili.") from None
    finally:
        db.rollback()


@router.get("/{itinerary_id}", response_model=PersistedItinerary, summary="Recupera un itinerario salvato",
    description="Prezzi unitari snapshot e totali storici dalle tabelle relazionali. Descrizioni e orari dal catalogo corrente. "
        "Una proposta non riserva disponibilita.", responses={404: {"description": "Itinerario inesistente o non accessibile."}})
def saved_itinerary(itinerary_id: Annotated[int, Path(ge=1, le=2_147_483_647)],
    user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    try:
        result = ItineraryPersistenceService(db).get(user.id, itinerary_id)
        if result is None:
            raise HTTPException(404, detail="Itinerario non trovato.")
        return result
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, detail="Itinerario temporaneamente non disponibile.") from None
    finally:
        db.rollback()


@router.post(
    "/generate",
    response_model=PlanningResult,
    status_code=200,
    summary="Genera itinerari personalizzati",
    dependencies=[Depends(get_current_user)],
    description=(
        "Genera fino a tre proposte dal catalogo sintetico, senza salvare itinerari "
        "o modificare le disponibilita. Se non esistono proposte, restituisce HTTP 200 "
        "con itineraries vuoto e cause strutturate in issues. "
        "L'istante corrente viene determinato dal server. "
        "Richiede un access token Bearer ottenuto tramite login."
    ),
    responses={401: {"description": "Bearer Token assente o non valido."},
               503: {"description": "Autenticazione non disponibile."},
               500: {"description": "Errore interno; dettagli tecnici non esposti."}},
)
def generate_itineraries(
    preferences: Annotated[TravelPreferences, Body(openapi_examples={
        "italia": {
            "summary": "Quattro giorni in Italia per due persone",
            "value": {
                "country": "IT", "month": 3, "year": 2027,
                "departure_airport": "MXP", "duration_days": 4,
                "travelers": 2, "total_budget": "1000.00",
                "activity_preferences": ["culture", "food"],
            },
        },
    })],
    db: Annotated[Session, Depends(get_db)],
) -> PlanningResult:
    try:
        return ItineraryService(db, semantic_search=detached_search(db, get_semantic_search())).generate(preferences)
    except Exception:
        # Do not put database errors, connection URLs or exception text in the response.
        raise HTTPException(
            status_code=500,
            detail="Impossibile generare gli itinerari. Riprovare piu tardi.",
        ) from None
