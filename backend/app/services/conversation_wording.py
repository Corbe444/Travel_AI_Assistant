"""Bounded conversational wording; it never supplies application decisions."""

import re

from app.schemas.conversation import ConversationalWording, QuestionGroup


def information_fallback(message):
    text = message.casefold()
    if re.search(r"budget|a testa|per persona", text):
        return ("La cifra e l'unita del budget mi servono per calcolare quanto destinare all'intero gruppo. "
                "Se viaggi da solo, un importo senza unita viene considerato complessivo.")
    if re.search(r"aeroport|iata|codice", text):
        return ("Puoi usare il nome comune dell'aeroporto: verifico la corrispondenza nel catalogo. "
                "Se il nome indica aeroporti diversi, ti chiedo di precisare quale intendi.")
    if re.search(r"corregg|cambiar|preferenze", text):
        return "Dimmi cosa vorresti cambiare: aggiornero quei dettagli mantenendo le altre preferenze gia raccolte."
    return ("Ti aiuto a combinare voli, albergo e attivita secondo le tue preferenze, "
            "con fino a tre proposte dal catalogo sintetico. Puoi correggere i dettagli durante il dialogo. "
            "Ogni prenotazione simulata richiede una conferma esplicita.")


def question_groups(missing):
    groups = []
    for fields, fragments in (
        (("country", "month", "year"), ("quale nazione ti piacerebbe visitare", "in quale mese", "in quale anno")),
        (("departure_airport",), ("da quale aeroporto vorresti partire (puoi usare il nome o il codice)",)),
        (("duration_days", "travelers"), ("quanti giorni vorresti stare via, inclusi arrivo e partenza", "in quanti viaggiate")),
        (("budget_amount", "budget_unit"), ("quale budget in euro hai in mente", "è complessivo o per persona")),
        (("activity_preferences", "text_preferences"), ("cosa ti piacerebbe fare, ad esempio cultura, cucina, natura o relax (anche nessuna preferenza)", "quali preferenze di viaggio vuoi conservare")),
    ):
        selected = [field for field in fields if field in missing]
        if selected:
            text = " e ".join(fragment for field, fragment in zip(fields, fragments) if field in selected)
            groups.append(QuestionGroup(fields=selected, text=text[0].upper() + text[1:] + "?"))
    return groups[:3]


def conversational_wording(provider, message, context, groups, *, fallback):
    """Only style is model-controlled. Questions retain backend-selected fields.

    No offer/booking prose is accepted here: official summaries and confirmation
    challenges are composed separately, from validated backend data.
    """
    try:
        raw = provider.word(message, context.model_copy(deep=True),
                            [group.model_copy(deep=True) for group in groups])
        reply = ConversationalWording.model_validate(dict(raw), strict=True)
        if any(not re.search(r"[^\W\d_]{2,}", text) for text in
               [reply.acknowledgement, *(q.text for q in reply.questions)]):
            raise ValueError("Empty conversational wording")
        if [q.fields for q in reply.questions] != [q.fields for q in groups]:
            raise ValueError("Changed question scope")
        texts = [reply.acknowledgement, *(q.text for q in reply.questions)]
        # Reject operational claims, amounts, URLs, markup and extra questions.
        forbidden = r"\d|[€$<>`]|https?://|\b(?:EUR|USD|IATA)\b|prezz|cost[oaie]|disponib|prenot|conferm|garant|password|token|segreti|api[_ -]?key"
        if any(re.search(forbidden, text, re.I) for text in texts):
            raise ValueError("Operational or sensitive content")
        if "?" in reply.acknowledgement or any(q.text.count("?") != 1 for q in reply.questions):
            raise ValueError("Extra questions")
        # A known preference must not be re-requested under another field label.
        markers = {
            "country": r"nazione|paese|destinazione", "month": r"mese|quando",
            "year": r"\banno\b", "departure_airport": r"aeroporto|partire da",
            "duration_days": r"giorni|durata|quanto tempo", "travelers": r"persone|viaggiator|in quanti",
            "budget_amount": r"budget|spendere|euro", "budget_unit": r"complessiv|per persona|a testa|totale",
            "activity_preferences": r"attivit|interess|fare", "text_preferences": r"preferenze",
        }
        for question in reply.questions:
            for field, pattern in markers.items():
                if field == "budget_amount" and "budget_unit" in question.fields:
                    continue
                known = getattr(context.preferences, field, None) is not None
                if field == "activity_preferences":
                    known = (context.activity_preferences_known or bool(context.preferences.activity_preferences)
                             or bool(context.preferences.text_preferences))
                if field == "text_preferences":
                    continue  # "Preferenze" can also describe any scalar question.
                if field not in question.fields and known:
                    if re.search(pattern, question.text, re.I):
                        raise ValueError("Repeated known preference")
        return reply.acknowledgement.strip(), [q.text.strip() for q in reply.questions]
    except Exception:
        return fallback, [q.text for q in groups]
