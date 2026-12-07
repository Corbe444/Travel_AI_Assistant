# Conversational preference collection

`ConversationService.respond(message, state)` receives a Pydantic
`ConversationState` and returns a `ConversationResponse` containing the next
state, grounded text, questions, structured planner results and safe errors.
The service owns no database session, users, HTTP routes or persisted state.
Callers own state lifetime and isolation between users.

The authenticated [Chat API](CHAT_API.md) now owns this isolation and persists
versioned state in the existing conversations JSONB. The engine below stays
independent of persistence, HTTP and authentication; the manual CLI is unchanged.
The HTTP layer also stores the [public transcript](MESSAGE_HISTORY.md) separately;
history is never added to extraction or presentation prompts.
The HTTP layer also saves [relational itinerary snapshots](ITINERARY_PERSISTENCE.md),
links them through JSONB v2 and supersedes incompatible proposals. The engine's
in-memory cache alone does not establish a saved itinerary identity.

Explicit composition, from `backend`:

```python
from app.config import settings
from app.database import SessionLocal
from app.llm.groq_provider import GroqProvider
from app.rag.factory import get_semantic_search
from app.services.conversation_service import ConversationService
from app.services.itinerary_presenter import ItineraryPresenter
from app.services.itinerary_service import ItineraryService

# Only run after authorizing a real request and configuring a local API key.
with GroqProvider.from_settings(settings) as provider, SessionLocal() as session:
    service = ConversationService(provider,
        ItineraryService(session, semantic_search=get_semantic_search()),
        presenter=ItineraryPresenter(provider))
    response = service.respond("Vorrei visitare l'Italia a marzo")
    next_response = service.respond("Siamo due, partiamo da MXP", response.state)
```

`GROQ_API_KEY` is optional and masked with `SecretStr`. There is no client or
network request on app startup. Without a key, extraction returns
`not_configured`; the existing deterministic endpoint remains available.
`GROQ_MODEL` defaults to `openai/gpt-oss-20b`; `LLM_TIMEOUT_SECONDS` defaults to 30
per SDK attempt. The SDK makes at most three attempts (two retries) for transient
errors; total elapsed time can exceed the timeout including retries/backoff.
The provider supports `close()` and context management. Mock providers implement
the `PreferenceProvider` abstract interface.

Extraction uses required nullable scalar `values`, scalar-only `clear_fields`,
`ambiguous_fields` and `additionalProperties=false` on every object. Null means
unchanged. Categories and qualitative text each use one explicit operation in
`activity_change` / `text_change`: `keep`, `replace`, `add`, `remove` or `clear`,
with a `values` list. Keep/clear require an empty list; add/remove require values.
Replace already removes the old list and never conflicts with that removal.
Contradictions or invalid modifications preserve previous values but block planning.
The backend validates semantic constraints separately from the extraction schema.

Original EUR budget and `total`/`per_person` unit remain in partial preferences.
Changing travelers recalculates the total using Decimal, with NUMERIC(12,2)
validation. With one known traveler and a valid amount, an unspecified unit is
deterministically assumed to be `total`, without a clarification question.
Private `budget_unit_inferred` provenance survives JSONB round trips; changing or
clearing the traveler count invalidates this assumption and requires a unit for
multiple travelers. Explicit units remain contextual. Echoing the assumed total
does not make it explicit; inferred units are omitted from extraction context.
With multiple travelers an unspecified unit still prompts a question. Activity interests
must be communicated before first generation, as categories, qualitative text or
an explicit empty preference list. `activity_preferences_known` records this
distinction. Text preferences influence semantic ranking without changing hard
constraints. Both list operations support exact case-insensitive removal of current
elements; unknown removals require clarification. The prompt updates categories and
text coherently, including a complete replacement from quiet/garden interests to
food/cooking workshops, without changing unrelated trip details.

A pending field needs a valid value/operation **and** an extraction `clarifications`
entry with a nonempty quote actually present in the current user message. A quote
copied from context, an echoed value alone, or a quote without an update cannot
clear `unresolved_fields`. Quotes are checked after whitespace/case normalization;
their meaning still depends on correct LLM extraction. Pure `generate_itinerary`
and `regenerate_itinerary` intents are control commands: all provider patches are
ignored. A message mixing actual updates/clarifications with generation uses an
update intent; `force_regeneration` records an explicit fresh-search request.

A newly supplied month without a known explicit year uses the next occurrence
of that calendar month (the current month uses the current year). This assumption
is disclosed. Later month changes recompute an inferred year; an explicit year
stays in context until modified or removed. No exact travel day is inferred.

Complete, unambiguous requirements trigger `ItineraryService` directly for
preference/update/generate intents. Repeated equivalent `TravelPreferences`
reuse the last result, including structured failures. Category list ordering is
canonicalized because the planner uses membership. Text changes invalidate the
cache; `regenerate_itinerary` or `force_regeneration=true` explicitly bypasses it.
Neither bypass can unlock incomplete or unresolved requirements. Cache is local to the supplied state;
there is no automatic inventory refresh or expiry in this phase. Incomplete or
ambiguous requirements never return proposals. The previous request/result cache
is retained internally to avoid regeneration if clarification restores exactly
the same requirements. Information, off-topic and booking intents
never call the planner. Booking extraction returns a literal selector/cancellation
signal; only the persisted [Chat API booking layer](BOOKING.md) can select a saved
proposal and execute a separately confirmed simulated booking. The CLI cannot book.

Serialize with `state.model_dump(mode="json")` for JSONB compatibility and restore
with `ConversationState.model_validate(payload)`. The state includes the cached
request/result and prior question; the LLM receives only current preferences,
unresolved field names, prior question, current date, supported categories and the
current user message. Extraction never receives cached offers, IDs, secrets or history.
An optional presentation step receives only validated offers and selected retrieved
activity descriptions, selects activity IDs, and leaves all wording and factual
formatting to the backend. Whole descriptions are never repeated in summaries;
identical activity sets are disclosed. Failures use the same deterministic summary,
and its fallback flag is preserved on cache reuse. See [RAG details](../rag/README.md)
and the [correction report](../rag/CORRECTIONS.md).

User data remains in the user role; the system prompt lives in `app/llm/prompts.py`.
The model has no tools or database access and cannot return travel offers in its
schema. Backend validation rejects extra properties and unsupported values.
Prompt rules reduce injection risk but cannot prove model extraction accuracy;
offline mocks verify boundaries, not real-model understanding of every utterance.
No live model quality or latency claim is made. SDK request/response diagnostic
loggers are filtered because DEBUG output can contain prompts or provider bodies.
Application errors expose only fixed text/codes, never raw exception content.

The engine introduces no LangChain, reservations, schema migrations or frontend.
Authentication and conversation persistence are separate application layers;
see the Chat API document above. Relational schema is unchanged.
All provider tests use scripted models or `httpx.MockTransport` with a
placeholder key; integration tests use existing PostgreSQL READ ONLY transactions.

```powershell
..\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
..\.venv\Scripts\python.exe -m pytest -q
```

Groq references: [strict structured outputs](https://console.groq.com/docs/structured-outputs)
and [official Python SDK](https://github.com/groq/groq-python).
