"""Resolve names against the actual catalogue; never guess an IATA code."""

import re
import unicodedata


def normalize(value):
    value = unicodedata.normalize("NFKD", value.casefold())
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in value if not unicodedata.combining(c))))


def resolve_airport(value, message, catalog):
    query = normalize(value)
    query = re.sub(r"^(?:l )?aeroporto(?: di| del)? ", "", query)
    exact = [a for a in catalog if query in {normalize(a.code), normalize(a.name)}]
    named = [a for a in catalog if query and re.search(r"\b" + re.escape(query) + r"\b", normalize(a.name))]
    matches = exact or named
    if len(matches) != 1:
        return None
    candidate = matches[0]
    utterance = normalize(message)
    # A clear correction can mention the old airport before the new one.
    # Keep alternatives ambiguous, but understand "non Malpensa, ma Fiumicino".
    current_choice = re.split(r"\b(?:ma|anzi|invece|preferisco|scelgo|scegliamo)\b", utterance)[-1]
    # Check the model's mapping against airport names/codes actually mentioned.
    # A reference such as "il secondo" has no literal name and uses history;
    # an explicit Fiumicino must never be accepted as MXP just because MXP exists.
    named_codes = set()
    for airport in catalog:
        words = set(normalize(airport.name).split()) - set(normalize(airport.city).split()) - {
            "aeroporto", "airport", "international", "internazionale", "di", "da", "del", "al",
        }
        if (re.search(r"\b" + re.escape(normalize(airport.code)) + r"\b", current_choice)
                or (words and all(re.search(r"\b" + re.escape(word) + r"\b", current_choice) for word in words))):
            named_codes.add(airport.code)
    if named_codes and named_codes != {candidate.code}:
        return None
    # A model must not turn a city with multiple airports into a guessed code.
    city = normalize(candidate.city)
    city_options = [a for a in catalog if normalize(a.city) == city]
    if len(city_options) > 1 and re.search(r"\b" + re.escape(city) + r"\b", utterance):
        distinctive = set(normalize(candidate.name).split()) - set(city.split()) - {
            "aeroporto", "airport", "international", "internazionale", "di", "da", "del", "al",
        }
        if not (re.search(r"\b" + re.escape(normalize(candidate.code)) + r"\b", utterance)
                or any(re.search(r"\b" + re.escape(word) + r"\b", utterance) for word in distinctive)):
            return None
    return candidate.code
