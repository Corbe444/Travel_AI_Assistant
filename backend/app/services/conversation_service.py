"""Stateless orchestration: the caller owns conversation state and DB lifetime."""

from datetime import date

from app.llm.client import PreferenceProvider, ProviderError
from app.schemas.conversation import (
    ConversationResponse, ConversationState, ExtractionContext, PreferenceExtraction,
)
from app.schemas.itinerary import PlanningResult
from app.schemas.preferences import ACTIVITY_CATEGORIES
from app.services.itinerary_service import ItineraryService
from app.services.preference_service import FIELD_QUESTIONS, PreferenceService

ERROR_MESSAGES = {
    "not_configured": "Il servizio conversazionale non e configurato. Puoi usare la generazione deterministica.",
    "timeout": "Il servizio di comprensione non ha risposto in tempo. Riprova.",
    "rate_limit": "Il servizio di comprensione e temporaneamente occupato. Riprova piu tardi.",
    "provider_error": "Il servizio di comprensione non e disponibile. Riprova piu tardi.",
    "invalid_response": "Non riesco a interpretare il messaggio in modo affidabile. Puoi riformularlo?",
}
ISSUE_MESSAGES = {
    "unknown_country": "La nazione non e presente nel catalogo.",
    "unknown_airport": "L'aeroporto non e presente nel catalogo.",
    "invalid_categories": "Alcune categorie non hanno risorse nel catalogo.",
    "timezone_unavailable": "Manca il fuso orario necessario nel catalogo.",
    "no_destinations": "Non ci sono destinazioni compatibili nel catalogo.",
    "flights_unavailable": "Non ci sono voli compatibili con le preferenze.",
    "hotels_unavailable": "Non ci sono alberghi disponibili per tutto il soggiorno.",
    "activities_unavailable": "Non ci sono attivita compatibili per tutti i giorni.",
    "budget_insufficient": "Il budget non copre un itinerario completo compatibile.",
    "search_limit_reached": "La ricerca ha raggiunto il limite; non e provata l'assenza di alternative.",
}


class ConversationService:
    def __init__(self, provider: PreferenceProvider, itinerary_service: ItineraryService, *, presenter=None):
        self.provider = provider
        self.itineraries = itinerary_service
        self.preferences = PreferenceService()
        self.presenter = presenter

    def respond(self, message: str, state: ConversationState | None = None, *, today: date | None = None):
        state = (state or ConversationState()).model_copy(deep=True)
        if not isinstance(message, str) or not message.strip() or len(message) > 8000:
            return ConversationResponse(state=state, error="invalid_message",
                                        message="Invia un messaggio tra 1 e 8000 caratteri.")
        context = ExtractionContext(
            # Do not present an assumption as an explicitly collected unit.
            preferences=state.preferences.model_copy(deep=True, update={"budget_unit": None}
                if state.budget_unit_inferred else {}), previous_question=state.previous_question,
            current_date=today or date.today(), supported_categories=sorted(ACTIVITY_CATEGORIES),
            unresolved_fields=state.unresolved_fields,
            activity_preferences_known=state.activity_preferences_known,
        )
        try:
            raw = self.provider.extract(message, context)
            # Revalidate mocks/custom providers too, without trusting constructed instances.
            extraction = PreferenceExtraction.model_validate(dict(raw), strict=True)
        except ProviderError as error:
            return ConversationResponse(state=state, error=error.code, message=ERROR_MESSAGES[error.code])
        except Exception:
            return ConversationResponse(state=state, error="invalid_response",
                                        message=ERROR_MESSAGES["invalid_response"])

        if extraction.intent in {"book", "cancel_booking"}:
            return ConversationResponse(state=state, booking_requested=extraction.intent == "book",
                booking_selection=extraction.selection, cancel_booking=extraction.intent == "cancel_booking",
                message="La CLI senza persistenza non puo effettuare prenotazioni; nessuna operazione eseguita. "
                        "La Chat API richiede selezione e successiva conferma esplicita.")
        if extraction.intent == "off_topic":
            return ConversationResponse(state=state, message="Posso aiutarti a definire preferenze e generare "
                                        "itinerari dal catalogo sintetico.")
        if extraction.intent == "information":
            return ConversationResponse(state=state, message="Genero fino a tre proposte dal catalogo sintetico "
                                        "con voli, albergo e attivita. La Chat API supporta prenotazioni simulate con conferma esplicita. "
                                        "Servono nazione, mese e anno, aeroporto, durata, viaggiatori, budget e unita.")

        state, notices = self.preferences.apply(state, extraction, context.current_date, message=message)
        travel, missing = self.preferences.to_travel_preferences(state)
        if missing:
            questions = [FIELD_QUESTIONS[field] for field in missing]
            # Keep the previous cache for an unchanged request after clarification,
            # but never return proposals while current requirements are incomplete.
            state = state.model_copy(update={"previous_question": " ".join(questions)})
            return ConversationResponse(state=state, questions=questions, missing_fields=missing,
                                        message=" ".join(notices + questions))

        semantic_text = sorted(set(state.preferences.text_preferences))
        reused = (state.last_result is not None and travel == state.last_planned_preferences
                  and semantic_text == state.last_text_preferences
                  and extraction.intent != "regenerate_itinerary"
                  and not extraction.force_regeneration)
        if reused:
            result = state.last_result
        else:
            # Drop stale proposals before any possibly failing new search.
            state = state.model_copy(update={"last_result": None, "last_planned_preferences": None,
                                             "previous_question": None, "last_presentation": None,
                                             "last_presentation_fallback": False})
            try:
                result = (self.itineraries.generate(travel, text_preferences=tuple(semantic_text))
                          if semantic_text else self.itineraries.generate(travel))
                result = PlanningResult.model_validate_json(result.model_dump_json())
            except Exception:
                return ConversationResponse(state=state, error="planning_error",
                                            message="Non riesco a generare le proposte. Riprova piu tardi.")
        presentation = state.last_presentation if reused else None
        presentation_fallback = state.last_presentation_fallback if reused else False
        if reused and self.presenter is not None and result.itineraries and presentation is None:
            presentation_fallback = True
        if not reused and self.presenter is not None:
            presentation, presentation_fallback = self.presenter.render(result)
        state = state.model_copy(update={"previous_question": None, "last_planned_preferences": travel,
                                         "last_result": result, "last_text_preferences": semantic_text,
                                         "last_presentation": presentation,
                                         "last_presentation_fallback": presentation_fallback})
        if result.itineraries:
            text = f"Ho trovato {len(result.itineraries)} proposte dal catalogo sintetico entro il budget."
        else:
            text = "Nessun itinerario trovato. I vincoli restano invariati."
        reasons = list(dict.fromkeys(ISSUE_MESSAGES[issue.code] for issue in result.issues))
        if result.diagnostics.semantic_status == "fallback":
            reasons.append("Ricerca semantica non disponibile: uso il ranking deterministico basato sulle categorie.")
        if presentation_fallback:
            reasons.append("Presentazione LLM non disponibile: uso il riepilogo deterministico.")
        return ConversationResponse(state=state, planning_result=result, reused_result=reused,
                                    presentation_fallback=presentation_fallback,
                                    message=" ".join(notices + [text] + reasons + ([presentation] if presentation else [])))
