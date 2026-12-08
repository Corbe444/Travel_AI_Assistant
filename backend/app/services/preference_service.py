"""Apply explicit patches, preserve omissions, validate before deterministic planning."""

from datetime import date
import re

from pydantic import ValidationError

from app.schemas.conversation import ConversationState, PartialPreferences, PreferenceExtraction
from app.schemas.preferences import TravelPreferences

FIELD_QUESTIONS = {
    "country": "Quale nazione vuoi visitare?",
    "month": "In quale mese vuoi partire?",
    "year": "In quale anno vuoi partire?",
    "departure_airport": "Da quale aeroporto vuoi partire? Puoi indicare il nome o il codice.",
    "duration_days": "Quanti giorni deve durare il viaggio, inclusi arrivo e partenza?",
    "travelers": "Quante persone viaggiano?",
    "budget_amount": "Qual e il budget in euro, con al massimo due decimali?",
    "budget_unit": "Il budget e complessivo oppure per persona?",
    "activity_preferences": "Quali attivita ti interessano, per esempio cultura, cucina, natura o relax? Puoi indicare preferenze qualitative oppure nessuna preferenza.",
    "text_preferences": "Quali preferenze di viaggio vuoi conservare?",
}
REQUIRED_FIELDS = tuple(field for field in FIELD_QUESTIONS
                        if field not in {"activity_preferences", "text_preferences"})


def _mentions_total_budget(message: str) -> bool:
    """Recognize affirmative budget units, rather than totals of people/days.

    Bind each expression to its nearest subject, not to any amount in the
    sentence. Punctuation/contrasts delimit negation without splitting decimals.
    """
    message = " ".join(message.casefold().split())
    units = (r"\b(?:in (?:totale|tutto)|totale|total|overall|complessiv[oaie]|"
             r"complessivamente|per tutti|per (?:tutto il|l['’]intero) (?:gruppo|viaggio))\b")
    subjects = (r"(?P<money>\b(?:budget|importo|spesa|euro|eur)\b|€)|"
                r"(?P<count>\b(?:siamo|saremo|viaggiamo|viaggeremo|persone|viaggiatori|travelers|people|"
                r"giorni|notti|durata|days|nights)\b)")
    count_after = (r"\s*(?:siamo|saremo|viaggiamo|viaggeremo|(?:\d+|uno|una|due|tre|quattro|cinque|sei|"
                   r"sette|otto|nove|dieci)\s+(?:persone|viaggiatori|giorni|notti))\b")
    boundaries = (r"[;!?]|(?<!\d)[.,]|[.,](?!\d)|\b(?:ma|però|invece)\b|"
                  r"\be (?=(?:il|la|un|una|budget|siamo|saremo|viaggiamo|ho|abbiamo|non)\b)")
    for clause in re.split(boundaries, message):
        for unit in re.finditer(units, clause):
            before, after = clause[:unit.start()], clause[unit.end():]
            if re.search(r"\b(?:non|no|not|senza)\b", before):
                continue
            previous = list(re.finditer(subjects, before))
            if previous and previous[-1].lastgroup == "count":
                continue
            if re.match(count_after, after):
                continue
            return True
    return False


def _resolve_budget_unit(values, unresolved, inferred, *, allow_inference=True):
    # Only a known, valid single traveler makes the two budget units equivalent.
    single_budget = (values["travelers"] == 1 and values["budget_amount"] is not None
                     and not unresolved.intersection({"travelers", "budget_amount"}))
    if inferred and not single_budget:
        values["budget_unit"], inferred = None, False
    if (allow_inference and single_budget
            and (values["budget_unit"] is None or inferred)):
        values["budget_unit"], inferred = "total", True
        unresolved.discard("budget_unit")
    return inferred


class PreferenceService:
    def apply(self, state: ConversationState, extraction: PreferenceExtraction, today: date,
              *, message: str | None = None):
        # Generation is a control command, never evidence of new preferences.
        # Ignore even a provider that echoes old values or invents clarification.
        if extraction.intent in {"generate_itinerary", "regenerate_itinerary"}:
            # Normalize older saved states too, without accepting provider patches.
            values = state.preferences.model_dump()
            unresolved = set(state.unresolved_fields)
            inferred = _resolve_budget_unit(values, unresolved, state.budget_unit_inferred)
            return state.model_copy(update={
                "preferences": PartialPreferences.model_validate(values),
                "budget_unit_inferred": inferred,
                "unresolved_fields": [field for field in FIELD_QUESTIONS if field in unresolved],
            }), []
        values = state.preferences.model_dump()
        unresolved = set(state.unresolved_fields)
        ambiguous = set(extraction.ambiguous_fields)
        cleared = set(extraction.clear_fields)
        patch = extraction.values.model_dump(exclude_none=True)
        conflicts = cleared & patch.keys()
        blocked = ambiguous | conflicts
        unresolved.update(blocked)
        inferred = state.year_inferred
        budget_inferred = state.budget_unit_inferred
        activities_known = state.activity_preferences_known
        notices = []
        normalize = lambda value: " ".join(value.casefold().split())
        current_message = normalize(message or "")
        clarified = {item.field for item in extraction.clarifications
                     if normalize(item.quote) and normalize(item.quote) in current_message}

        # A provider may echo the assumed total when only travelers changed.
        # Keep its provenance unless the user actually confirms the budget unit.
        assumed_total = (budget_inferred or (values["budget_unit"] is None
                         and patch.get("travelers", values["travelers"]) == 1))
        if (assumed_total and patch.get("budget_unit") == "total"
                and not _mentions_total_budget(current_message)):
            patch.pop("budget_unit")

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
            if field == "budget_unit":
                budget_inferred = False

        budget_inferred = _resolve_budget_unit(values, unresolved, budget_inferred,
            allow_inference="budget_unit" not in cleared and "budget_unit" not in conflicts)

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
            "budget_unit_inferred": budget_inferred,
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
