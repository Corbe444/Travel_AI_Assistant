# Correzioni conversazione e varietà RAG

Verifica locale del 5 dicembre 2026, Windows/Python 3.11, ambiente `.venv`
della root. Nessuna chiamata reale a Groq durante l'intervento.

## Cause accertate e limiti della diagnosi

| Problema | Evidenza e conclusione |
| --- | --- |
| Sostituzione degli interessi trattata come conflitto | Il vecchio contratto consentiva contemporaneamente cancellazione e sostituzione dello stesso campo. `PreferenceService.apply()` le considerava contraddittorie. Riprodotto con provider simulato: il campo diventava irrisolto e conservava i vecchi testi. |
| Rigenerazione che cancellava l'ambiguità | `apply()` eliminava un campo da `unresolved_fields` dopo qualsiasi valore valido, anche quando il provider riproponeva il contesto durante una rigenerazione. Riprodotto prima della correzione: vecchi interessi riutilizzati e seconda chiamata al planner senza chiarimento. |
| Attività ripetute | La somma delle similarità precedeva la varietà sia nella beam sia nel ranking finale. Una piccola differenza positiva ripetuta ogni giorno prevaleva sempre sulla varietà. Confermato da test e da confronto offline sul catalogo esistente. |
| Presentazione ripetitiva | Il contratto richiedeva di copiare un'intera descrizione dell'attività per ogni proposta. Lo stesso highlight produceva quindi descrizioni duplicate. |
| Diagnosi difficile nel terminale | Lo script mostrava destinazione/date/totale, ma non il calendario completo, il dettaglio economico e i punteggi. Non era possibile distinguere facilmente highlight uguali da calendari ripetitivi. |

Non è disponibile il JSON effettivamente restituito da Groq nella conversazione
segnalata. La combinazione cancellazione/sostituzione è una causa possibile,
confermata come difetto del codice ma non come payload storico del modello.
Non sono disponibili nemmeno le proposte strutturate originali: non si può
affermare quante volte fosse ripetuto proprio il «giardino delle rose» in quel test.

## Contratto di estrazione e stato

I campi scalari restano nullable: `null` significa nessuna modifica;
`clear_fields` contiene soltanto cancellazioni scalari. Le due liste usano
ciascuna un'unica operazione esplicita, con la stessa semantica:

| Operazione | Effetto |
| --- | --- |
| `keep`, `values=[]` | Conserva il campo, senza dichiararlo chiarito. |
| `replace` | Sostituisce con la lista finale, anche vuota. Rimuovere i vecchi elementi è implicito. |
| `add` | Aggiunge elementi, preservando gli altri. Richiede valori. |
| `remove` | Rimuove elementi correnti esatti, ignorando maiuscole e spazi ripetuti. Una rimozione non identificabile resta da chiarire. |
| `clear`, `values=[]` | Rimuove l'intera lista: assenza esplicita di preferenze. |

Esempio completo della sostituzione segnalata:

```json
{
  "intent": "modify_preferences",
  "force_regeneration": false,
  "values": {
    "country": null, "month": null, "year": null,
    "departure_airport": null, "duration_days": null, "travelers": null,
    "budget_amount": null, "budget_unit": null
  },
  "activity_change": {"operation": "replace", "values": ["food"]},
  "text_change": {
    "operation": "replace",
    "values": ["esperienze gastronomiche", "laboratori di cucina locale"]
  },
  "clear_fields": [],
  "ambiguous_fields": [],
  "clarifications": []
}
```

Una modifica circoscritta conserva gli interessi non revocati; prompt e test
coprono aggiunta di musei, rimozione dello sport, nessuna preferenza e vera
incertezza cultura/sport. I dati strutturati non menzionati restano invariati.
`activity_preferences_known` continua a distinguere interessi non comunicati
da assenza esplicita: liste vuote iniziali non autorizzano da sole la generazione.

Un campo già irrisolto richiede un valore/operazione valido e un elemento
`clarifications` con `field` e `quote` del messaggio corrente. Il backend verifica
che la citazione non sia vuota e compaia nel messaggio, normalizzando spazi e
maiuscole. Citazioni dal contesto, valori riecheggiati senza citazione e citazioni
senza aggiornamento non risolvono il campo. La stessa protezione vale per l'anno
inferito, che non può eliminare autonomamente un dubbio precedente.

`generate_itinerary` e `regenerate_itinerary` sono comandi di controllo: i loro
eventuali valori/operazioni vengono ignorati dal backend. Un messaggio che comunica
anche modifiche o chiarimenti deve usare un intento di aggiornamento.
`force_regeneration=true` permette una nuova ricerca esplicita anche insieme
a un chiarimento, senza allentare i requisiti.

Requisiti mancanti o irrisolti impediscono sempre la chiamata al planner e
`planning_result` resta assente. La cache precedente resta solo nello stato
interno; può essere riutilizzata dopo un chiarimento che ripristini gli stessi
requisiti. Cambiamenti semantici invalidano la cache; rigenerazione esplicita e
`force_regeneration` la bypassano anche a requisiti invariati. Nessun aggiornamento
autonomo dell'inventario è implicito nel riutilizzo di una cache.

Il controllo della citazione ne verifica la provenienza, non il significato:
comprensione linguistica, classificazione dell'intento e collegamento fra categorie
e testi restano responsabilità dell'estrattore LLM. I mock non dimostrano la
qualità del nuovo prompt su Groq reale.

## Ranking e diversificazione

Per un calendario di `D` giorni con `U` activity ID distinti:

```text
ripetizioni = D - U
penalita_totale = repeat_activity_penalty * ripetizioni
punteggio_corretto = somma_rilevanza - penalita_totale
```

Ogni occorrenza successiva alla prima dello stesso ID costa una penalità, anche
se appartiene a un altro slot di disponibilità. Il default è `0.15`; zero
disabilita la penalità. `relevance_score` conserva la somma originale e
`repetition_penalty` espone la deduzione totale, senza confondere rilevanza e costo.

Sia la beam sia il ranking finale ordinano per: giorni nelle categorie richieste,
punteggio corretto, numero di attività distinte, costo, stelle e identificativi
stabili. Le categorie restano prioritarie anche con una penalità estrema.
Similarità sufficientemente diverse possono ancora favorire ripetizioni;
nessuna ripetizione viene vietata. Prezzi, capienza, partecipanti, durata,
destinazione, copertura giornaliera, margini aeroportuali e riserva del costo
minimo dei giorni rimanenti conservano le precedenti verifiche obbligatorie.

`PlannerConfig` espone inoltre:

| Parametro | Default | Significato |
| --- | --- | --- |
| `diversify_proposals` | `True` | Diversifica le proposte confrontabili per insieme di attività. |
| `proposal_diversity_tolerance` | `0.10` | Perdita massima di punteggio corretto per giorno rispetto alla migliore proposta ancora disponibile. |
| `proposal_candidate_limit` | `24` | Limite del pool di proposte; almeno tre. |

Il pool conserva al massimo tre varianti per insieme di activity ID, per evitare
che soli cambi di hotel/data occupino tutti i posti. La prima proposta è sempre
la migliore nel ranking. Per le successive, a parità di copertura delle categorie
e nella finestra di rilevanza, si preferiscono ID non ancora coperti dalle proposte
scelte. Le tre selezionate sono infine ordinate con `rank_key()`.
`proposal_candidates_retained` e `proposal_diversified` rendono visibile l'esito.
Non è richiesta una città diversa. Se mancano alternative comparabili, sono
ammesse proposte simili.

Trade-off: varietà può costare un poco di similarità e può aumentare la spesa,
sempre entro il budget originale. Non si introduce un vincolo di costo equivalente
tra proposte. La ricerca resta euristica e limitata: conserva un solo calendario
per coppia voli/hotel, la beam può potare calendari migliori e il pool può perdere
alternative. Nessuna garanzia di ottimo globale o di varietà fra tutte le offerte.

### Confronto offline con embedding reali

Test diagnostico in sola lettura: Italia, dicembre 2026, quattro giorni, due
persone, MXP, EUR 1000 complessivi, nessuna categoria obbligatoria e i quattro
interessi qualitativi segnalati. Modello e indice già locali, nessun download.
Il ranking precedente è simulato con penalità zero e diversificazione disabilitata;
il resto del motore e lo snapshot sono identici.

| Ranking | Proposte | Attività distinte per proposta | Risultato |
| --- | --- | --- | --- |
| Precedente | Venezia, tre varianti | 1 / 1 / 1 | «DEMO Pausa ai Giardini della Biennale» ripetuta quattro volte in ogni calendario. |
| Corretto | Venezia / Palermo / Palermo | 4 / 4 / 4 | Calendari variati, costi EUR 472,38 / 523,18 / 990,32, tutti entro budget. |

È una riproduzione del meccanismo sul catalogo corrente, non la ricostruzione
degli itinerari originali dell'utente. Il terzo costo mostra anche il trade-off:
la diversificazione può usare una parte maggiore del budget.

## Presentazione e terminale

Il provider restituisce soltanto un `proposal_index` e un `activity_id` per
proposta. Membership e copertura sono ricontrollate dal backend; non esiste più
un campo di testo libero o descrizione da stampare. Una copia difensiva impedisce
al provider di modificare le offerte ufficiali.

Il backend compone una sintesi con destinazione, date, costo, hotel/stelle,
numero di attività distinte e un highlight ufficiale. Quando gli insiemi sono
uguali lo dichiara senza ripetere descrizioni; quando differiscono preferisce
highlight nuovi. Errori o payload inventati attivano la stessa sintesi
deterministica. Il flag di fallback resta corretto anche sulla cache.

La CLI mostra budget originale/unità e totale calcolato anche con altri dati
mancanti, marcando le cifre da confermare quando ambigue. Per ciascuna proposta
mostra destinazione/date, tutti i costi e il residuo, calendario completo con
categoria e orari/offset, attività distinte, stato semantico ed esito cache/nuova
generazione. Solo con semantica applicata stampa rilevanza grezza, penalità e
punteggio corretto. In presenza di dubbi non stampa le vecchie offerte interne.

## File dell'intervento

Modificati:

- `app/llm/prompts.py`, `app/llm/groq_provider.py`: contratto di estrazione/presentazione.
- `app/schemas/conversation.py`, `app/schemas/semantic.py`, `app/schemas/itinerary.py`: operazioni, chiarimenti, highlight e diagnostica.
- `app/services/preference_service.py`, `app/services/conversation_service.py`: applicazione delle modifiche, blocchi e cache.
- `app/services/itinerary_planner.py`: penalità coerente e selezione delle proposte.
- `app/services/itinerary_presenter.py`: sintesi verificata e fallback.
- `scripts/test_chat.py`: dettaglio del test manuale.
- `tests/test_conversation_service.py`, `tests/test_groq_provider.py`, `tests/test_groq_presentation.py`, `tests/test_rag_conversation.py`, `tests/test_chat_cli.py`: fixture del nuovo contratto e verifiche comportamentali.
- `app/services/README.md`, `app/services/CONVERSATION.md`, `app/rag/README.md`: documentazione aggiornata.

Creati:

- `tests/test_conversation_regressions.py`: 22 casi, inclusa la conversazione completa con sostituzione, dubbio, rigenerazione bloccata e chiarimento.
- `tests/test_planner_variety.py`: 16 casi su penalità, categorie, fattibilità, diversificazione e determinismo.
- `tests/test_presenter_regressions.py`: quattro casi su sintesi, highlight distinti, fallback/cache e copia difensiva.
- `app/rag/CORRECTIONS.md`: questo rapporto.

Cinque ulteriori regressioni della CLI portano a 47 i nuovi casi di test.
Le modifiche già presenti nel workspace prima dell'intervento sono state conservate;
questa lista non attribuisce all'intervento l'intero diff rispetto a Git.

## Verifiche e prestazioni

Comandi eseguiti da `backend`, sempre con `..\.venv\Scripts\python.exe`:

```powershell
..\.venv\Scripts\python.exe -m pytest -m "not integration and not real_embeddings" -q
..\.venv\Scripts\python.exe -m pytest tests/test_conversation_regressions.py -q
..\.venv\Scripts\python.exe -m pytest tests/test_planner_variety.py -q
..\.venv\Scripts\python.exe -m pytest tests/test_presenter_regressions.py tests/test_chat_cli.py -q
..\.venv\Scripts\python.exe -m pytest -q
..\.venv\Scripts\python.exe -m pytest tests/test_rag_integration.py -q -s
..\.venv\Scripts\python.exe -m pip check
```

Il test reale è stato avviato in un processo con `RUN_REAL_EMBEDDINGS=1`,
`HF_HUB_OFFLINE=1`, `HF_HUB_DISABLE_PROGRESS_BARS=1`, tramite pytest sul solo
`tests/test_real_embeddings.py`. Non usa Groq; crea l'indice di verifica in una
directory temporanea. Anche il confronto dei calendari sopra usa soltanto
PostgreSQL READ ONLY e l'indice/modello locali già presenti.

| Verifica | Esito |
| --- | --- |
| Suite completa ordinaria | **239 passati**, un test reale opt-in saltato, 17,35 s. Include tutti i precedenti 192 e i 47 nuovi. |
| Test reale opt-in separato | **1 passato**, 38,26 s; 384 dimensioni, persistenza e tre ricerche italiane food/culture/sport corrette. |
| Totale test distinti passati | **240**. |
| Indice assente/incompatibile, errori embedding | Fallback deterministico verificato; nessun candidato valido rimosso. |
| Database | Transazioni READ ONLY, fingerprint integrali prima/dopo invariati; nessun flush/commit. |
| File protetti | Hash invariati su 24 file: ORM, migrazione/env Alembic, catalogo/seed SQL, database/config e requirements. |
| Dipendenze e diff | `pip check` e `git diff --check` riusciti. Git segnala soltanto conversioni LF/CRLF secondo la configurazione locale. |

Confronto indicativo, singole misure locali, senza garanzia statistica:

| Percorso | Prima | Dopo |
| --- | --- | --- |
| Mock embedding + Chroma reale + PostgreSQL | 0,283 s misurati prima delle correzioni | 0,317 s: circa +34 ms (+12%). Sempre 8 SELECT, 147 combinazioni hotel e un embedding della query. |
| Embedding reale + retrieval + planner a caldo | 0,644 s nella precedente verifica RAG | 0,679 s: circa +35 ms (+5%). |
| Query italiana a caldo | 25–54 ms nella precedente verifica | 25–39 ms nei tre esempi attuali. |

Caricamento CPU e indicizzazione dei 150 documenti nel test temporaneo: 36,223 s,
incluso avvio del modello; non è latenza a caldo del planner. L'overhead della
penalità è scalare per espansione; il pool ordina al massimo 25 candidati per
inserimento. Nessuna query SQL o chiamata embedding aggiuntiva per combinazione.

Schema PostgreSQL, ORM, migrazioni e dataset sintetico non modificati. Nessuna
nuova dipendenza, endpoint o funzionalità fuori ambito; nessuna credenziale
mostrata/modificata e nessun commit. I test automatizzati Groq usano esclusivamente
mock e trasporti simulati. Comprensione e latenza del provider reale restano da
verificare manualmente; cache senza scadenza, beam e pool limitati restano limiti.

## Ripetere il test manuale

Dalla root del progetto, con i servizi locali già configurati:

```powershell
cd backend
..\.venv\Scripts\python.exe -m scripts.test_chat
```

Questo comando, avviato dall'utente, usa Groq reale. `/reset` azzera lo stato;
`/exit` chiude provider e sessione. Ripetere le frasi quiete/giardini, sostituzione
gastronomica, vera incertezza, rigenerazione e chiarimento esplicito, confrontando
il calendario completo e l'indicatore di cache.
