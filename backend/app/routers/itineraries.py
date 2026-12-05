"""Read-only itinerary generation API for local development."""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies.auth import get_current_user
from app.rag.factory import get_semantic_search
from app.schemas.itinerary import PlanningResult
from app.schemas.preferences import TravelPreferences
from app.services.itinerary_service import ItineraryService

router = APIRouter(prefix="/api/v1/itineraries", tags=["Itineraries"])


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
        return ItineraryService(db, semantic_search=get_semantic_search()).generate(preferences)
    except Exception:
        # Do not put database errors, connection URLs or exception text in the response.
        raise HTTPException(
            status_code=500,
            detail="Impossibile generare gli itinerari. Riprovare piu tardi.",
        ) from None
