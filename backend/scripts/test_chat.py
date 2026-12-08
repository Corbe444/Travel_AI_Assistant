r"""Manual Groq chat; run from backend with the root virtual environment.

    ..\.venv\Scripts\python.exe -m scripts.test_chat

Requires the existing PostgreSQL configuration and a locally configured
GROQ_API_KEY. Running this script sends user messages to the real provider.
Importing it never opens a database connection or calls Groq.
"""

import logging


def display_response(response, preference_service):
    print(f"\nAssistente: {response.message}")
    print("\nPreferenze raccolte:")
    print(response.state.preferences.model_dump_json(indent=2, exclude_none=True))
    _, missing = preference_service.to_travel_preferences(response.state)
    print("Informazioni mancanti o da chiarire: " + (", ".join(missing) or "nessuna"))
    prefs = response.state.preferences
    unit = {"per_person": "per persona", "total": "complessivo"}.get(prefs.budget_unit, "da chiarire")
    original = f"EUR {prefs.budget_amount:.2f}" if prefs.budget_amount is not None else "da comunicare"
    print(f"Budget originale: {original} | Unita: {unit}")
    # Show arithmetic even when another field is missing; mark it provisional
    # while the amount, unit or traveler count is still unresolved.
    total = prefs.budget_amount
    if prefs.budget_unit is None or total is None:
        total = None
    elif prefs.budget_unit == "per_person":
        total = total * prefs.travelers if prefs.travelers is not None else None
    if total is None:
        print("Budget complessivo calcolato: da chiarire")
    else:
        pending = set(response.state.unresolved_fields) & {"budget_amount", "budget_unit", "travelers"}
        print(f"Budget complessivo calcolato: EUR {total:.2f}" + (" (da confermare)" if pending else ""))

    result = response.planning_result
    if result is not None:
        print("\nItinerari (catalogo sintetico):")
        print("Esito: cache riutilizzata." if response.reused_result else "Esito: nuova generazione.")
        if not result.itineraries:
            print("  Nessun itinerario disponibile con i vincoli attuali.")
        for index, trip in enumerate(result.itineraries, start=1):
            print(
                f"\n  {index}. {trip.destination.name} ({trip.destination.country}) | "
                f"{trip.start_date.isoformat()} -> {trip.end_date.isoformat()} | "
                f"Costo totale: EUR {trip.costs.total:.2f}"
            )
            print(f"     Voli: EUR {trip.costs.flights:.2f} | Albergo: EUR {trip.costs.hotels:.2f} | "
                  f"Attivita: EUR {trip.costs.activities:.2f} | Residuo: EUR {trip.costs.remaining_budget:.2f}")
            for day in trip.days:
                activity = day.activity
                print(f"     {day.date.isoformat()} | {activity.name} [{activity.category}] | "
                      f"{activity.start_at.strftime('%H:%M %z')} - {activity.end_at.strftime('%H:%M %z')}")
            print(f"     Attivita distinte: {len({day.activity.activity_id for day in trip.days})}")
            if result.diagnostics.semantic_status == "applied":
                print(f"     Rilevanza semantica: {trip.relevance_score:.4f} | "
                      f"Penalita ripetizioni: {trip.repetition_penalty:.4f} | "
                      f"Punteggio ranking: {trip.relevance_score - trip.repetition_penalty:.4f}")
        if response.reused_result:
            print("  Risultato precedente riutilizzato: requisiti invariati.")
        print(f"  Ricerca semantica: {result.diagnostics.semantic_status}")
        if result.diagnostics.semantic_status == "fallback":
            print("  Fallback al ranking per categorie; eseguire il seed dell'indice se necessario.")


def chat_loop(service, session):
    from sqlalchemy import text

    from app.schemas.conversation import ConversationState

    state = ConversationState()
    print("Travel AI Assistant - test manuale con Groq reale.")
    print("Comandi: /exit per terminare, /reset per azzerare il contesto.")
    while True:
        message = input("\nTu: ").strip()
        if message.lower() == "/exit":
            return
        if message.lower() == "/reset":
            state = ConversationState()
            print("Contesto azzerato.")
            continue
        if not message:
            continue
        if message.startswith("/"):
            print("Comando sconosciuto. Usa /exit oppure /reset.")
            continue
        try:
            try:
                # Enforce read-only access for every turn, including planner calls.
                session.execute(text("SET TRANSACTION READ ONLY"))
                response = service.respond(message, state)
            finally:
                # Release the transaction before waiting for the next terminal input.
                # Also recover from failed database queries without persisting anything.
                session.rollback()
        except Exception:
            print("Operazione non riuscita. Verifica la configurazione dei servizi e riprova.")
            continue
        state = response.state
        display_response(response, service.preferences)


def main() -> int:
    # This manual console deliberately prints no SDK/SQL diagnostic logs, even
    # when debug logging is enabled externally. Restore logging for import callers.
    previous_logging_level = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        # Keep setup within the error boundary: configuration errors may contain
        # sensitive values and must never produce a terminal traceback.
        from app.config import settings
        from app.database import SessionLocal
        from app.llm.groq_provider import GroqProvider
        from app.rag.factory import get_semantic_search
        from app.services.conversation_service import ConversationService
        from app.services.itinerary_presenter import ItineraryPresenter
        from app.services.itinerary_service import ItineraryService
        from sqlalchemy import text

        if settings.groq_api_key is None or not settings.groq_api_key.get_secret_value().strip():
            print("Groq non configurato. Imposta GROQ_API_KEY nel file .env locale.")
            return 1
        with GroqProvider.from_settings(settings) as provider, SessionLocal() as session:
            planner = ItineraryService(session, semantic_search=get_semantic_search())
            try:
                session.execute(text("SET TRANSACTION READ ONLY"))
                airports = planner.destinations.airport_catalog()
            finally:
                session.rollback()
            chat_loop(ConversationService(provider, planner,
                presenter=ItineraryPresenter(provider), airport_catalog=airports), session)
        print("Chat terminata.")
        return 0
    except (EOFError, KeyboardInterrupt):
        print("\nChat terminata.")
        return 0
    except Exception:
        print("Impossibile avviare o proseguire la chat. Verifica la configurazione locale.")
        return 1
    finally:
        logging.disable(previous_logging_level)


if __name__ == "__main__":
    raise SystemExit(main())
