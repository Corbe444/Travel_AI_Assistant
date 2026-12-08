# Verifica finale temporanea — Travel AI Assistant

Data: **8 dicembre 2026**. Aggiornamento del collaudo del 7 dicembre (601 backend + 107 frontend). Documento di verifica, non README o documentazione architetturale definitiva.

## Esito e perimetro

Baseline confermata: **882 test backend + 173 test frontend = 1.055 test distinti**, senza fallimenti, errori o test saltati. Le riesecuzioni non aumentano il totale. Nessuna modifica applicativa, migrazione, dipendenza o commit introdotti durante questo collaudo.

| Esecuzione | Superati | Fallimenti/errori | Saltati | Durata |
| --- | ---: | ---: | ---: | --- |
| Backend attuale, venv del progetto, PostgreSQL isolato, embedding reale offline | 882 | 0 | 0 | 709,98 s |
| Backend da snapshot corrente, venv appena creato, DB appena migrato e popolato | 882 | 0 | 0 | 558,51 s |
| Frontend da snapshot corrente, `npm ci` con node_modules inizialmente assente | 173 | 0 | 0 | 43,78 s |

Typecheck, lint senza warning e build frontend: **superati**. Installazione Python pulita, `pip check`, albero npm, migrazioni da zero, downgrade/upgrade, seed idempotente e indice vettoriale offline: **superati**. Flusso HTTP integrato attraverso il proxy Vite: **superato**, con componenti reali e provider testuale/multimodale simulati.

I due XML backend contengono esattamente gli stessi 882 identificativi di test; tutti i 173 identificativi frontend sono distinti. I fingerprint delle 16 tabelle applicative nel DB appena popolato coincidono prima e dopo l'intera seconda suite. Le durate risentono dell'installazione e delle altre verifiche concorrenti: non costituiscono un benchmark di produzione.

**Nessun bloccante funzionale confermato nei controlli conclusi.** Restano da eseguire il collaudo visuale nel browser e la valutazione qualitativa dei modelli remoti con dati sintetici. Il browser è stato effettivamente tentato: host browser e pipe nativa risultano indisponibili. Non si dichiara un collaudo UI completo o una prova di qualità Groq reale.

## Ambiente, isolamento ed evidenze

| Componente | Ambiente effettivo |
| --- | --- |
| Snapshot verificato | 205 file tracciati, copiati dal working tree inizialmente pulito; riferimento Git `03c4148a11efd4e4b026763af707e5c9586c5d50` |
| Sistema | Windows, PowerShell; Python 3.11.9, Node 24.14.1, npm 11.11.0 |
| Snapshot / nuovo venv | `.cache/delivery-verification/checkout` / `.cache/delivery-verification/venv` |
| PostgreSQL | `postgres:16`, versione effettiva 16.16, progetto Compose `travel-final-verify`, loopback **15433** |
| Docker / Compose | 27.3.1 / 2.30.3-desktop.1 |
| Volume separato | `travel-final-verify_postgres_data`, conservato |
| Prima suite backend | DB di collaudo preesistente `travel_verify` |
| Bootstrap e seconda suite | Nuovo DB `travel_delivery_20261208` |
| HTTP end-to-end | Nuovo DB `travel_delivery_http_20261208`, clonato dal catalogo appena popolato prima dell'avvio della seconda suite |
| Server HTTP temporanei | Backend 58000; Vite/proxy 15173; avvio applicazione normale 58001, tutti su loopback |
| Chroma | Nuovo indice `.cache/delivery-verification/vector_data`; gli indici temporanei dei test rimangono separati |
| Embedding | MiniLM multilingue fissato alla revisione configurata; cache locale già disponibile, CPU, 384 dimensioni, coseno |

Nessun test ha usato il PostgreSQL di sviluppo sulla porta 5433. Nessuna conversazione privata è stata letta dal DB o trasmessa a Groq. Le configurazioni dei test impongono host/porta/nome DB consentiti, chiave Groq vuota e modalità offline Hugging Face/Transformers. Le uniche scritture riguardano database e cartelle di collaudo. Le fixture PostgreSQL verificano inoltre il ripristino dei fingerprint delle tabelle dopo le proprie operazioni.

L'installazione Python parte da un venv nuovo; riutilizza cache di pacchetti/wheel pubblici, senza copiare site-packages. `npm ci --offline --no-audit --no-fund` installa 246 pacchetti senza copiare node_modules e senza force/legacy-peer-deps. Il modello embedding è caricato dalla cache esistente: **il primo download in cache vuota non è stato ripetuto in questa sessione**; era stato verificato nel collaudo del 7 dicembre.

Evidenze locali ignorate da Git:

- `.cache/delivery-root-backend.xml`: prima suite completa.
- `.cache/delivery-verification/backend-tests-fresh.xml`: seconda suite completa.
- `.cache/delivery-verification/frontend-tests.xml`: suite Vitest.
- `.cache/delivery-verification/audit.json`, `static-audit.json`, `schema-audit.json`: inventario, hash, parsing, import e schema.
- `.cache/delivery-verification/bootstrap-results.json`: schema e fingerprint del seed.
- `.cache/delivery-verification/final-results.json`: confronto identificativi JUnit e fingerprint dopo la suite completa.
- `.cache/delivery-verification/installed-versions.json`, `dependency-differences.json`, `npm-tree.json`: dipendenze effettivamente risolte.
- `.cache/delivery-verification/checkout/http-results.json`: gruppi di verifiche HTTP; log e harness temporanei nella stessa copia isolata.

Gli harness temporanei non sono parte della consegna. Per un nuovo clone, la suite tracciata e i comandi riproducibili sotto costituiscono la verifica disponibile al valutatore. Configurazioni e token temporanei restano esclusi da Git e non sono riportati nel documento.

## Installazione, dipendenze, migrazioni e dati

| Verifica realmente eseguita | Risultato |
| --- | --- |
| Nuovo venv con Python 3.11.9 e installazione da `backend/requirements-dev.txt` | Completata, exit code 0 |
| `pip check` nel nuovo ambiente | Nessuna dipendenza incompatibile |
| Corrispondenza versioni dichiarate/installate | Tutti i 48 pacchetti fissati, compreso pytest, corrispondono |
| Nuove dipendenze immagini | Pillow 13.0.0 e python-multipart 0.0.34 installati; upload/decodifica/normalizzazione esercitati |
| SDK Groq e output strutturato | SDK installato esercitato tramite MockTransport; JSON schema testuale e JSON mode multimodale verificati senza rete |
| `npm ls --all --json --offline` | Exit code 0, nessun problema nell'albero |
| Alembic da DB vuoto | `d90dd8a15d6a` → `f024fad89293 (head)` |
| Downgrade completo | Rimane solo `alembic_version`; successivo upgrade completo riuscito |
| Drift | `alembic check` positivo prima/dopo bootstrap e dopo il flusso HTTP, con confronto tipi e server default abilitato |
| Ispezione schema rispetto a Base.metadata | **16 tabelle applicative, 21 FK, 26 CHECK, 9 UNIQUE, 28 indici**; nomi CHECK, colonne UNIQUE, destinazioni/ondelete FK e definizioni degli indici corrispondono; anche le 26 espressioni CHECK sorgenti coincidono tra ORM e migrazioni |
| Seed relazionale | 109.735 righe di catalogo; seconda esecuzione zero inserimenti, fingerprint identici |
| Primo indice Chroma nel percorso nuovo | 150 attività indicizzate con embedding reale offline |
| Seconda sincronizzazione | 150 attività, 0 aggiornate, 0 rimosse |

Il seed usa `--seed 42 --start-date 2026-12-05`, intervallo `[2026-12-05, 2027-12-05)`: 5 nazioni, 15 città, 15 aeroporti, 36.500 voli, 50 hotel, 18.250 disponibilità hotel, 150 attività e 54.750 disponibilità attività. Nessun `create_all()` usato per il bootstrap: lo schema proviene dalle migrazioni.

Le dipendenze dirette sono fissate; manca un lock completo con hash delle transitive Python. Rispetto al venv del progetto, il nuovo ambiente risolve `httpcore2` e `httpx2` 2.18.1 anziché 2.18.0, `regex` 2026.12.6 anziché 2026.12.2; pip è 24.0 anziché 26.3. Queste differenze sono registrate e sottoposte alla seconda suite. Il lockfile npm è invece presente e utilizzato.

Anche il tag Docker `postgres:16` è aggiornabile nel tempo. L'immagine effettivamente esercitata ha ID `sha256:ce81150802644ddfac1db4da9e63be6f2a3818aa6ee98a7a28838aeea65dc37a`; nessun pin o manifest è stato modificato in questa fase.

Durante l'installazione pip è comparso un errore non fatale di compilazione bytecode in `torch/testing/_internal/py312_intrinsics.py`, che contiene sintassi Python 3.12. Pip ha comunque concluso con exit code 0; `pip check`, import del modello, indicizzazione e test CPU reali sono i controlli funzionali della compatibilità su Python 3.11. Non sono state modificate dipendenze per eliminare questo messaggio interno ai test di PyTorch.

Non è stato eseguito un audit aggiornato e completo delle vulnerabilità delle dipendenze: compatibilità e corretta risoluzione non equivalgono a certificazione di assenza di CVE.

## Integrazione e nuove funzionalità

Le etichette nucleo/estensione indicano il perimetro del progetto richiesto, non sostituiscono il confronto con un eventuale testo originale della challenge non presente tra i file tracciati.

| Funzionalità | Evidenza realmente eseguita | Esito / limite |
| --- | --- | --- |
| Nucleo: autenticazione, sessione e risorse utente | Registrazione/login/profilo HTTP tramite Vite, JWT e Vitest route/sessione | Verificato; logout client, senza refresh/revoca server-side |
| Nucleo: raccolta preferenze, budget e validazione | Suite conversazionale/budget; HTTP progressivo, singolo viaggiatore, cambio partecipanti, per persona/totale | Verificato; prezzi, quantità e validazioni restano deterministici |
| Nucleo: planner e generazione REST | Endpoint, planner puro, integrazione PostgreSQL e HTTP con tre proposte; somme Decimal, date, voli, hotel, attività e budget controllati | Verificato; non dimostra ottimo globale della ricerca |
| Nucleo: persistenza, selezione, conferma e dashboard | HTTP con proposte obsolete, nuovi ID, selezione senza consumo stock, sì generico rifiutato, conferma letterale e replay idempotente | Verificato; prenotazioni simulate nel catalogo locale |
| Estensione RAG | Un test esplicito con modello CPU reale: tre query italiane, filtri, 384D, persistenza Chroma e planner; HTTP con `semantic_status=applied` | Verificato offline; nessuna inferenza remota |
| Storico persistente | 24 test dedicati più flussi API/UI; paginazione su coppia timestamp/ID, pari timestamp, nuovi turni e recupero dopo riavvio del processo HTTP reale | Verificato; legacy senza messaggi non inventa trascrizioni |
| Upload e interpretazione immagini | 14 test validazione, 18 provider, 23 API e 25 frontend; PNG sintetico → normalizzazione JPEG → vision simulata, nessuna scrittura prima della revisione | Verificato; riconoscimento visivo del modello remoto da valutare manualmente |
| Modifica transazionale prenotazioni | 32 test lifecycle e 37 PostgreSQL/API, oltre a frontend e HTTP: stesso booking ID, nuove proposte/conferma, annullamento anche naturale | Verificato; originale mantenuto fino al successo atomico |
| Conferme fallite nella modifica | Prezzo alterato e poi ripristinato nel solo DB HTTP: vecchia selezione/codice non tornano validi, nuovi ID e nuova conferma necessari | Verificato; stock e prenotazione originale preservati sul fallimento |
| Naturalezza conversazionale | 42 test mirati, schema/transport SDK, risposte informative, aeroporti da catalogo, massimo tre gruppi di domande e fallback | Contratti e fallback verificati; qualità linguistica reale non misurata con i mock |
| Ultimi otto messaggi | Nel flusso HTTP, contesto del provider confrontato esattamente con gli ultimi otto messaggi persistiti; test su autorità JSONB e storia non attendibile | Verificato; storico aggiuntivo non sovrascrive le preferenze autorevoli |
| Risposte ai chiarimenti | 77 test mirati e casi API: `3`, `3 giorni`, `tre giorni`, `una settimana`, `3 notti`, altri campi; HTTP con valore/quote omessi dal provider | Verificato: acquisizione deterministica, stato persistito e nessun loop di durata |
| Frontend integrato | 173 Vitest: storico, recupero, immagini/revisione, modifiche, vecchi ID bloccati, nuove proposte abilitate, riquadro Da chiarire senza duplicazioni | Verificato in jsdom; rendering browser non eseguito |

Il flusso HTTP usa FastAPI/Uvicorn, autenticazione, catalogo PostgreSQL, planner, Chroma e proxy Vite reali. Sono sostituiti esclusivamente provider testuale/multimodale e relativa formulazione/presentazione. Un successivo avvio di `app.main:app` normale, senza simulatore e senza chiave Groq, verifica health, letture autenticate e risposta sicura `not_configured`, senza aggiungere messaggi incompleti.

Le sonde HTTP sono verifiche aggiuntive, **non** nuovi casi conteggiati nei 1.055 test.

## Atomicità, concorrenza e isolamento

La suite PostgreSQL esercita realmente transazioni, lock e richieste concorrenti:

- Concorrenza sui messaggi: un vincitore e un conflitto 409, senza perdita di aggiornamenti o coppie di messaggi parziali.
- Timestamp dello storico assegnati dopo il lock di conversazione; ordine monotono anche con inizio transazioni invertito e precedente timestamp nel futuro. ID come discriminante dei pari timestamp; cursori senza salti/duplicati nei casi esercitati.
- Conferme duplicate idempotenti; competizione per stock condiviso senza overbooking; delta netto nella modifica e riuso delle risorse già prenotate.
- Fallimenti dopo aggiornamenti inventario, persistenza storico o commit: rollback coerente di booking, disponibilità e stato.
- Invalidazione della conferma sotto lock/CAS; generazione, conferma o annullamento concorrenti non possono ripristinare una selezione fallita o sovrascrivere l'aggiornamento vincente.
- Analisi immagine concorrente a un normale turno/selezione: risultato scartato come obsoleto senza interferire con lo stato autorevole.
- Ownership e risposte 404 uniformi per conversazioni, cursori, immagini, itinerari, prenotazioni e modifica. Il secondo utente del flusso HTTP non accede alle risorse del primo.
- Frontend: logout, cambi conversazione, risposte tardive e recupero dopo errore non ripristinano dati di un'altra sessione o vecchie conferme.

Le sessioni SQL vengono rilasciate prima delle chiamate ai provider, come verificato dalle fixture. Queste prove coprono le race implementate; non sono un penetration test, un load test o una dimostrazione formale di tutte le possibili interleaving.

## Audit Git e configurazioni dei modelli

Audit dei **205 file attualmente tracciati**, con hash dello snapshot, scansione dei contenuti e confronto con i segreti locali senza stamparli:

- Nessun `.env` reale, chiave locale rilevata, firma di token ricercata o chiave privata nei contenuti tracciati.
- Nessun ZIP, venv, node_modules, bytecode, cache, database, indice vettoriale o build tracciato.
- Nessuna corrispondenza dei segreti locali o temporanei nel bundle frontend appena generato; nessun sorgente tracciato cambiato rispetto allo snapshot durante le prove.
- Nessun percorso `.env`, `*.pem`, `*.key` nella ricerca per nomi nella cronologia Git. Non è una scansione esaustiva di ogni possibile segreto in ogni blob storico.
- Parsing AST positivo per tutti i **126 file Python tracciati**; **118 import relativi frontend** risolti senza discrepanze di maiuscole/minuscole.
- Restano tre percorsi personali soltanto in esempi documentali: `backend/app/services/MESSAGE_HISTORY.md:220`, `frontend/README.md:54` e `:61`. Non sono percorsi runtime; rinviati alla successiva revisione documentale richiesta.

Configurazioni coerenti tra `Settings`, `.env.example`, factory dei provider e richieste SDK simulate:

| Componente | Modello / contratto |
| --- | --- |
| Estrazione, formulazione conversazionale e presentazione | `GROQ_MODEL`, default `openai/gpt-oss-20b`; override `openai/gpt-oss-120b` verificato; output JSON schema strict |
| Interpretazione immagini | `GROQ_VISION_MODEL`, default `qwen/qwen3.8-27b`; provider separato, JSON mode e validazione Pydantic |
| Embedding locale | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, revisione `e8f8c211226b894fcb81acc59f3b34ba3efd5f42` |

La documentazione ufficiale consultata l'8 dicembre conferma il supporto dei modelli GPT-OSS allo schema strutturato e di Qwen all'input immagini/JSON mode: [Structured Outputs](https://console.groq.com/docs/structured-outputs), [Images and Vision](https://console.groq.com/docs/vision). Non sono stati verificati quote, autorizzazioni dell'account, disponibilità effettiva o qualità di risposte tramite chiamate reali. Nessun modello è stato cambiato durante il collaudo.

La configurazione locale effettiva seleziona GPT-OSS **120B** e Qwen **3.8 27B**, coerentemente con gli override supportati; per l'embedding usa i default di Settings. Sono stati letti soltanto i nomi dei modelli per questo controllo, senza riportare chiavi.

## Comandi eseguiti e riproducibilità

`PY` indica il Python 3.11 del venv scelto. Per il bootstrap e la seconda suite è quello del venv nuovo; i comandi backend vengono eseguiti dalla directory backend dello snapshot con configurazione di collaudo esplicita, chiave Groq vuota e DB consentito.

```text
PY -m venv .cache/delivery-verification/venv
PY_FRESH -m pip install -r backend/requirements-dev.txt --find-links CACHE_WHEELS --disable-pip-version-check --quiet
PY_FRESH -m pip check
PY_FRESH -m alembic upgrade head
PY_FRESH -m alembic current
PY_FRESH -m alembic check
PY_FRESH -m alembic downgrade base
PY_FRESH -m alembic upgrade head
PY_FRESH -m scripts.seed_database --seed 42 --start-date 2026-12-05
PY_FRESH -m scripts.seed_database --seed 42 --start-date 2026-12-05
PY_FRESH -m scripts.seed_vector_database
PY_FRESH -m scripts.seed_vector_database
PY -m pytest -q --tb=short --junitxml=REPORT.xml
PY_FRESH -m pytest -q --tb=short --junitxml=REPORT_FRESH.xml
npm.cmd ci --offline --no-audit --no-fund
npm.cmd test -- --reporter=default --reporter=junit --outputFile=REPORT_FRONTEND.xml
npm.cmd run typecheck
npm.cmd run lint
npm.cmd run build
npm.cmd ls --all --json --offline
```

Le installazioni avvengono dalla root; Alembic, seed e pytest da backend; i comandi npm da frontend. Nei comandi reali i percorsi dei requirements e degli XML sono adattati alla directory corrente. `CACHE_WHEELS` rappresenta `.cache/final-verification/wheels`; il log di installazione e le versioni risolte rimangono locali. Le due suite impostano `RUN_REAL_EMBEDDINGS=1`, `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, percorsi cache/Chroma isolati e Groq vuoto.

Per il container è stato eseguito, con `POSTGRES_PORT=15433` nell'ambiente:

```text
docker compose -p travel-final-verify --env-file .cache/final-verification/docker.env -f .cache/final-verification/checkout/docker-compose.yml up -d --wait postgres
```

È una configurazione di collaudo preesistente e separata; lo schema applicativo e tutti i test provengono dallo snapshot corrente. I nuovi DB sono creati esplicitamente solo in questo container. La porta Vite storica 55173 è risultata inclusa nelle esclusioni Windows 55129–55228 (`EACCES`); usata 15173. L'avvio iniziale fallito è un vincolo dell'ambiente, risolto senza modifiche applicative. Il backend temporaneo residuo è stato chiuso prima del nuovo tentativo.

Per un nuovo clone sul computer del valutatore:

1. Usare Python **3.11** esplicitamente e Node conforme agli engines dichiarati (qui provato Node 24). Creare un nuovo venv e installare `backend/requirements-dev.txt`; verificare `pip check`. Il Python globale di questa macchina non è quello usato dal progetto.
2. Copiare `.env.example` soltanto se `.env` non esiste; generare password PostgreSQL e chiave JWT casuali, senza riportarle nei log. Lasciare Groq vuoto per i test simulati. Per istanze parallele usare porta libera, nome progetto Compose e volume separati; non riusare i dati di sviluppo.
3. Avviare PostgreSQL, applicare `alembic upgrade head`, verificare `current` e `check`; popolare il catalogo con seed/data sopra per riprodurre le fixture. Per demo future controllare la copertura temporale del catalogo, che non è infinita.
4. In una cache inizialmente vuota, consentire il primo download pubblico con `PY -m scripts.seed_vector_database --download-model`; quindi eseguire indice e test offline. Servono rete al primo download, spazio disco per PyTorch/modello e una CPU compatibile. Questo collaudo non ha simulato un modello assente scaricandolo nuovamente.
5. Da frontend eseguire `npm ci`, test, typecheck, lint e build. L'opzione offline richiede una cache npm già popolata; su un computer nuovo usare l'accesso al registry.
6. Eseguire pytest contro un **DB di test dedicato già migrato e seeded**, con opt-in embedding reale e cache configurata. Non lanciare la suite con scritture sul DB di sviluppo. Le fixture sostituiscono i provider; non occorre una chiave Groq.
7. Per la demo avviare `uvicorn app.main:app --host 127.0.0.1 --port 8000` e `npm run dev`. Il proxy Vite usa `API_PROXY_TARGET`, default 8000. Configurare una chiave Groq soltanto per la prova manuale con dati sintetici; mai variabili segrete `VITE_*`.

Linux/macOS non sono stati eseguiti; i controlli statici sui percorsi non equivalgono a una matrice multipiattaforma. Per una pubblicazione reale servono configurazione HTTPS/reverse proxy/fallback SPA e ulteriori verifiche operative. `/health` verifica la risposta del processo, non la readiness completa di DB/modelli.

## Verifiche manuali residue

**Browser reale, non eseguito per indisponibilità dello strumento:** registrazione/login/logout, refresh e riapertura dello storico, scorrimento/paginazione senza salti visivi, tastiera/focus, viewport mobile, drag & drop e file picker, anteprima/rimozione/analisi/revisione immagine, selezione/conferma/modifica/annullamento, recupero da rete interrotta. I relativi comportamenti hanno copertura automatica jsdom/API, senza attestazione visuale.

**Provider remoto, volutamente non eseguito:** con account di collaudo e dati sintetici verificare entrambi i modelli testuali configurabili, qualità delle risposte informative, riferimenti ai messaggi precedenti, chiarimenti brevi, correzioni, nomi comuni degli aeroporti e immagini prive di dati personali. Verificare anche quote, timeout e accesso al modello multimodale. Non usare conversazioni private del progetto.

**Conformità originale:** confrontare questa matrice con il testo ufficiale della challenge prima di dichiarare soddisfatti tutti i requisiti obbligatori/opzionali. Pagamenti, fornitori reali, deploy pubblico e cancellazione della prenotazione originale non sono attestati da questo collaudo.

## Chiusura e classificazione

Bloccanti funzionali confermati: **nessuno**. Nessun intervento correttivo sul codice necessario. Limiti rilevanti per l'attestazione finale: browser reale, qualità/accesso Groq reale, piattaforme diverse da Windows e confronto con i requisiti originali. Dipendenze Python transitive senza lock completo e finestra finita del catalogo limitano la riproducibilità futura; l'installazione corrente è stata realmente esercitata.

I processi Uvicorn/Vite creati dagli harness sono stati arrestati, compreso il backend rimasto dal primo tentativo sulla porta esclusa. Verificati assenti i PID registrati e i listener su 58000, 58001 e 15173. Anche le sessioni pytest sono terminate.

Eseguito `docker compose -p travel-final-verify --env-file .cache/final-verification/docker.env -f .cache/final-verification/checkout/docker-compose.yml stop postgres`. Stato finale del container: **exited**; volume **travel-final-verify_postgres_data conservato**, con i DB di prova. Nessun `down -v`, rimozione di volumi o arresto di processi/container di sviluppo. Le evidenze locali ignorate restano disponibili per revisione.

Solo questo report viene aggiornato tra i file tracciati. README e documentazione architetturale definitiva rimangono invariati; nessun commit effettuato.
