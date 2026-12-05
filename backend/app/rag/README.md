# Local semantic retrieval and grounded itinerary presentation

PostgreSQL remains authoritative for resources, prices, capacity and dates.
Chroma holds one document per activity, keyed by its PostgreSQL ID as a string.
Documents include name, description, category, audience, city and country; no
price or availability columns are copied. Metadata contains `activity_id`,
`city_id`, ISO `country` and `category`.

`CHROMA_PERSIST_DIRECTORY` defaults to `<project>/vector_data` (gitignored).
Relative paths are resolved against the project root, not the current directory.
`EMBEDDING_CACHE_DIRECTORY` defaults to `<project>/.cache/embedding_models`.
The model is `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`,
revision `e8f8c211226b894fcb81acc59f3b34ba3efd5f42`: 384-dimensional,
normalized embeddings, CPU inference, cosine distance. The public revision is
pinned for repeatability; remote model code is disabled and no HF token is used.

Run from `backend`, using the project root virtual environment:

```powershell
..\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
..\.venv\Scripts\python.exe -m scripts.seed_vector_database --download-model
..\.venv\Scripts\python.exe -m scripts.seed_vector_database
..\.venv\Scripts\python.exe -m scripts.test_chat
```

The download option is only needed for initial public-model acquisition. Runtime
searches are offline (`local_files_only=True`) and never download automatically.
No Groq requests are made by indexing or automated tests. The manual chat uses
the configured real Groq provider for extraction and grounded presentation.

Indexing reads a complete PostgreSQL snapshot in a READ ONLY transaction, then
releases it before embedding. Only new/changed documents or metadata are embedded
and upserted; missing PostgreSQL IDs are deleted. A repeated sync embeds nothing.
The collection records model, revision, dimension, cosine metric and document
format version. Incompatible collections are rejected without overwriting them;
choose a fresh persistence directory when intentionally changing the model or
index format, then seed it. A `building` marker prevents interrupted syncs from
being used for retrieval; rerunning the seed repairs them. Sync is not an atomic
whole-index replacement; avoid concurrent seed jobs. The small activity catalogue
is fully compared in memory. An empty complete catalogue intentionally clears it.

`SemanticSearchService` is separate from the planner. `ItineraryService` first
uses the existing relational repositories to filter country/city, date span and
available participants. It then embeds a query made only from explicit categories
and qualitative text preferences, exactly once per generation. Chroma queries are
restricted by candidate IDs **and** country/city metadata. All candidate IDs are
requested; there is no top-k or similarity threshold eliminating valid resources.
The service returns IDs, documents and `similarity = 1 - cosine_distance` in
[-1, 1]. Missing/partial/incompatible indices or embedding failures discard the
semantic scores for that request and use the categorical fallback. Safe status
and reason appear in `PlanningResult.diagnostics` and in conversational text.

Entry points wire `get_semantic_search()` into `ItineraryService`. Direct Python
callers can inject a `SemanticSearchService`; omitting it keeps deterministic
category-only behavior. No heavy embedding library or model is loaded on import
or app startup. Each process lazily reuses its CPU model and local Chroma client.

Ranking is lexicographic at both beam and final-proposal levels:

1. Maximum number of days matching explicitly requested categories.
2. Maximum sum of actual per-activity similarity values minus repetition penalty.
3. Maximum activity variety.
4. Minimum total cost, then hotel stars and stable resource identifiers.

Each repeat of the same PostgreSQL activity ID after its first occurrence costs
`PlannerConfig.repeat_activity_penalty` (default 0.15). Raw `relevance_score` is
preserved; `repetition_penalty` exposes the total deduction. The default scorer
returns category membership, with the same soft variety policy. Negative or zero
semantic scores remain eligible. The minimum-cost suffix reservation, capacity,
flight buffers, local-day coverage, budget arithmetic and final consistency
validation are unchanged. The scorer is a dictionary lookup inside the beam;
neither embedding nor Chroma calls occur for individual flight/hotel combinations.
The existing beam/search limits still make ranking approximate.
Close similarities can now favor a varied calendar; a sufficiently more relevant
repeat still wins. Category coverage takes priority over any penalty. Repetitions
are never forbidden. A bounded candidate pool also diversifies comparable proposals
by activity-ID sets, without requiring different cities. See the [strategy and
regression report](CORRECTIONS.md) for configuration and trade-offs.

Conversation state now distinguishes uncommunicated activity interests from an
explicit empty preference list. Categories or qualitative interests are requested
before first generation; an explicit “no preferences” permits generation.
Extraction uses one `activity_change` and one `text_change`, each containing
`operation` (`keep`, `replace`, `add`, `remove`, `clear`) and `values`. Replace
already deletes the old values; no separate clear operation is needed.
Unknown exact removals or actual contradictions require clarification. The prompt
excludes nation, dates, airport, traveler count and budget from qualitative text.
Semantic text changes invalidate the cache; unchanged requests reuse snapshots.
`regenerate_itinerary` and `force_regeneration` bypass the cache, but never clear
pending fields. Clarification requires an actual update plus a quote present in
the current message. Pure generation intents ignore all extracted patches.
There is no automatic cache expiry or inventory refresh between cached requests.

`ItineraryPresenter` optionally uses the same Groq provider after planning. Only
validated proposals and selected retrieved documents are sent. The LLM selects
one activity ID per proposal. Strict enums and backend cross-checks constrain index
and selected activity membership. No generated prose or copied descriptions are
accepted. The backend renders concise destination/date/cost/hotel/variety summaries
from the original proposals and chooses distinct highlights where available.
Identical activity sets are disclosed rather than described repeatedly. Provider
errors, extra fields/resources or missing highlights use the same deterministic
summary. Structured `PlanningResult` always remains the official result.

The manual chat prints original budget/unit and computed total, all cost components,
remaining budget, full daily activity/category/time schedule, distinct activity
counts, raw/adjusted semantic scores, semantic status and cache/new-generation status.

Normal tests use mock embeddings and real temporary Chroma persistence; no model
download or external API call occurs. PostgreSQL integration tests use READ ONLY
transactions and full-table fingerprints. Run the real CPU model check separately
after caching the model:

```powershell
..\.venv\Scripts\python.exe -m pytest -q
$env:RUN_REAL_EMBEDDINGS = "1"
..\.venv\Scripts\python.exe -m pytest tests/test_real_embeddings.py -q -s
Remove-Item Env:\RUN_REAL_EMBEDDINGS
```

Performance measurements are reported by the integration tests: initial model
load/index time, warm Italian-query latency and batched SQL count. They describe
this synthetic catalogue and local CPU, not a production latency guarantee.
The model truncates long input; descriptive content comes before location labels.
Stale descriptions remain stale until reseeding. Similarity is a relative ranking
signal, not a probability, availability guarantee or correctness score. Italian
quality examples are a small smoke check rather than a retrieval benchmark.

Verified locally on Python 3.11 / Windows / CPU (2026-12-05):

| Check | Observed result |
| --- | --- |
| First persistent seed, cached weights | 150 new documents, 23.34 s including CPU model startup |
| Repeated seed | 0 updates/deletions, 1.65 s; no embedding invocation |
| Warm Italian food/art/cycling queries | 25–54 ms, expected category ranked first in all 3 examples |
| Real CPU embedding + retrieval + planner | 0.644 s, 3 valid proposals |
| Mock embedding + real Chroma + PostgreSQL | 0.269 s, 8 SELECTs, 147 hotel combinations, one query embedding |

`pip check` passed with Chroma 1.5.9, Sentence Transformers 6.3.0,
PyTorch 2.15.0+cpu, Transformers 5.26.0, NumPy 2.4.6 and the pre-existing
FastAPI/Pydantic/SQLAlchemy/Groq versions. OpenTelemetry packages stay on 1.45.3
to match the existing API dependency. No paid embedding or real Groq call was
used for these checks.

Initial RAG verification: 192 normal tests passed, including all pre-existing tests;
the one real-model test passed separately with explicit offline opt-in. The normal
suite skips that test by design and performs no model download or external call.
Updated correction results and performance comparison are in [CORRECTIONS.md](CORRECTIONS.md).

References: [Chroma collection configuration](https://docs.trychroma.com/docs/collections/configure),
[candidate-ID query filtering](https://docs.trychroma.com/docs/querying-collections/query-and-get),
[model card](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2).
