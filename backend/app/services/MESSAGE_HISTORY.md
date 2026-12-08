# Storico completo delle conversazioni

## Architettura e dati

Lo storico contiene esclusivamente i testi pubblici realmente scambiati nei
turni HTTP completati con successo. È separato dalle preferenze/stato JSONB v3,
che restano la fonte applicativa del dialogo. Gli ultimi otto messaggi persistiti
sono passati al provider come contesto aggiuntivo non autorevole, dopo il controllo
di proprietà e in ordine timestamp/ID. Non ricostruiscono preferenze, proposte,
prezzi o autorizzazioni. La transazione di lettura termina prima delle chiamate
LLM; resta attivo il controllo concorrente sulla versione JSONB. Nessuna nuova
dipendenza o migrazione. Dettagli in [CONVERSATION.md](CONVERSATION.md).

La tabella `messages` contiene:

| Colonna | Tipo e vincoli |
| --- | --- |
| `id` | INTEGER, PK autogenerata |
| `conversation_id` | INTEGER NOT NULL, FK conversations.id, ON DELETE CASCADE |
| `role` | VARCHAR(9) NOT NULL; CHECK user/assistant |
| `content` | TEXT NOT NULL; CHECK almeno un carattere non whitespace |
| `created_at` | TIMESTAMPTZ NOT NULL, default server now() |

L'indice `(conversation_id, created_at, id)` copre filtro, ordinamento e cursore.
Per i turni applicativi il repository assegna esplicitamente un timestamp comune
alla coppia user/assistant, dopo aver acquisito il lock della conversazione:
`GREATEST(clock_timestamp(), ultimo_created_at + INTERVAL '1 microsecond')`.
La query del timestamp è separata dall'acquisizione del lock, così una transazione
che ha atteso vede i messaggi appena committati dal writer precedente. I timestamp
dei turni sono strettamente crescenti per conversazione anche se le transazioni
iniziano in ordine diverso o l'orologio arretra. L'ID ordina i due messaggi del
medesimo turno. Il default DB `now()` resta invariato come fallback per inserimenti
SQL diretti; la garanzia applicativa richiede l'uso del repository. Nessuna nuova
migrazione o modifica ai messaggi già salvati.
La relazione ORM è `Conversation.messages` / `Message.conversation`; l'ownership
si verifica sulla conversazione, senza duplicare `user_id`. La cancellazione
di una conversazione elimina il suo storico tramite FK, senza introdurre nuove
API di eliminazione. Non sono previste API di modifica dei messaggi.

Migrazione incrementale **f024fad89293**, dopo **d90dd8a15d6a**:
`backend/alembic/versions/f024fad89293_add_conversation_message_history.py`.
Crea soltanto tabella e indice; nessuna modifica alla migrazione iniziale,
nessuna ricostruzione delle trascrizioni precedenti. Il downgrade elimina
esclusivamente lo storico: usarlo comporta la perdita dei messaggi.

## Contratto REST

Tutte le chiamate richiedono il Bearer dell'utente proprietario.

```http
GET /api/v1/conversations/42/messages?limit=50
GET /api/v1/conversations/42/messages?limit=50&before_id=103
```

```json
{
  "items": [
    {"id": 103, "conversation_id": 42, "role": "user", "content": "Vorrei visitare l'Italia", "created_at": "2026-12-07T10:00:00Z"},
    {"id": 104, "conversation_id": 42, "role": "assistant", "content": "In quale mese?", "created_at": "2026-12-07T10:00:00Z"}
  ],
  "limit": 50,
  "next_before_id": 103
}
```

`limit`: 1–100, default 50. La prima richiesta recupera gli ultimi messaggi;
ogni pagina li restituisce in ordine `created_at ASC, id ASC`. L'ID risolve i
pareggi e consente di risalire al timestamp del cursore. `next_before_id` è
l'ID del primo messaggio della pagina se esistono messaggi precedenti, altrimenti
`null`. Il client lo invia come `before_id`. La comparazione avviene sulla coppia
timestamp/ID, non sul solo ID. Un nuovo turno non sposta le pagine precedenti.
Le pagine possono dividere una coppia user/assistant; la trascrizione resta ordinata.

Conversazione inesistente o altrui: stesso 404 `not_found`. Cursore inesistente
o appartenente a un'altra conversazione: stesso 404 `Messaggio non trovato.`.
Query non valide: 422 sanitizzato; token assente/non valido: 401. Una conversazione
senza storico restituisce `items: []`, `next_before_id: null`.
La lettura non decodifica il JSONB: uno stato incompatibile non impedisce di
consultare messaggi già salvati. Nessuna chiamata Groq durante le letture.

`POST .../messages` mantiene gli input precedenti e aggiunge a `ChatResponse`
il campo `messages`, contenente i due DTO persistiti del nuovo turno, nell'ordine
user/assistant. Il testo assistant coincide con `ChatResponse.message`, inclusi
riepiloghi deterministici di selezione, annullamento e conferma. Non è il raw
del provider. Errori e risposte read-only/idempotenti contengono `messages: []`.

## Transazioni e concorrenza

1. Leggere e verificare lo snapshot owned; terminare la transazione di lettura/auth.
2. Elaborare il turno e chiudere il provider senza transazioni DB aperte.
3. Eseguire il CAS esistente su `updated_at`; il vincitore mantiene il lock
   della conversazione fino al commit.
4. Aggiornare stato, proposte e, per la conferma, booking e disponibilità.
5. Costruire e validare la risposta pubblica, inserire entrambi i messaggi,
   acquisire ID/timestamp server, poi effettuare un unico commit.

Flush/commit falliti causano rollback di messaggi e modifiche correlate.
Il perdente del CAS riceve 409 senza messaggi e senza retry automatico LLM.
Le richieste di chiarimento deterministiche su una conferma non valida leggono
lo stato attuale con `SELECT FOR UPDATE`, salvano la coppia e non modificano la
versione JSONB: non invalidano una conferma valida concorrente. Non chiamano LLM.

Le conferme effettive conservano lock/CAS e controllo idempotente esistenti.
Solo la prima conferma riuscita registra la coppia; replay sequenziali o
concorrenti leggono la ricevuta e non duplicano messaggi o decrementi.
Le conversazioni booked restano in sola lettura, compreso lo storico.

I turni con HTTP non 200 non diventano trascrizioni completate. Resta invariata
la precedente gestione degli errori del planner: può salvare preferenze valide
e invalidare vecchie proposte, senza aggiungere una coppia di successo fittizia.
Un 200 senza itinerari è invece un turno valido e salva le cause pubbliche.
Nessun logging aggiuntivo di messaggi, prompt, token o credenziali.

## Frontend

La chat carica stato e ultima pagina di storico prima di abilitare l'invio.
Gestisce vuoto, caricamento, errore e recupero; un errore delle pagine precedenti
conserva i messaggi visibili e consente il retry. Le pagine precedenti mantengono
l'ancoraggio al primo messaggio già visibile. I nuovi turni portano al fondo.
DTO con ID stabili, merge/deduplicazione e ordinamento timestamp/ID includono
la precisione dei microsecondi PostgreSQL.

Nessun testo ottimistico viene spacciato per storico salvato. Una risposta persa
attiva il recupero GET di stato e trascrizione, senza ripetere il POST. Il recupero
riapre la finestra degli ultimi 50 messaggi, con cursore per rileggere i precedenti.
Il cambio conversazione/logout smonta la chat e annulla richieste iniziali,
invio e paginazione. Ogni continuazione controlla il segnale di annullamento.
Nessun transcript in localStorage/sessionStorage o nel provider condiviso.

I testi storici sono semplice testo React. Le card e azioni provengono soltanto
dallo stato corrente, con il blocco degli ID obsoleti già esistente. Una vecchia
proposta citata nel transcript non diventa selezionabile. Le conversazioni booked
mostrano storico e ricevuta con composer disabilitato.

Limiti intenzionali: nessuna sincronizzazione push fra schede/client; riapertura
o recupero rilegge il server. Nessuna idempotency key generale per normali turni
reinviati volontariamente: dopo un timeout occorre prima recuperare. Lo storico
inizia dall'applicazione della migrazione; i messaggi precedenti non esistono.

## File interessati

Nuovi:

- `app/models/message.py`, `app/repositories/message_repository.py`, `app/schemas/message.py`.
- Migrazione `f024fad89293_add_conversation_message_history.py`.
- `tests/test_message_history.py` e questo documento.

Modificati:

- Modelli `conversation.py`, `models/__init__.py`; registrazione metadata Alembic.
- Repository conversazioni, servizio di persistenza, schemi ChatResponse e router conversazioni.
- Fixture dei test unitari di persistenza per isolare il repository messaggi.
- Frontend: tipi, client conversazioni, ConversationChat, ConversationsProvider/context.
- Test chat/booking e fixture frontend; documenti Chat API, motore conversazionale e README frontend.

## Applicazione locale della migrazione

La migrazione sul DB di sviluppo **non è stata applicata**. Dopo revisione,
con PostgreSQL locale e `.env` già configurati, dalla root:

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m alembic current
..\.venv\Scripts\python.exe -m alembic upgrade head
..\.venv\Scripts\python.exe -m alembic check
```

Non occorrono installazioni o `create_all()`. Riavviare il backend aggiornato e
il frontend. Le vecchie conversazioni mantengono stato, proposte e prenotazioni;
lo storico iniziale è vuoto.

## Verifiche automatiche

Risultati effettivi della verifica del 7 dicembre 2026:

| Verifica | Esito |
| --- | --- |
| Suite backend completa, dopo la correzione cronologica | **625 passati**, 0 falliti, 0 saltati; 286,38 secondi |
| Nuovi test backend dello storico | **24**, incluse le due varianti concorrenti |
| PostgreSQL reale, rollback, lock e concorrenza | Inclusi e superati |
| Embedding reale CPU, modello già in cache, modalità offline | Incluso e superato |
| Migrazione su DB isolato già popolato | Impronte delle 15 tabelle legacy identiche; nessun messaggio ricostruito |
| Downgrade/upgrade transazionale di regressione | Superato; schema e dati ripristinati via rollback |
| Alembic check | Nessuna operazione aggiuntiva rilevata |
| pip check | Nessuna dipendenza incompatibile |
| Suite frontend | **121 passati**, 14 nuovi rispetto alla baseline 107 |
| Typecheck, lint senza warning, build produzione | Superati |
| Git diff --check | Superato |

Le scritture usano esclusivamente PostgreSQL di test
isolato su porta 55433, progetto Docker `travel-final-verify`, volumi distinti
dal DB di sviluppo. Provider Groq simulato; embedding reale solo offline.
Il container avviato per le prove viene fermato alla fine; i volumi restano
intatti. La migrazione di sviluppo non viene eseguita.

Comandi eseguiti: dalla root, l'adattatore locale ignorato
`.cache/history-run.py` carica la configurazione privata di verifica, impone
host `127.0.0.1`, porta `55433`, DB nella whitelist di test, chiave Groq vuota,
`RUN_REAL_EMBEDDINGS=1`, `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`. Non stampa
credenziali e avvia questi comandi tramite la `.venv` della root:

```powershell
# Processi eseguiti nel backend, con configurazione del SOLO database isolato:
python -m alembic revision --autogenerate -m "Add conversation message history"
python -m alembic upgrade head
python -m pytest tests/test_chat_persistence.py tests/test_conversations_api.py tests/test_bookings_api.py -q --tb=short
python -m pytest tests/test_message_history.py tests/test_bookings_api.py::test_concurrent_confirmations_for_different_itineraries_in_one_conversation_book_only_current_selection -q --tb=short
python -m pytest tests/test_message_history.py::test_turn_timestamps_follow_conversation_lock_order_not_transaction_start -q --tb=short
python -m pytest -q --tb=short --junitxml=../.cache/history-chronology-tests.xml
python -m alembic check
python -m pip check

# Nel frontend:
npm.cmd test -- --reporter=dot
npm.cmd run typecheck
npm.cmd run lint
npm.cmd run build

# Dalla root (opzioni Git necessarie per ownership/line ending di questo ambiente):
git -c safe.directory=C:/Users/marco/OneDrive/Documenti/GitHub/Travel_AI_Assistant -c core.safecrlf=false diff --check
```

Una prima esecuzione mirata ha rilevato un conflitto fra chiarimento e conferma
concorrente; corretto con la lettura sotto lock descritta sopra. La successiva
suite completa include quella regressione ed è interamente verde.
Il controllo della migrazione è stato eseguito anche su `travel_e2e`, già
popolato: confronto conteggio/hash JSONB di tutte le righe delle 15 tabelle
prima/dopo e conferma di `messages` vuota. Nessuna installazione di dipendenze
o chiamata Groq reale. Nessun commit automatico.

`tests/test_message_history.py` copre persistenza, riavvio di client/engine,
ordine/pareggi/cursori, ownership/auth, vincoli DB, stato legacy/corrotto,
rollback dopo inserimento e fallimento commit, CAS concorrenti, selezione,
chiarimento, annullamento, conferma, replay concorrenti e disponibilità atomiche.
Il test migrazione esegue downgrade/upgrade in una transazione esterna rollbackata
e confronta le impronte delle 15 tabelle legacy già popolate.

I test UI coprono caricamento/rimontaggio, ordine e microsecondi, paginazione e
scroll, deduplicazione POST/GET, pagine concorrenti, recupero di POST committato,
errori, cambio conversazione, logout/nuovo account e sola lettura booked.

La regressione concorrente avvia una transazione prima dell'altra, ma la fa
attendere sul lock detenuto dal writer successivo, verificando l'attesa reale
tramite `pg_stat_activity`. Controlla l'ordine dei turni, i pareggi user/assistant,
le pagine e un cursore acquisito prima del secondo commit. La variante con
timestamp precedente nel futuro verifica anche la protezione dal clock arretrato.
Il caso con due transazioni è stato eseguito prima della correzione e ha riprodotto
l'inversione dei turni; dopo la correzione entrambe le varianti passano, insieme
alle suite complete backend (625) e frontend (121). Alembic check non rileva
modifiche allo schema. Nessuna riscrittura dello storico precedente o commit.

## Checklist manuale ancora da eseguire

1. Applicare la migrazione locale; aprire una conversazione precedente: stato
   invariato, storico vuoto senza messaggi ricostruiti.
2. Scambiare messaggi, generare e modificare proposte; refresh e logout/login:
   ritrovare gli stessi testi una volta sola. Riavviare il backend e verificare.
3. Su una conversazione con oltre 50 messaggi caricare quelli precedenti:
   ordine e posizione di lettura stabili, nessun duplicato.
4. Rigenerare: testi vecchi ancora visibili, soltanto nuove proposte selezionabili.
5. Selezionare, annullare, selezionare di nuovo e confermare: storico coerente
   con ricevuta; conversazione prenotata consultabile senza possibilità di invio.
6. Cambiare conversazione o account durante un caricamento: nessun testo del
   contesto precedente nella nuova chat. Un altro utente non accede all'ID.
7. Interrompere la rete durante un invio e ripristinarla: recuperare prima di
   reinviare, verificando se il turno è stato committato. Nessuna risposta raw.
8. Controllare scroll, tastiera e layout in browser desktop e mobile. Il collaudo
   visivo con browser reale non è sostituito dalle prove automatiche jsdom.
