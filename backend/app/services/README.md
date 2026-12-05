# Deterministic itinerary generation

Run from `backend` using the root `.venv`. No endpoint or persistence is added:

```python
from datetime import datetime, timezone
from decimal import Decimal

from app.database import SessionLocal
from app.schemas.preferences import TravelPreferences
from app.services.itinerary_service import ItineraryService

preferences = TravelPreferences(
    country="IT", month=12, year=2026, departure_airport="MXP",
    duration_days=4, travelers=2, total_budget=Decimal("1000.00"),
    activity_preferences=["culture", "food"],
)
with SessionLocal() as session:
    result = ItineraryService(session).generate(
        preferences, now=datetime(2026, 12, 1, tzinfo=timezone.utc),
    )
    print(result.model_dump_json(indent=2))
```

Omit `now` for real current UTC time. Outbound departure must be in the requested
month/year, in the origin airport's timezone, and strictly after `now`.
`duration_days` counts destination-local calendar days from outbound arrival to
return departure, inclusive. Hotel nights cover arrival inclusive to departure
exclusive. Returns may cross month and year boundaries. Airport buffers default
to two elapsed hours; they are configurable with `PlannerConfig`.

The service validates catalogue membership, then fetches flights, hotel nights
and activity sessions in batches (at most eight SELECTs for a normal request).
Candidate dataclasses detach planning from ORM state. Timezones and categories
reuse `scripts.catalog_data`; unknown timezones produce an explicit issue.
No prices, quantities or user requirements are changed. The service never
flushes or commits and does not reserve stock; proposals are inventory snapshots.

Flight pairs are indexed by city, return airport and destination-local return
date. Search defaults to at most 2,000 pairs and 10,000 complete hotel stays.
Room counts use integer ceiling. Activity selection reserves the cheapest
remaining daily options, then uses a 64-state beam to improve relevance and
variety. It always finds an affordable daily schedule when its minimum cost fits,
but its ranking is heuristic rather than globally optimal. The beam can miss
better future combinations; `activity_search_pruned` makes this visible.
`combination_limit_reached` and a structured issue disclose truncated resource
searches; exhaustion of a truncated search is not reported as proven lack of
budget or inventory. Three proposals are ranked by relevant days, distinct
activity IDs, total cost, hotel stars, then stable resource/date identifiers.
Only the best activity calendar found for each flight-pair/hotel is retained.

`ItineraryPlanner(relevance=...)` accepts a pure callable returning a `Decimal`;
positive scores mark a day as relevant. The default checks category membership.
This seam allows a future vector-score adapter without introducing RAG now.

Tests (integration requires the existing seeded PostgreSQL database):

```powershell
..\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
..\.venv\Scripts\python.exe -m pytest -m "not integration" -q
..\.venv\Scripts\python.exe -m pytest -m integration -q -s
```

Unit tests need no database. Integration tests use PostgreSQL READ ONLY
transactions, count queries and compare full-table fingerprints before/after.
All catalogue offers and flights remain synthetic, not operational travel data.
