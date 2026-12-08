"""Recover literal current answers, never preferences echoed from history.

LLM clarification quotes remain useful for semantic/free-form answers. Simple
answers have independent evidence in the current text and must not depend on the
model remembering to emit this metadata. All recovered values still pass through
PreferenceService and its existing validation, ambiguity and conflict checks.
"""

import re

from pydantic import ValidationError

from app.schemas.conversation import ListPreferenceChange, PartialPreferences, PreferenceClarification
from app.services.airport_resolution import normalize, resolve_airport
from app.services.preference_service import PreferenceService, _mentions_total_budget
from scripts.catalog_data import COUNTRIES


WORDS = dict(zip(
    "zero uno due tre quattro cinque sei sette otto nove dieci undici dodici tredici quattordici quindici sedici diciassette diciotto diciannove venti".split(), range(21)))
WORDS.update(un=1, una=1, trenta=30, cento=100, mille=1000)
NUMBER = r"(?:\d+|" + "|".join(WORDS) + r")"
MONTHS = "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split()
NUMERIC_FIELDS = {"month", "year", "duration_days", "travelers", "budget_amount"}


def asked_fields(state):
    if state.asked_fields:
        return list(state.asked_fields)
    # Compatibility with existing JSONB: use only the last actual question,
    # never user/assistant history to reconstruct authoritative preferences.
    question = normalize(state.previous_question or "")
    patterns = {
        "country": r"nazione|paese|destinazione", "month": r"mese|quando",
        "year": r"\banno\b", "departure_airport": r"aeroport",
        "duration_days": r"giorni|notti|durata|stare via|quanto tempo",
        "travelers": r"persone|viaggiator|in quanti|quanti siete",
        "budget_amount": r"budget|cifra|importo|spendere", "budget_unit": r"complessiv|a testa|per persona",
        "activity_preferences": r"attivit|interess|cosa.*fare", "text_preferences": r"preferenze.*conservare",
    }
    return [field for field, pattern in patterns.items() if re.search(pattern, question)]


def number(text):
    try:
        return WORDS[text] if text in WORDS else int(text)
    except ValueError:
        return None


def recover_answers(state, extraction, message, *, airport_catalog=None):
    if extraction.intent not in {"update_preferences", "modify_preferences"}:
        return extraction
    _, missing = PreferenceService().to_travel_preferences(state)
    pending = set(missing)
    if not pending:
        return extraction
    text = normalize(message).strip()
    interests = {"activity_preferences", "text_preferences"}
    if pending & interests and text in {"nessuna", "nessuna preferenza", "nessuna preferenza particolare", "non ho preferenze", "non ho preferenze particolari"}:
        return extraction.model_copy(update={
            "activity_change": ListPreferenceChange(operation="clear", values=[]),
            "text_change": ListPreferenceChange(operation="clear", values=[]),
            "ambiguous_fields": [f for f in extraction.ambiguous_fields if f not in interests],
            "clarifications": extraction.clarifications + [PreferenceClarification(field=f, quote=message) for f in sorted(interests)],
        })
    # Quotes, alternatives, negations, uncertainty and historical references are
    # not independently sufficient evidence. Let the usual explicit-quote path
    # handle them; do not infer a choice from a number merely present in them.
    if (re.search(r'["«»“”`$£]|(?<!\w)-\s*\d', message) or re.search(
            r"\b(?:non|no|not|forse|oppure|o|tra|fra|circa|almeno|massimo|minimo|prima|avevo|avevi|precedentemente|esempio|usd|gbp|dollari|dollar|sterline)\b", text)):
        return extraction
    values, ambiguous = {}, set()

    def collect(field, candidates):
        candidates = set(candidates)
        if field in pending and candidates:
            if len(candidates) == 1:
                values[field] = candidates.pop()
            else:
                ambiguous.add(field)

    durations = []
    literal = message.casefold()
    for match in re.finditer(r"(?<![\w.,])(" + NUMBER + r")\s+(giorn[oi]|nott[ei]|settiman[ae])\b", literal):
        amount = number(match[1])
        if amount is not None:
            durations.append(amount * 7 if match[2].startswith("settiman") else
                             amount + 1 if match[2].startswith("nott") else amount)
    collect("duration_days", durations)
    travelers = [number(m[1]) for m in re.finditer(
        r"(?<![\w.,])(" + NUMBER + r")\s+(?:persone|viaggiatori|adulti)\b", literal)]
    travelers += [number(m[1]) for m in re.finditer(
        r"\b(?:siamo|viaggiamo)\s+(?:in\s+)?(" + NUMBER + r")(?![\w.,])(?!\s+(?:giorni|notti|settimane|euro)\b)", literal)]
    in_group = re.fullmatch(r"in (" + NUMBER + r")", text)
    if in_group:
        travelers.append(number(in_group[1]))
    if text in {"in coppia", "siamo in coppia", "in due"}:
        travelers.append(2)
    if text in {"da solo", "da sola", "viaggio da solo", "viaggio da sola", "solo io"}:
        travelers.append(1)
    collect("travelers", [v for v in travelers if v is not None])

    # Keep decimal punctuation for money; normalization above is for words only.
    money_text = message.casefold().strip().rstrip(".!?")
    scope = pending.intersection(asked_fields(state))
    numeric_text = re.sub(r" (?:in totale|in tutto)$", "", text)
    numeric_money = re.sub(r"\s+(?:in totale|in tutto)$", "", money_text)
    bare = re.fullmatch(NUMBER, numeric_text) or re.fullmatch(r"\d+(?:[.,]\d+)?", numeric_money)
    amounts = re.findall(r"(?<![\w.,])([0-9]+(?:[.,][0-9]+)?)\s*(?:euro\b|eur\b|€|a testa\b|per persona\b)", money_text)
    collect("budget_amount", [v.replace(",", ".") for v in amounts])
    money_scope = (bool(amounts) or bool(re.search(r"\bbudget\b|\beuro\b|€", literal))
                   or (bare is not None and scope & NUMERIC_FIELDS == {"budget_amount"}))
    short_unit = re.fullmatch(r"(?:e )?(?:a testa|per persona|totale|total|complessiv[oa]|in tutto|in totale|per tutto il viaggio)", text)
    if "budget_unit" in pending and (money_scope or (short_unit and "budget_unit" in scope)):
        if re.search(r"\b(?:a testa|per persona)\b", text):
            values["budget_unit"] = "per_person"
        elif _mentions_total_budget(message):
            values["budget_unit"] = "total"

    if bare:
        targets = scope & NUMERIC_FIELDS
        if len(targets) == 1:
            field = next(iter(targets))
            value = (numeric_money.replace(",", ".") if re.fullmatch(r"\d+(?:[.,]\d+)?", numeric_money)
                     else str(number(numeric_text))) if field == "budget_amount" else number(numeric_text)
            if value is not None:
                values[field] = value
        elif len(targets) > 1:
            ambiguous.update(targets)

    for index, name in enumerate(MONTHS, 1):
        if re.fullmatch(r"(?:a |in |nel mese di )?" + name, text):
            collect("month", [index])
    if re.fullmatch(r"(?:nel |anno |nell anno )?\d{4}", text):
        collect("year", [int(text.split()[-1])])
    for code, name in COUNTRIES:
        if text in {normalize(code), normalize(name), "in " + normalize(name)}:
            collect("country", [code])
    if "departure_airport" in pending:
        airport_text = re.sub(r"^(?:da |parto da |partiamo da )", "", message.strip(), flags=re.I)
        if airport_catalog is not None:
            code = resolve_airport(airport_text, message, airport_catalog)
            if code is not None:
                values["departure_airport"] = code
        elif re.fullmatch(r"[A-Z]{3}", airport_text):
            values["departure_airport"] = airport_text

    updates = {field: value for field, value in values.items() if field not in extraction.clear_fields}
    if "budget_amount" in updates:
        try:
            validated = PartialPreferences.model_validate(state.preferences.model_dump() | {
                "budget_amount": updates["budget_amount"]})
            # Format only AFTER precision/range validation: never round an invalid
            # input into a valid amount. Preserve the API's monetary scale.
            updates["budget_amount"] = f"{validated.budget_amount:.2f}"
        except ValidationError:
            pass  # PreferenceService will keep the old value and require correction.
    patches = extraction.values.model_dump()
    patches.update(updates)
    evidence = set(updates)
    aliases = {"culture": r"cultura|culturale|musei|culture", "food": r"cucina|gastronomia|food",
               "nature": r"natura|nature", "sport": r"sport|sportive|sportivo",
               "relax": r"relax|rilassante|riposo"}
    categories = {key for key, pattern in aliases.items() if re.search(r"\b(?:" + pattern + r")\b", text)}
    activity_change = extraction.activity_change
    if "activity_preferences" in pending and categories:
        if activity_change.operation == "keep":
            activity_change = ListPreferenceChange(operation="replace", values=sorted(categories))
        if activity_change.operation in {"replace", "add", "remove"} and set(activity_change.values) <= categories:
            evidence.add("activity_preferences")
    for field, change in (("activity_preferences", extraction.activity_change), ("text_preferences", extraction.text_change)):
        if (field in pending and change.values and change.operation in {"replace", "add", "remove"}
                and all(normalize(value) and re.search(r"\b" + re.escape(normalize(value)) + r"\b", text) for value in change.values)):
            evidence.add(field)
    return extraction.model_copy(update={
        "values": extraction.values.model_copy(update=patches),
        "activity_change": activity_change,
        "ambiguous_fields": list(dict.fromkeys([f for f in extraction.ambiguous_fields if f not in evidence] + sorted(ambiguous))),
        "clarifications": extraction.clarifications + [PreferenceClarification(field=f, quote=message) for f in sorted(evidence)],
    })
