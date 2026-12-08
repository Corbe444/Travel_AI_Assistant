# Travel AI Assistant

Assistente virtuale per organizzare viaggi personalizzati tramite chat. Raccoglie le preferenze dell'utente e genera fino a tre itinerari con voli di andata e ritorno, hotel per ogni notte e attività giornaliere, nel rispetto del budget e delle disponibilità del catalogo.

Il progetto utilizza dati sintetici e prenotazioni simulate: non sono coinvolti pagamenti o fornitori reali.

## Funzionalità

- Registrazione, login e chat in linguaggio naturale.
- Generazione di itinerari personalizzati con ricerca semantica (RAG).
- Prenotazione tramite chat e dashboard delle prenotazioni.
- Storico persistente delle conversazioni.
- Caricamento di immagini per suggerire preferenze di viaggio.
- Modifica transazionale delle prenotazioni, mantenendo valido il viaggio originale fino alla nuova conferma.

## Come installare il progetto

### Prerequisiti

- Git e una copia locale del repository.
- Python **3.11** (testato con 3.11.9).
- Node.js **24** e npm (testato con Node 24.14.1 e npm 11.11.0).
- Docker con Docker Compose v2.
- Una [chiave API Groq](https://console.groq.com/keys) per utilizzare la chat e l'analisi delle immagini.

Non serve una GPU. È necessaria una connessione Internet per scaricare le dipendenze, il modello di embedding e utilizzare Groq. La demo può utilizzare le quote gratuite del provider, secondo la disponibilità dell'account.

Le istruzioni principali sono per **Windows PowerShell**, ambiente utilizzato nel collaudo. Eseguire i comandi partendo dalla cartella principale del repository (`Travel_AI_Assistant`) e proseguire solo se il passaggio precedente è riuscito.

### 1. Installare il backend

Dalla root del repository:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
```

Se `py -3.11` non trova Python, usare `python -m venv .venv` **solo dopo aver verificato con `python --version` che sia Python 3.11**, oppure indicare il percorso dell'eseguibile 3.11 installato. Non è necessario attivare manualmente il virtual environment.

### 2. Configurare il file `.env`

Sempre dalla root, eseguire il comando seguente **solo al primo avvio**. Crea `.env` a partire da `.env.example` e genera automaticamente una password PostgreSQL e una chiave JWT casuali, senza mostrare i segreti né sovrascrivere una configurazione esistente.

```powershell
@'
from pathlib import Path
import secrets
content = Path('.env.example').read_text(encoding='utf-8-sig')
for key in ('POSTGRES_PASSWORD', 'JWT_SECRET_KEY'):
    content = content.replace(key + '=\n', key + '=' + secrets.token_urlsafe(48) + '\n')
with Path('.env').open('x', encoding='utf-8') as file:
    file.write(content)
'@ | .\.venv\Scripts\python.exe -
```

Aprire il file `.env` appena creato e inserire la propria chiave Groq nella variabile `GROQ_API_KEY`. Le altre impostazioni possono rimanere invariate.

Il modello testuale predefinito è `openai/gpt-oss-20b`. Per utilizzare il modello più potente provato durante lo sviluppo, impostare `GROQ_MODEL=openai/gpt-oss-120b`. Il modello per le immagini è `qwen/qwen3.8-27b`, soggetto alla disponibilità del servizio preview.

Non condividere o versionare `.env`. Conservare password e chiave JWT tra i riavvii.

### 3. Avviare PostgreSQL e inizializzare i dati

Aprire Docker Desktop (o avviare Docker) e, dalla root, eseguire:

```powershell
docker compose up -d --wait postgres
cd backend
..\.venv\Scripts\python.exe -m alembic upgrade head
..\.venv\Scripts\python.exe -m scripts.seed_database --seed 42 --start-date 2026-12-05
..\.venv\Scripts\python.exe -m scripts.seed_vector_database --download-model
cd ..
```

Questi comandi creano lo schema PostgreSQL, popolano il catalogo sintetico e scaricano il modello di embedding per costruire l'indice ChromaDB. Il primo download richiede accesso a Internet; le esecuzioni successive utilizzano la cache locale.

Il catalogo riproducibile copre il periodo dal **5 dicembre 2026 al 4 dicembre 2027** incluso. Per una demo in date successive, su un nuovo database dedicato eseguire il seed senza `--start-date`: il catalogo coprirà i dodici mesi successivi alla data corrente. Non cambiare le date del catalogo utilizzato per riprodurre i test.

### 4. Installare il frontend

Dalla root:

```powershell
cd frontend
npm.cmd ci
if (-not (Test-Path .env.local)) { Copy-Item .env.example .env.local }
cd ..
```

## Come avviare l'applicazione

Dopo aver completato l'installazione, per ogni nuovo avvio sono sufficienti i seguenti tre passaggi. **Non occorre ripetere il seed o scaricare nuovamente il modello.**

**Terminale 1 — Database (dalla root, con Docker attivo)**

```powershell
docker compose up -d --wait postgres
```

**Terminale 2 — Backend (dalla root; lasciare aperto)**

```powershell
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Terminale 3 — Frontend (dalla root; lasciare aperto)**

```powershell
cd frontend
npm.cmd run dev
```

Aprire nel browser **[http://127.0.0.1:5173](http://127.0.0.1:5173)**. La documentazione delle API è disponibile su [Swagger](http://127.0.0.1:8000/docs).

Le porte predefinite sono 5433 per PostgreSQL, 8000 per il backend e 5173 per il frontend. Se il backend usa una porta diversa, aggiornare anche `API_PROXY_TARGET` in `frontend/.env.local`.

Per arrestare l'app, premere `Ctrl+C` nei terminali del backend e del frontend, quindi eseguire `docker compose stop postgres` dalla root. **Non usare `docker compose down -v`** se si vogliono conservare i dati.

> Linux/macOS (non collaudati): usare `python3.11 -m venv .venv`, sostituire i percorsi Python con `.venv/bin/python` dalla root o `../.venv/bin/python` da `backend`, e `npm.cmd` con `npm`. Per creare `.env`, passare lo stesso blocco Python del punto 2 all'interprete con un heredoc (`.venv/bin/python - <<'PY'`, codice Python, `PY` su una riga separata); per il frontend usare `test -e .env.local || cp .env.example .env.local`.

## Esempio di utilizzo

Registrarsi, accedere e creare una conversazione. Con il catalogo sopra, prima di marzo 2027, provare:

> Vorrei andare in Italia a marzo 2027. Parto da Malpensa, siamo in due, per quattro giorni, con un budget complessivo di 1000 euro. Mi interessano cultura e cucina locale.

Consultare gli itinerari, selezionarne uno e confermare con il messaggio esatto richiesto dall'assistente. La prenotazione compare nella dashboard, da cui è possibile avviare una modifica. In una nuova chat si può anche caricare un'immagine JPEG/PNG (max 4 MiB), analizzarla e confermare i suggerimenti estratti. Le immagini vengono inviate a Groq per l'analisi: evitare dati personali.

## Tecnologie e architettura

| Componente | Tecnologie |
| --- | --- |
| Backend | Python, FastAPI, SQLAlchemy, Pydantic, Alembic |
| Frontend | React, TypeScript, Vite |
| Database | PostgreSQL 16, ChromaDB |
| Intelligenza artificiale | Groq, GPT-OSS, Qwen, Sentence Transformers (MiniLM multilingue) |
| Sicurezza e infrastruttura | JWT, Argon2id, Docker Compose |

L'LLM interpreta le richieste e formula le risposte; il backend verifica i vincoli, genera gli itinerari e gestisce le prenotazioni in modo deterministico. PostgreSQL è la fonte autorevole per prezzi e disponibilità; ChromaDB supporta il recupero semantico delle attività.

## Test e limitazioni

Il collaudo dell'8 dicembre 2026 ha riportato **1.055 test automatici superati**, suddivisi in:

- 882 test backend con pytest.
- 173 test frontend con Vitest.

Sono stati inoltre verificati l'installazione in ambiente pulito, le migrazioni, l'integrazione HTTP, la generazione degli embedding, il typecheck, il lint e la build del frontend.

I provider Groq sono simulati nei test automatici. La qualità delle risposte dei modelli richiede verifiche manuali.

### Limitazioni

- Il catalogo e le prenotazioni sono simulati.
- Il planner utilizza una ricerca euristica, senza garanzia di ottimo globale.
- La comprensione linguistica e le quote di utilizzo dipendono dal provider AI.
- Le immagini originali non vengono conservate.
- L'applicazione è progettata per un'esecuzione locale, non per un ambiente di produzione

## Sviluppi futuri

- Cancellazione delle prenotazioni con ripristino delle disponibilità.
- Integrazione con fornitori reali di voli, hotel e attività.
- Ottimizzazione dell'algoritmo di generazione degli itinerari.
- Miglioramento della comprensione del linguaggio naturale.
