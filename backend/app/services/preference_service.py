"""Apply explicit patches, preserve omissions, validate before deterministic planning."""

from datetime import date

from pydantic import ValidationError

from app.schemas.conversation import ConversationState, PartialPreferences, PreferenceExtraction
from app.schemas.preferences import TravelPreferences

FIELD_QUESTIONS = {
    "country": "Quale nazione vuoi visitare?",
    "month": "In quale mese vuoi partire?",
    "year": "In quale anno vuoi partire?",
    "departure_airport": "Da quale aeroporto vuoi partire? Specifica il codice IATA.",
    "duration_days": "Quanti giorni deve durare il viaggio, inclusi arrivo e partenza?",
    "travelers": "Quante persone viaggiano?",
    "budget_amount": "Qual e il budget in euro, con al massimo due decimali?",
    "budget_unit": "Il budget e complessivo oppure per persona?",
    "activity_preferences": "Quali attivita ti interessano, per esempio cultura, cucina, natura o relax? Puoi indicare preferenze qualitative oppure nessuna preferenza.",
    "text_preferences": "Quali preferenze di viaggio vuoi conservare?",
}
REQUIRED_FIELDS = tuple(field for field in FIELD_QUESTIONS
                        if field not in {"activity_preferences", "text_preferences"})


class PreferenceService:
    def apply(self, state: ConversationState, extraction: PreferenceExtraction, today: date,
              *, message: str | None = None):
        # Generation is a control command, never evidence of new preferences.
        # Ignore even a provider that echoes old values or invents clarification.
        if extraction.intent in {"generate_itinerary", "regenerate_itinerary"}:
            return state, []
        values = state.preferences.model_dump()
        unresolved = set(state.unresolved_fields)
        ambiguous = set(extraction.ambiguous_fields)
        cleared = set(extraction.clear_fields)
        patch = extraction.values.model_dump(exclude_none=True)
        conflicts = cleared & patch.keys()
        blocked = ambiguous | conflicts
        unresolved.update(blocked)
        inferred = state.year_inferred
        activities_known = state.activity_preferences_known
        notices = []
        normalize = lambda value: " ".join(value.casefold().split())
        current_message = normalize(message or "")
        clarified = {item.field for item in extraction.clarifications
                     if normalize(item.quote) and normalize(item.quote) in current_message}

        for field, change in (("activity_preferences", extraction.activity_change),
                              ("text_preferences", extraction.text_change)):
            if change.operation == "keep":
                continue
            previous = values[field]
            if change.operation == "clear":
                patch[field] = []
            elif change.operation == "replace":
                patch[field] = change.values
            elif change.operation == "add":
                patch[field] = previous + change.values
            else:
                removed = {normalize(value) for value in change.values}
                if not removed <= {normalize(value) for value in previous}:
                    blocked.add(field)
                    unresolved.add(field)
                else:
                    patch[field] = [value for value in previous if normalize(value) not in removed]

        for field in FIELD_QUESTIONS:
            if field in blocked:
                continue
            if field in state.unresolved_fields and field not in clarified:
                continue
            if field not in cleared and field not in patch:
                continue
            candidate = values.copy()
            candidate[field] = ([] if field.endswith("preferences") else None) if field in cleared else patch[field]
            try:
                validated = PartialPreferences.model_validate(candidate)
            except ValidationError:
                unresolved.add(field)
                continue
            values = validated.model_dump()
            unresolved.discard(field)
            if field in {"activity_preferences", "text_preferences"}:
                activities_known = True
            if field == "year":
                inferred = False

        # An inferred year belongs to its month. Explicit years remain contextual.
        if values["month"] is None and inferred:
            values["year"], inferred = None, False
        if ("month" in patch and "month" not in unresolved
                and "year" not in patch and "year" not in cleared and "year" not in ambiguous
                and ("year" not in state.unresolved_fields or "year" in clarified)
                and (values["year"] is None or inferred)):
            year = today.year + (values["month"] < today.month)
            if year <= 9998:
                values["year"], inferred = year, True
                # Inferring a year must not silently resolve an earlier ambiguity.
                if "year" not in state.unresolved_fields or "year" in clarified:
                    unresolved.discard("year")
                notices.append(f"Interpreto il mese indicato come {values['month']:02d}/{year}.")
            else:
                unresolved.add("year")

        preferences = PartialPreferences.model_validate(values)
        return state.model_copy(update={
            "preferences": preferences, "year_inferred": inferred,
            "activity_preferences_known": activities_known,
            "unresolved_fields": [field for field in FIELD_QUESTIONS if field in unresolved],
        }), notices

    def to_travel_preferences(self, state: ConversationState):
        prefs = state.preferences
        missing = {field for field in REQUIRED_FIELDS if getattr(prefs, field) is None}
        missing.update(state.unresolved_fields)
        if not (state.activity_preferences_known or prefs.activity_preferences or prefs.text_preferences):
            missing.add("activity_preferences")
        if missing:
            return None, [field for field in FIELD_QUESTIONS if field in missing]
        budget = prefs.budget_amount
        if prefs.budget_unit == "per_person":
            budget *= prefs.travelers
        values = prefs.model_dump(exclude={"budget_amount", "budget_unit", "text_preferences"})
        # The planner uses category membership, not user-supplied list ordering.
        values["activity_preferences"] = sorted(values["activity_preferences"])
        try:
            return TravelPreferences(**values, total_budget=budget), []
        except ValidationError:
            # Multiplication can exceed NUMERIC(12,2), even if the original amount fits.
            return None, ["budget_amount"]
