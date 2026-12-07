# Verifica finale temporanea — Travel AI Assistant

Data: 7 dicembre 2026. Documento di collaudo, non documentazione architetturale definitiva.

## Esito e perimetro

La copia isolata ha superato **601 test backend distinti**, senza fallimenti,
errori o test saltati, e **107 test frontend distinti**: **708 complessivi**.
Il numero non somma le riesecuzioni né le sonde temporanee descritte sotto.
Sono stati esercitati PostgreSQL, migrazioni, seeding, embedding, Chroma e un
flusso HTTP completo con il solo provider LLM sostituito da un simulatore.

**Non è stato completato un collaudo UI nel browser**: il collegamento al browser
e la pipe nativa di computer-use non sono disponibili in questa sessione.
Non sono stati introdotti framework E2E. Il funzionamento del provider Groq reale
rimane da verificare manualmente; nessuna sua chiave è stata usata nei test.

L'installazione Python in un ambiente completamente nuovo è riuscita. Sono stati
ripetuti `pip check`, migrazione da database vuoto e seeding idempotente con il
nuovo venv. Anche la seconda suite completa ha superato **601 test**, utilizzando
il modello nella cache appena scaricata. I due XML JUnit contengono esattamente
gli stessi 601 identificativi di test: le riesecuzioni non aumentano il totale.

| Suite / ambiente | Distinti | Superati | Falliti/errori | Saltati |
| --- | ---: | ---: | ---: | ---: |
| Backend, venv di sviluppo e DB isolato | 601 | 601 | 0 | 0 |
| Backend, nuovo venv e nuovo DB | 601 (stessi test) | 601 | 0 | 0 |
| Frontend, installazione pulita da lockfile | 107 | 107 | 0 | 0 |
| Totale distinto | **708** | **708** | **0** | **0** |

La prima suite backend ha impiegato 301,02 secondi; la seconda 265,32 secondi.
L'ultima suite frontend ha impiegato 21,97 secondi. Typecheck, lint senza warning,
build e `git diff --check` sono positivi. Le sonde HTTP non sono conteggiate come
ulteriori casi pytest/Vitest.

## Ambiente e isolamento

| Componente | Ambiente effettivamente utilizzato |
| --- | --- |
| Sistema | Windows, PowerShell; esecuzione Linux/macOS non provata |
| Python | 3.11.9 nel venv del progetto; il comando globale `python` indica invece 3.14.3 |
| Node / npm | 24.14.1 / 11.11.0, compatibili con gli engines dichiarati |
| Docker / Compose | 27.3.1 / 2.30.3 |
| PostgreSQL isolato | Immagine `postgres:16`, progetto Compose `travel-final-verify`, loopback 55433 |
| Volumi | `travel-final-verify_postgres_data`, separato dal volume di sviluppo |
| Database | `travel_verify` per il primo pytest; `travel_e2e` per HTTP; `travel_fresh` per bootstrap e pytest nel nuovo venv |
| Copia | `.cache/final-verification/checkout`, copiata dai file effettivamente tracciati da Git |
| Backend E2E | FastAPI/Uvicorn reale, loopback 58000 |
| Frontend | React/Vite reale, loopback 55173, proxy verso 58000 |
| Chroma | `vector_data` della copia isolata; un secondo indice `vector_fresh` per la prima installazione del modello |
| Modello | MiniLM multilingue, revisione fissata in configurazione, CPU, vettori 384D/coseno |

La copia riproduce i file tracciati e le correzioni di configurazione di questa
fase, senza importare `.env`, node_modules, indice o dati di sviluppo. Le nuove
credenziali PostgreSQL e JWT sono generate casualmente e restano soltanto nei
file locali ignorati da Git. Nessun segreto è riportato qui.

PostgreSQL di sviluppo su 5433 non è stato usato per test con scritture: è stato
letto per salvare un fingerprint delle 15 tabelle, contenenti 109.945 righe.
Il fingerprint finale coincide con quello iniziale: **nessuna modifica alle
righe delle 15 tabelle di sviluppo**. Sono stati verificati anche 20 FK, 24 CHECK,
9 UNIQUE e revisione `d90dd8a15d6a`. I volumi non vengono eliminati.
I server temporanei sono stati arrestati; il container di verifica è stato fermato
con `compose stop`, conservando il volume e i tre DB per eventuale revisione.
Il container di sviluppo rimane attivo sulla sua porta originale.

## Audit del repository

- **175 file tracciati** esaminati tramite inventario Git, scansione dei contenuti,
  configurazioni e dipendenze; la revisione funzionale è supportata dalla suite.
- Nessun `.env` reale, venv, node_modules, bytecode, archivio ZIP, database locale,
  indice vettoriale o build risulta tracciato.
- Nessuna corrispondenza delle chiavi locali attuali o delle firme ricercate di
  token/chiavi private nei file tracciati. Non sono stati stampati i valori.
- La ricerca nella cronologia per `.env`, `*.pem`, `*.key` non ha prodotto percorsi.
  Non è una scansione esaustiva di ogni segreto in ogni blob storico e non
  costituisce una certificazione di sicurezza. La cronologia non è stata riscritta.
- I soli percorsi personali assoluti rilevati sono negli esempi Windows di
  `frontend/README.md:51` e `:58`; non sono usati a runtime. Rimangono da sostituire
  nella successiva fase di documentazione richiesta dall'utente.
- I percorsi runtime di indice, cache e `.env` usano `Path` e la root del progetto;
  Alembic usa `%(here)s` e separatori del sistema operativo.
- Le versioni backend fissate in `requirements.txt` coincidono con quelle del
  venv di sviluppo; `pip check` non rileva dipendenze incompatibili.
- Tutti i 104 file Python tracciati superano il parsing AST; nessun import relativo
  frontend punta a un nome con maiuscole/minuscole incoerenti. Questa verifica
  statica non sostituisce un'esecuzione su Linux/macOS.
- Il lockfile npm è tracciato e `npm ci --offline` ha installato **246 pacchetti**
  in una cartella node_modules inizialmente assente, senza force/legacy-peer-deps.
- Il backend non ha un lockfile completo delle dipendenze transitive: una nuova
  risoluzione può scegliere versioni transitive diverse. È un limite alla
  riproducibilità futura, non un motivo per modificare versioni alla cieca.
  Nel nuovo venv `httpx2`, `httpcore2` e `regex` sono effettivamente più recenti;
  la suite completa è comunque passata. Anche la versione pip differisce.
  Le versioni risolte sono salvate in `fresh-installed-versions.json` temporaneo.
- `backend/app/init.py` è un file vuoto; l'app funziona come namespace package.
  Non è stato rimosso o rinominato senza una necessità funzionale.
- Il README generale è molto breve e la documentazione delle fasi è distribuita
  nel backend e nel frontend. Non sono stati riscritti i documenti definitivi.

## Correzioni strettamente necessarie

| File | Problema individuato | Correzione |
| --- | --- | --- |
| `docker-compose.yml` | Nome container globale e porta fissa ostacolavano istanze isolate | Rimosso `container_name`; porta letta da `POSTGRES_PORT`, default locale 5433; progetti/volumi separabili |
| `docker-compose.yml`, `.env.example` | Password d'esempio facilmente utilizzabile senza sostituzione; variabili Compose non obbligatorie | Password d'esempio vuota; DB, utente e password obbligatori in Compose; segreti locali casuali |
| `.gitignore` | Varianti root come `.env.production` potevano essere aggiunte accidentalmente | Ignorate `.env.*`, mantenendo gli esempi tracciabili |
| `frontend/vite.config.ts`, `frontend/.env.example` | Proxy fisso su 8000 impediva lo stack isolato su 58000 | `API_PROXY_TARGET` letto soltanto nella configurazione Vite; default invariato, nessuna variabile segreta nel bundle |

Nessuna modifica a ORM, migrazione, dataset, planner, servizi, autenticazione,
prenotazioni o test esistenti. Nessun refactoring esteso e nessun commit.
Il controllo TypeScript ha inizialmente segnalato l'importazione di `loadEnv`
dal modulo sbagliato: corretta usando l'export di `vite`, poi typecheck/lint/build
rieseguiti con esito positivo. Nessun test è stato indebolito.

## Installazione e dati: risultati effettivi

| Passo | Risultato osservato |
| --- | --- |
| Creazione nuovo venv Python | Riuscita con Python 3.11.9 |
| Installazione backend offline | Non riuscita: wheel Alembic non disponibile tramite il tentativo senza indice |
| Accesso pubblico PyPI | Riuscito fuori dal sandbox; le esecuzioni ristrette restituivano `No matching distribution found`, che non dimostra l'inesistenza della versione |
| Installazione completa nel nuovo venv | Riuscita da requirements-dev; successivo `pip check` positivo |
| Configurazione | `.env` temporanei generati con segreti casuali, Groq vuoto |
| Docker Compose | Configurazione valida; nuovo container healthy, porta e volume separati |
| Migrazione | Applicata da database vuoto fino a `d90dd8a15d6a (head)` |
| Drift ORM | `alembic check`: `No new upgrade operations detected` |
| Seed relazionale | 109.735 righe nel catalogo nuovo; seconda esecuzione con zero inserimenti |
| Embedding già disponibile | Modello reale caricato in modalità offline |
| Primo download embedding | Riuscito con cache nuova e revisione fissata, senza token HF; nessuna richiesta Groq |
| Indice iniziale | 150 attività indicizzate; seconda sincronizzazione: 0 aggiornate, 0 rimosse |
| Secondo indice da zero | 150 attività nel percorso separato `vector_fresh`, usando il modello appena scaricato |
| Backend e frontend | Avviati sulle porte isolate; richieste HTTP transitate anche dal proxy Vite |
| Frontend da node_modules vuoto | `npm ci --offline`, test, typecheck, lint e build riusciti |
| App normale nel nuovo venv | Uvicorn `app.main:app` avviato anche senza simulatore LLM; health, JWT e lettura booking verificati |
| Preview build | HTML SPA, asset JS e proxy verso l'app normale serviti correttamente su 55174; non è una prova di rendering browser |

Seed verificato: `--seed 42 --start-date 2026-12-05`, intervallo
`[2026-12-05, 2027-12-05)`. Catalogo: 5 nazioni, 15 città, 15 aeroporti,
36.500 voli, 50 hotel, 18.250 disponibilità hotel, 150 attività e 54.750 slot.
Il secondo seed non ripristina disponibilità consumate o prezzi modificati.

Il download del modello ha emesso soltanto un avviso Windows sulla mancanza di
symlink: la cache funziona copiando i file, con maggiore uso del disco. Non sono
stati cambiati permessi o impostazioni del sistema operativo.

## Comandi eseguiti

`PYTHON_ROOT` indica l'eseguibile del venv di sviluppo; `PYTHON_FRESH` quello del
venv temporaneo. I percorsi assoluti della macchina e i valori privati sono omessi.
I comandi backend sono stati eseguiti dalla directory backend della copia isolata.

```text
git status --short
git ls-files -z
git log --all --format= --name-only -- .env *.pem *.key
git check-ignore .env .env.production .cache/final-verification/docker.env frontend/.env.local
git ls-files --error-unmatch .env.example frontend/.env.example
git diff --check
python --version; PYTHON_ROOT --version; node --version; npm --version
docker --version; docker compose version; docker ps; docker image ls postgres
PYTHON_ROOT -m pip check
PYTHON_ROOT -m venv .cache/final-verification/fresh-venv
PYTHON_FRESH -m pip install --no-index -r backend/requirements-dev.txt
PYTHON_FRESH -m pip --isolated download --no-deps --index-url https://pypi.org/simple alembic==1.20.1
PYTHON_FRESH -m pip --isolated install --index-url https://pypi.org/simple -r backend/requirements-dev.txt
docker compose -p travel-final-verify --env-file <env-privato> -f <compose-copia> config --quiet
docker compose -p travel-final-verify --env-file <env-privato> -f <compose-copia> up -d --wait postgres
docker exec travel-final-verify-postgres-1 createdb -U travel_verify travel_e2e
PYTHON_ROOT -m alembic upgrade head
PYTHON_ROOT -m alembic current
PYTHON_ROOT -m alembic check
PYTHON_ROOT -m scripts.seed_database --seed 42 --start-date 2026-12-05
PYTHON_ROOT -m scripts.seed_database --seed 42 --start-date 2026-12-05
PYTHON_ROOT -m scripts.seed_vector_database
PYTHON_ROOT -m scripts.seed_vector_database
PYTHON_ROOT -m scripts.seed_vector_database --download-model
RUN_REAL_EMBEDDINGS=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHON_ROOT -m pytest -q --junitxml=<xml-temporaneo>
npm ci --offline --no-audit --no-fund
npm test
npm run typecheck
npm run lint
npm run build
API_PROXY_TARGET=http://127.0.0.1:58000 npm run dev -- --port 55173
POSTGRES_DB=travel_e2e PYTHON_ROOT verify_server.py
POSTGRES_DB=travel_e2e PYTHON_ROOT verify_http.py
POSTGRES_DB=travel_e2e PYTHON_ROOT verify_failures.py
PYTHON_FRESH -m pip check
POSTGRES_DB=travel_fresh PYTHON_FRESH -m alembic upgrade head
POSTGRES_DB=travel_fresh PYTHON_FRESH -m alembic current
POSTGRES_DB=travel_fresh PYTHON_FRESH -m alembic check
POSTGRES_DB=travel_fresh PYTHON_FRESH -m scripts.seed_database --seed 42 --start-date 2026-12-05
POSTGRES_DB=travel_fresh PYTHON_FRESH -m scripts.seed_database --seed 42 --start-date 2026-12-05
POSTGRES_DB=travel_fresh PYTHON_FRESH -m scripts.seed_vector_database
RUN_REAL_EMBEDDINGS=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHON_FRESH -m pytest -q --junitxml=<xml-fresh>
POSTGRES_DB=travel_e2e PYTHON_FRESH -m uvicorn app.main:app --host 127.0.0.1 --port 58001 --no-access-log
API_PROXY_TARGET=http://127.0.0.1:58001 npm run preview -- --port 55174
docker compose -p travel-final-verify --env-file <env-privato> -f <compose-copia> stop
```

I comandi sono una trascrizione normalizzata: in PowerShell sono stati usati
`npm.cmd`, percorsi `Scripts/python.exe` e assegnazioni `$env:...`. Docker e i
download pubblici hanno richiesto l'esecuzione fuori dal sandbox. È stato usato
anche uno script temporaneo Python per inventario, confronti di versioni,
scansione dei segreti, copia dei file e fingerprint SQL in sola lettura.
Gli harness e le configurazioni private sono sotto `.cache/final-verification`.
La copia è stata confrontata byte per byte con tutti i 175 file tracciati finali.
XML originali: `.cache/backend-tests.xml` e
`.cache/final-verification/backend-tests-fresh.xml`; riepilogo deduplicato,
audit e fingerprint sono salvati nella cartella temporanea. La scansione dei
segreti è stata ripetuta anche su questo report e sul bundle di produzione.

## E2E realmente eseguito

Il server temporaneo importa l'app FastAPI effettiva e sostituisce **soltanto**
`GroqProvider.from_settings` con un provider a risposte strutturate deterministiche.
Autenticazione JWT/Argon2, validazione, planner, ricerca semantica, persistenza,
conferme e transazioni restano quelli dell'applicazione. Nessuna API pubblica o
opzione di bypass è stata aggiunta al prodotto.

- Registrazione, login e profilo tramite HTTP reale passando dal proxy Vite.
- Creazione conversazione e raccolta progressiva di nazione/mese/anno, poi
  aeroporto/durata/viaggiatori/importo/interessi; richiesta dei campi mancanti.
- Un viaggiatore con 1000 EUR e unità omessa: inferenza `total`, nessun chiarimento.
- Tre proposte complete; periodo marzo 2027, viaggiatori, voli andata/ritorno,
  tre notti, quattro attività e somme dei costi verificate, entro budget.
- RAG effettivamente `applied`, controllato nello stato privato JSONB; diagnostica
  interna non aggiunta alle risposte pubbliche.
- Richiesta equivalente: riutilizzo cache. Cambio a due viaggiatori: unità richiesta.
  Budget per persona: totale 2000 EUR; successivo budget complessivo: 1000 EUR.
- Rigenerazione: nuovi ID, vecchie proposte `superseded` e consultabili come tali.
- Budget insufficiente: risposta ordinaria con zero proposte e cause strutturate.
- Selezione: nessuna disponibilità decrementata. Conferma generica: insufficiente.
  Conferma letterale ricevuta dal server: prenotazione confermata e stato `booked`.
- Controllo esatto dei decrementi di posti sui due voli, camere per ciascuna notte
  e partecipanti per ciascuna attività, usando le righe PostgreSQL reali.
- Ripetizione della stessa conferma: stesso booking e nessun ulteriore decremento.
- Letture elenco e dettaglio prenotazioni: prezzo e conferma persistiti.
- Secondo utente: elenco vuoto e 404 per conversazione/prenotazione del primo.
- Arresto e riavvio del server: stesso JWT ancora valido, conversazione `booked`
  e dettaglio prenotazione recuperati dal database, senza memoria del processo.

La dashboard è verificata come contratto HTTP e nei test React con API simulate;
**non** come schermata effettivamente operata nel browser in questa sessione.
Logout e protezione delle route React sono verificati da Vitest, non dall'harness
HTTP: logout è una pulizia della sessione client, non un endpoint backend.

## Guasti e sicurezza della configurazione

| Scenario | Evidenza | Esito |
| --- | --- | --- |
| PostgreSQL irraggiungibile | Connessione reale verso una porta locale non in ascolto e POST registrazione | 503 con testo fisso, nessun URL SQL o parametro privato |
| Groq senza chiave | Provider reale e POST chat nell'app normale avviata nel nuovo venv | `not_configured`, HTTP 503 sicuro, nessuna richiesta esterna |
| JWT assente o debole | Dependency reale e richiesta login | 503, nessun token emesso |
| JWT scaduto | Token reale firmato ma già scaduto | 401 su `/auth/me` |
| Indice Chroma assente | Percorso nuovo senza collection e planner reale in transazione READ ONLY | Tre proposte e `fallback/index_unavailable` |
| Backend irraggiungibile dal frontend | Test client/API e flussi React con fetch simulato | Messaggi sicuri, recupero, nessun successo dedotto; UI reale da verificare manualmente |
| Concorrenza/atomicità | Test PostgreSQL di conferme, conflitti, inventario condiviso, rollback e messaggi concorrenti | Compresi nella suite completa passata |

`/health` attesta solo che il processo risponde: non è una readiness probe del DB
o del modello. Groq è opzionale all'avvio, JWT è necessario per autenticarsi.
Non sono presenti revoca server-side o refresh token: il logout elimina la
sessione client. Non si dichiara una validazione completa per deployment pubblico.

## Matrice di conformità

Non è presente nel repository il **testo originale della challenge**. La matrice
seguente copre le funzionalità indicate nella richiesta di questa fase; non può
certificare la conformità definitiva a requisiti originali non disponibili.
Le righe descrivono il perimetro MVP dichiarato, da considerare obbligatorio per
questa verifica. Lock completo, CI multipiattaforma e hardening pubblico sono
miglioramenti opzionali di questa fase; la challenge originale potrebbe porre
vincoli ulteriori, che qui non vengono presunti.

| Requisito da verificare | Implementazione / file | Endpoint | Evidenza e stato | Limite |
| --- | --- | --- | --- | --- |
| Registrazione e autenticazione | `core/security.py`, `services/auth_service.py`, `routers/auth.py` | `/api/v1/auth/register`, `/login`, `/me` | E2E HTTP e test auth: verificato | Logout client; niente refresh/revoca |
| Route protette e sessione | `AuthProvider.tsx`, `SessionGate.tsx`, `AppRoutes.tsx` | API con Bearer | Vitest: verificato | Browser reale non disponibile |
| Preferenze conversazionali | `conversation_service.py`, `preference_service.py` | POST conversations/ID/messages | Raccolta progressiva, ambiguità e regressioni: verificato | Comprensione Groq reale manuale |
| Budget singolo/per persona/complessivo | `preference_service.py`, `schemas/conversation.py` | Messaggi chat | E2E reale e `test_budget_inference.py`: verificato | Estrazione generale affidata al provider; regole budget deterministiche |
| LLM configurabile GPT-OSS 20B | `config.py`, `llm/groq_provider.py`, `llm/prompts.py` | Tramite chat | Configurazione e mock transport verificati | Nessun test della qualità del modello remoto |
| Generazione vincolata | `itinerary_planner.py`, `itinerary_service.py` | POST itineraries/generate; chat | Planner, integrazioni ed E2E: verificato | Ricerca limitata/euristica, non ottimo globale |
| RAG e database vettoriale | `rag/`, `semantic_search_service.py` | Integrato nel planner | Modello reale, primo download, indice e query: verificato | Dipende da modello/cache compatibile; fallback dichiarato |
| Persistenza conversazioni | `conversation_persistence_service.py`, repository, JSONB | GET/POST conversations | Recupero dopo restart: verificato | Trascrizione completa messaggi non persistita |
| Persistenza itinerari | `itinerary_persistence_service.py` | GET itineraries e dettaglio | Snapshot, superseded e ownership: verificato | Proposte non sono prenotazioni o riserve |
| Conferma prenotazione | `booking_service.py`, persistenza chat | POST messages | Generica rifiutata, letterale accettata: verificato | Prenotazione soltanto simulata |
| Atomicità e disponibilità | `booking_repository.py`, `booking_service.py` | Conferma chat | Stock esatto, idempotenza, race/rollback PostgreSQL: verificato | Nessun fornitore esterno |
| Dashboard e dettaglio | `BookingsPage.tsx`, `BookingDetailPage.tsx`, `BookingCard.tsx` | GET bookings e bookings/ID | HTTP reale + Vitest: verificato parzialmente | Collaudo grafico/browser manuale |
| Separazione utenti | Dependency auth e filtri repository | Risorse autenticate | Secondo utente, 404 uniformi: verificato | Non è un penetration test completo |
| Migrazioni riproducibili | `alembic/env.py`, migrazione iniziale | CLI Alembic | DB vuoto, head e drift: verificato | Schema/dataset non cambiati |
| Dati sintetici idempotenti | `scripts/seed_database.py` | CLI | Secondo passaggio zero inserimenti: verificato | Finestra dati finita; test dipendono dalle date del catalogo |
| Avvio e build frontend | `package-lock.json`, `vite.config.ts` | Proxy locale `/api` | Installazione pulita, test/typecheck/lint/build: verificato | In produzione serve un reverse proxy e fallback SPA |

Pagamenti reali, fornitori esterni, cancellazioni/modifiche delle prenotazioni,
deploy pubblico e ulteriori funzioni non sono stati implementati in questa fase.
La loro obbligatorietà o opzionalità va confrontata con il documento originale;
non vengono dichiarati requisiti soddisfatti se assenti.

## Procedura riproducibile per un nuovo clone

Usare Python **3.11** esplicitamente; il Python globale di questa macchina è diverso.
Su Windows: `py -3.11 -m venv .venv`; su POSIX: `python3.11 -m venv .venv`.
Nei comandi seguenti `PY` vale `.venv/Scripts/python.exe` su Windows oppure
`.venv/bin/python` su POSIX; `npm.cmd` evita la execution policy di PowerShell.

1. Dalla root: `PY -m pip install -r backend/requirements-dev.txt`, poi `PY -m pip check`.
2. Solo nel clone nuovo, senza `.env` esistente, eseguire questo Python per
   creare la configurazione senza mostrare i segreti:

   ```python
   from pathlib import Path
   import secrets
   path = Path('.env')
   content = Path('.env.example').read_text(encoding='utf-8-sig')
   content = content.replace('POSTGRES_PASSWORD=\n', 'POSTGRES_PASSWORD=' + secrets.token_urlsafe(32) + '\n')
   content = content.replace('JWT_SECRET_KEY=\n', 'JWT_SECRET_KEY=' + secrets.token_urlsafe(48) + '\n')
   # Il modo esclusivo rifiuta qualsiasi .env preesistente.
   with path.open('x', encoding='utf-8') as stream:
       stream.write(content)
   ```

3. `docker compose up -d --wait postgres`. Per una seconda istanza scegliere un
   altro `POSTGRES_PORT` nel suo `.env` e un altro nome progetto `-p`; non riusare
   il volume o il nome progetto dell'ambiente esistente.
4. Da backend: `PY -m alembic upgrade head`, `PY -m alembic current`, `PY -m alembic check`.
   Adattare `PY` al percorso del venv dalla nuova directory.
5. `PY -m scripts.seed_database --seed 42 --start-date 2026-12-05`, ripetere una
   volta per verificare zero inserimenti. Questa data riproduce il catalogo dei
   test; per una demo futura verificare prima la copertura temporale richiesta.
6. `PY -m scripts.seed_vector_database --download-model`; ripetere senza flag.
   Runtime e test offline richiedono poi il modello già presente in cache.
7. `PY -m uvicorn app.main:app --host 127.0.0.1 --port 8000`.
8. Da frontend: `npm ci`, copiare `.env.example` in `.env.local` solo se assente,
   poi `npm run dev`. Il proxy può essere cambiato con `API_PROXY_TARGET`.
9. Eseguire pytest con `RUN_REAL_EMBEDDINGS=1`, `HF_HUB_OFFLINE=1`,
   `TRANSFORMERS_OFFLINE=1`; eseguire `npm test`, `npm run typecheck`,
   `npm run lint`, `npm run build`.
10. Configurare una chiave Groq privata soltanto per la successiva prova manuale.
    Non inserire mai chiavi backend in variabili `VITE_*`.

La sintassi di assegnazione delle variabili cambia tra PowerShell e shell POSIX.
Questi passaggi POSIX sono istruzioni adattate dal codice portabile, **non** una
installazione Linux o macOS effettivamente eseguita.

## Checklist manuale rimanente: browser

Usare esclusivamente un ambiente di collaudo, verificando URL, porta e database
prima di confermare una prenotazione simulata. Per il provider deterministico,
l'harness temporaneo accetta le frasi esatte in `verify_server.py`.

- [ ] Aprire `/bookings` senza sessione: login; registrare un account di test,
  accedere e controllare il profilo. Logout: route protette e dati locali rimossi.
- [ ] Creare una conversazione, inviare le preferenze in più messaggi e controllare
  riepilogo, campi mancanti, unità budget e conservazione delle informazioni.
- [ ] Aprire i dettagli delle proposte: voli, date, partecipanti, notti, attività,
  somme dei prezzi, budget e disponibilità di selezione.
- [ ] Cambiare viaggiatori, passare da budget per persona a complessivo,
  rigenerare e verificare che vecchi ID non siano selezionabili.
- [ ] Provare budget insufficiente, ripristino e nuove proposte selezionabili.
- [ ] Selezionare senza confermare: nessuna prenotazione. Provare un semplice sì,
  quindi usare la conferma esatta ricevuta dal backend una sola volta.
- [ ] Verificare successo, dashboard, dettaglio, refresh, link alla conversazione
  e recupero dopo riavvio. Secondo account: nessun dato del primo.
- [ ] Fermare il solo backend di test: errore sicuro e recupero dopo riavvio,
  nessun POST ripetuto automaticamente, nessun successo dedotto dal timeout.
- [ ] Verificare tastiera/focus, Escape, layout desktop e viewport stretta,
  caricamenti, testi lunghi e assenza di overflow orizzontale.

## Checklist manuale rimanente: Groq reale

**Non eseguita automaticamente.** Aggiungere la chiave soltanto nel backend di
collaudo e usare l'app normale, senza l'harness che sostituisce il provider.

- [ ] Richiesta completa in linguaggio naturale con date future coperte dal dataset.
- [ ] Preferenze incomplete e risposte colloquiali alle domande mancanti.
- [ ] Un solo viaggiatore e importo senza unità: nessuna domanda sull'unità.
- [ ] Cambio da uno a due viaggiatori: chiarimento se l'unità era soltanto inferita.
- [ ] Budget ambiguo, esplicito per persona e complessivo; negazioni e conteggio
  partecipanti nella stessa frase dell'importo.
- [ ] Cambio destinazione e preferenze qualitative: estrazione coerente, ranking
  RAG effettivo, nessuna invenzione di prezzi o disponibilità.
- [ ] Richiesta equivalente e rigenerazione esplicita: cache e nuovi ID corretti.
- [ ] Selezione ambigua: nessuna scelta automatica. Selezione precisa e conferma
  letterale successiva: unica prenotazione simulata, controllata dal backend.
- [ ] Timeout/provider non disponibile: errore sicuro e ripresa del contesto.

## Classificazione e preparazione alla consegna

**Bloccanti funzionali confermati:** nessuno nei controlli conclusi. Installazione
Python pulita e seconda suite completa sono concluse con esito positivo.

**Rilevanti prima dell'attestazione finale:** collaudo reale del browser, qualità
dell'estrazione con Groq reale e confronto con il testo originale della challenge.
Le indisponibilità del sandbox/browser non sono difetti dimostrati del prodotto.

**Miglioramenti opzionali / fase successiva:** lock completo backend, istruzioni
unificate e senza percorsi personali, matrice CI su altri sistemi, aggiornamento
controllato della finestra del catalogo e hardening per eventuale esposizione
pubblica. Non sono state introdotte funzioni nuove per risolverli in questa fase.

Le prove concluse sostengono la preparazione a una **demo locale controllata**.
Non giustificano una dichiarazione di collaudo UI completo, di qualità del modello
remoto o di conformità definitiva a una challenge non disponibile.
