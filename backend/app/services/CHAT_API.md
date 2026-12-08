# Conversazioni persistenti e Chat API

La Chat API coordina il `ConversationService` esistente con la tabella
`conversations`, senza duplicare estrazione, gestione delle preferenze, planner,
RAG o autenticazione. Lo [storico persistente](MESSAGE_HISTORY.md) aggiunge la
tabella `messages` e una migrazione incrementale, senza nuove dipendenze.
La Chat API salva inoltre le proposte nelle quattro tabelle itinerario esistenti:
vedere [persistenza relazionale](ITINERARY_PERSISTENCE.md) per snapshot, ciclo di
vita, letture REST e procedura Swagger completa.
Le [prenotazioni simulate](BOOKING.md) estendono questo flusso con JSONB v3,
selezione, conferma deterministica e transazione sulle disponibilità locali.
L'[analisi immagini](VISION.md) è un endpoint separato e read-only: soltanto le
preferenze revisionate e confermate entrano nella normale Chat API testuale.

## Flusso e responsabilità

```text
JWT / get_current_user
    -> ConversationPersistenceService
       -> ConversationRepository: snapshot con filtro user_id
       -> rollback della lettura (incluso lookup auth)
       -> ConversationService: estrazione, preferenze, cache, generazione
          -> ScopedItineraryService: sessione separata READ ONLY
       -> UPDATE condizionato alla versione dello snapshot
       -> validazione / supersessione / inserimento itinerari e risorse
       -> JSONB v3 con collegamenti ordinati agli itinerary_id e selezione pendente
       -> coppia di messaggi pubblici user/assistant del turno riuscito
       -> commit
    -> DTO pubblico
```

`repositories/conversation_repository.py` contiene esclusivamente accessi alla
tabella delle conversazioni e query con ownership. Il livello applicativo
`services/conversation_persistence_service.py` gestisce snapshot, proiezioni
pubbliche, transazioni, conflitti ed errori. `dependencies/conversations.py`
compone il provider e i servizi esistenti solo quando serve elaborare un messaggio.
`routers/conversations.py` espone i contratti REST definiti in `schemas/chat.py`.

Creazione, elenco e recupero non costruiscono né chiamano Groq. L'autenticazione
riusa `get_current_user` e `get_db`; non accetta un user ID dal client. Il router
valuta l'ID dell'utente prima che il rollback di lettura possa scadere gli oggetti
ORM caricati dalla dependency di autenticazione.

## JSONB e ripresa del dialogo

`Conversation.preferences` riceve un nuovo dizionario completo a ogni scrittura:

```json
{
  "schema_version": 3,
  "itinerary_ids": [],
  "pending_booking": null,
  "booking_receipt": null,
  "conversation_state": {
    "preferences": {
      "country": null,
      "month": null,
      "year": null,
      "departure_airport": null,
      "duration_days": null,
      "travelers": null,
      "budget_amount": null,
      "budget_unit": null,
      "activity_preferences": [],
      "text_preferences": []
    },
    "activity_preferences_known": false,
    "year_inferred": false,
    "unresolved_fields": [],
    "previous_question": null,
    "last_planned_preferences": null,
    "last_result": null,
    "last_text_preferences": [],
    "last_presentation": null,
    "last_presentation_fallback": false
  }
}
```

La distinzione è intenzionale:

- `preferences`: requisiti strutturati, budget originale/unità e interessi semantici.
- `activity_preferences_known` / `year_inferred`: contesto interpretativo, per
  distinguere interessi non comunicati da assenza esplicita e dichiarare l'anno inferito.
- `unresolved_fields` / `previous_question`: ambiguità ancora aperte e domanda a
  cui può riferirsi una risposta breve. I campi mancanti sono ricalcolati mediante
  il `PreferenceService` esistente, senza mantenere una seconda fonte divergente.
- `last_*`: chiavi e risultato della cache, sintesi e flag di fallback; non sono
  preferenze dell'utente né record ufficiali di itinerari/prenotazioni.
- `itinerary_ids`: identità relazionali nell'ordine delle proposte del planner;
  ogni riuso verifica ownership, stato e corrispondenza con gli snapshot ufficiali.

`StoredConversation` valida l'envelope; il contenuto è il vero `ConversationState`.
La scrittura usa `model_dump(mode="json")`: Decimal rimane una stringa decimale,
date e datetime sono ISO con timezone quando prevista. Pydantic ricostruisce i
tipi applicativi alla lettura. Non si convertono cifre monetarie in float.
La sostituzione integrale del dizionario è compatibile con il `MutableDict`
esistente e non dipende dal tracking delle modifiche annidate. L'UPDATE CAS
sostituisce esplicitamente l'intero valore JSONB.

Il valore ORM precedente `{}` è letto come stato iniziale. Versioni sconosciute
o dati corrotti causano un errore sanitizzato, senza azzerare o sovrascrivere il
contesto. Cambiare formato in futuro richiederà una conversione applicativa
esplicita: non viene ignorata una versione sconosciuta.
La versione 1 è supportata: si conservano preferenze, flag, ambiguità e domanda
precedente, scartando soltanto la cache priva di identità relazionali. Il GET non
riscrive il documento e segnala `requires_regeneration` quando i requisiti sono
completi. Il successivo messaggio salva v3; una nuova generazione crea gli ID.
La versione 2 conserva cache e ID, senza una selezione implicitamente autorizzata.
La versione 3 aggiunge proposta originale/codice pendenti e ricevuta idempotente.

Il JSONB può contenere `last_result` con offerte strutturate perché serve alla
cache del dialogo. Ogni nuova generazione della chat salva `itineraries` e le
tre associazioni `itinerary_*` nella stessa transazione del JSONB. I prezzi
ufficiali vengono ricostruiti dalle righe relazionali; la cache non può sostituirli.
La sola generazione non inserisce `bookings`. Il risultato rimane uno snapshot, senza riserva di
disponibilità. La cache non ha scadenza
automatica o refresh dell'inventario; una richiesta esplicita di rigenerazione
avvia una nuova ricerca. Una verifica aggiornata della disponibilità sarà
necessaria prima di implementare vere prenotazioni.

## Contratti REST

Tutte le operazioni richiedono `Authorization: Bearer <access_token>`.

| Endpoint | Comportamento |
| --- | --- |
| `POST /api/v1/conversations` | 201 con `id` e contesto vuoto, stato `collecting_requirements`. Nessun body oppure `{}`; proprietà aggiuntive rifiutate. |
| `GET /api/v1/conversations?limit=20&offset=0` | Solo conversazioni dell'utente; `items`, `total`, `limit`, `offset`. Limite 1–100, offset 0–1.000.000. |
| `GET /api/v1/conversations/{conversation_id}` | Preferenze, contesto pubblico, informazioni mancanti/ambigue e cache compatibile per riprendere il dialogo. |
| `GET /api/v1/conversations/{conversation_id}/messages?limit=50&before_id=ID` | Storico persistente; pagina cronologica con cursore verso i messaggi precedenti. |
| `POST /api/v1/conversations/{conversation_id}/messages` | Elabora `{"message":"..."}`, salva atomicamente il contesto e restituisce risposta/risultato. |

L'elenco è ordinato per `updated_at DESC, id DESC`: i pareggi hanno sempre ordine
deterministico. La paginazione offset non è uno snapshot immutabile fra richieste:
nuove conversazioni o aggiornamenti possono spostare gli elementi tra pagine.
Il conteggio e la pagina sono letture brevi, senza lock dell'intero insieme.

Le risposte di dettaglio contengono `id`, `state`, timestamp, `preferences`,
`activity_preferences_known`, `year_inferred`, `missing_fields`,
`unresolved_fields`, `previous_question` e `planning_result` quando compatibile.
Ogni proposta pubblica contiene `itinerary_id` e stato `proposed`; il dettaglio
segnala `requires_regeneration` se manca una cache ufficiale con requisiti completi.
La risposta del messaggio aggiunge `message`, `questions`, `reused_result`,
`presentation_fallback` e `error` (`null` oppure codice/messaggio sanitizzati).
Le risposte includono anche `pending_booking`, `booking` e `booking_problem`.
`ChatResponse.messages` contiene i due messaggi persistiti con ID e timestamp
server; è vuoto per errori e replay di conferme già completate. Le conversazioni
booked restano in sola lettura finché non viene avviata esplicitamente la
procedura di modifica. Dettagli storico in [MESSAGE_HISTORY.md](MESSAGE_HISTORY.md).
Le proposte sono quelle ufficiali del planner, con prezzi/date/risorse verificati.

`PublicPlanningResult` contiene soltanto itinerari, cause strutturate e indicatore
di catalogo sintetico. Non espone documenti RAG recuperati, diagnostica interna,
chiavi della cache, prompt, configurazione o l'intero envelope JSONB. Un errore o
una risposta informativa non restituisce la vecchia cache come risultato del turno.

Il client non può inviare `user_id`, stato, preferenze complete o risultati del
planner: solo il messaggio. Stringhe vuote, solo spazi, tipi errati, proprietà
extra e messaggi oltre 8.000 caratteri producono 422 prima di costruire il provider.
Gli errori di validazione non riflettono il messaggio/input nel corpo della risposta.
ID validi ma di altri utenti hanno lo stesso 404 degli ID inesistenti, sia in GET
sia in POST; nessuna chiamata LLM avviene prima del controllo di proprietà.

## Stati applicativi

Durante la generazione si salvano `collecting_requirements` e `itinerary_proposed`. Il secondo
richiede requisiti completi/non ambigui e almeno una proposta della cache
compatibile con le attuali preferenze strutturate e semantiche. Cache precedente
con requisiti dubbi viene invalidata e le proposte diventano `superseded`;
la successiva chiarificazione richiede nuove proposte, senza riattivare quelle obsolete.
Nessuna proposta, budget insufficiente o errore di generazione mantengono lo stato
di raccolta/attesa di nuove indicazioni, anche quando `missing_fields` è vuoto.

`generating_itinerary` è soltanto una fase di elaborazione della richiesta:
non viene scritto un marcatore anticipato nel DB. Un crash/timeout non può quindi
lasciare nuove conversazioni bloccate indefinitamente in quello stato.
La selezione valida salva `booking_in_progress`, senza riservare inventario.
La conferma esatta con codice, in una richiesta successiva, ricontrolla risorse,
prezzi e orari sotto lock e salva atomicamente `booked` e la prenotazione
`confirmed`. Una conversazione booked restituisce la prenotazione esistente;
può tornare alla generazione solo avviando la modalità esplicita di
[modifica prenotazione](BOOKING_MODIFICATION.md), che mantiene attivo l'originale.
Righe legacy incoerenti senza ricevuta non autorizzano
operazioni di prenotazione. Tutti i dettagli sono in [BOOKING.md](BOOKING.md).

## Concorrenza e durata delle transazioni

La versione è il datetime PostgreSQL `updated_at`, letto con precisione originale
e mantenuto come datetime Python, senza passaggio attraverso il client.
Il meccanismo evita lost updates senza cambiare l'ORM:

```sql
UPDATE conversations
SET preferences = :new_jsonb,
    state = :new_state,
    updated_at = GREATEST(clock_timestamp(), updated_at + INTERVAL '1 microsecond')
WHERE id = :conversation_id AND user_id = :authenticated_user_id
  AND updated_at = :snapshot_version
RETURNING ...;
```

Il controllo e la sostituzione sono nello stesso statement. Nel normale livello
READ COMMITTED, PostgreSQL ricontrolla la condizione dopo un aggiornamento
concorrente: solo una richiesta con la medesima versione può vincere. L'altra
ottiene zero righe e HTTP 409. `clock_timestamp()` non è fissato all'inizio della
transazione come `now()`; il guardiano di un microsecondo rende la versione
strettamente crescente anche con scritture rapidissime o clock arretrato.
La precisione effettiva è verificata dal test PostgreSQL che parte da un timestamp
futuro e controlla esattamente il successivo microsecondo.

Non ci sono `SELECT FOR UPDATE`, lock o transazioni di autenticazione/persistenza
durante Groq. Lo snapshot è deserializzato e la lettura terminata con rollback
prima di costruire il provider. Il planner apre una sessione separata READ ONLY,
la chiude con rollback al termine della ricerca e prima della chiamata di
presentazione. Anche gli errori percorrono i `finally` di chiusura. L'embedding
locale resta lazy e riutilizzato per processo tramite il factory già esistente.

Il provider è chiuso prima del CAS. Un conflitto può quindi sprecare il lavoro
LLM/planner del perdente, ma non sovrascrive il vincitore e non provoca retry
automatici costosi. Il client deve ricaricare il contesto e decidere se reinviare
il messaggio. Restano invariati i retry di rete limitati già interni al provider.
Il modello presuppone che tutti i futuri writer delle conversazioni rispettino
questa strategia; scritture SQL esterne che ripristinano vecchie versioni non sono
coperte da un trigger DB. Non sono introdotti merge automatici delle preferenze.

Riferimenti primari: [isolamento PostgreSQL](https://www.postgresql.org/docs/current/transaction-iso.html),
[funzioni temporali](https://www.postgresql.org/docs/current/functions-datetime.html),
[transazioni SQLAlchemy](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html).

## Errori e atomicità

| Caso | HTTP / esito |
| --- | --- |
| Token assente/non valido | 401 con `WWW-Authenticate: Bearer`, dependency esistente. |
| Conversazione inesistente/altrui | 404 `not_found`. |
| Input non valido | 422, provider non invocato. |
| Versione modificata | 409 `concurrent_update`, nessun retry LLM. |
| LLM non configurato, indisponibile o occupato | 503 con `ChatResponse.error`. |
| Timeout LLM | 504 con `ChatResponse.error`. |
| Estrazione strutturata non valida | 502 con `ChatResponse.error`. |
| Generazione fallita | 503 con requisiti acquisiti salvati, cache/proposte obsolete rimosse. |
| Errore DB o dati persistiti incompatibili | 503 con `detail.code`/messaggio fisso, nessuno stato parziale dichiarato salvato. |
| Requisiti incompleti, ambiguità o nessun itinerario/budget insufficiente | 200, domande o cause strutturate; non sono errori infrastrutturali. |

Per errori gestiti da `ConversationService`, il CAS salva il suo ultimo stato
coerente. Un fallimento di estrazione conserva i dati precedenti e avanza solo la
versione/timestamp del tentativo; un fallimento del planner conserva invece le
preferenze validamente estratte, senza vecchi risultati. Errori inattesi nella
costruzione/chiusura del provider non salvano una risposta incompleta e usano un
503 con `detail`. Nessun errore include eccezioni raw o diagnostica del provider.

Se UPDATE o commit falliscono, si esegue rollback e si risponde con errore di
persistenza, senza mostrare le nuove preferenze come salvate. Le operazioni usano
l'engine esistente con parametri SQL oscurati. Non vengono aggiunti log di
messaggi, credenziali, token o prompt.

## Esempio Swagger completo

Avviare il server con PostgreSQL, JWT e Groq configurati localmente secondo
[autenticazione](../core/AUTHENTICATION.md) e aprire `http://127.0.0.1:8000/docs`.
Non inserire mai chiavi Groq/JWT nei messaggi della chat.

1. `POST /api/v1/auth/register`: registrare nome/email/password di almeno 12 caratteri.
2. `POST /api/v1/auth/login`: inviare email/password, copiare `access_token`.
3. **Authorize → BearerAuth**: inserire il solo token, senza prefisso Bearer.
4. `POST /api/v1/conversations`: body `{}` o assente. Copiare l'`id` del 201.
5. Sullo stesso ID, `POST .../{id}/messages`, un messaggio per richiesta:

```json
{"message":"Vorrei andare in Spagna a giugno 2027, da MXP per quattro giorni."}
```

```json
{"message":"Siamo due, budget 500 euro a persona. Ci piacciono posti tranquilli e giardini."}
```

```json
{"message":"In realtà preferiremmo esperienze gastronomiche e laboratori di cucina locale."}
```

```json
{"message":"Genera nuovamente gli itinerari."}
```

6. Controllare `preferences`, `missing_fields`, `state`, `planning_result`,
   `reused_result` ed `error`. Date oltre il catalogo o inventario insufficiente
   possono produrre normalmente 200 con proposte vuote e cause strutturate.
7. `GET /api/v1/conversations/{id}` riprende il contesto anche dopo nuove sessioni
   HTTP/server; `GET /api/v1/conversations?limit=10&offset=0` elenca solo i propri dati.
8. Registrare/autenticare un secondo utente e tentare GET/POST sul primo ID:
   entrambi devono rispondere 404. Rimuovere Authorize produce 401.

L'esempio manuale usa Groq reale quando eseguito dall'utente. Durante
l'implementazione nessuna chiamata Groq reale è stata effettuata. La CLI resta
invariata: `..\.venv\Scripts\python.exe -m scripts.test_chat` dal backend.

## Test e file

Nuovi test: 17 unitari in `tests/test_chat_persistence.py`, 25 integrazioni in
`tests/test_conversations_api.py`. I test ordinari simulano Groq e disabilitano
gli embedding live. L'end-to-end usa PostgreSQL e JWT reali con sessioni nuove,
più messaggi, budget/viaggiatori, semantica, cache, ambiguità e prenotazione non
eseguita. Verifica inoltre che le sessioni auth/planner non abbiano transazioni
aperte durante estrazione e presentazione. La race HTTP impone che entrambe le
richieste abbiano lo stesso snapshot: un 200, un 409 e contesto identico al vincitore.
Un errore SQL forzato dopo l'UPDATE verifica rollback reale; un timestamp futuro
verifica precisione e monotonicità della versione.

Gli utenti di test hanno email UUID dedicate. I dati dei test HTTP sono committati
per poter verificare ripresa e concorrenza fra vere sessioni, poi rimossi in
`finally`. Fingerprint di tutte le tabelle prima/dopo identici: nessun dato utente
sintetico residuo, disponibilità modificate, itinerario di test o prenotazione.
La pulizia rimuove prima le associazioni, poi itinerari, conversazioni e utenti.
Le sequenze ID PostgreSQL possono avanzare anche con rollback; non vengono resettate.

Comandi eseguiti dal backend con la `.venv` della root:

```powershell
..\.venv\Scripts\python.exe -m pytest tests/test_chat_persistence.py -q
..\.venv\Scripts\python.exe -m pytest tests/test_conversations_api.py -q
..\.venv\Scripts\python.exe -m pytest -q
..\.venv\Scripts\python.exe -m pip check
```

La precedente baseline comprendeva 380 test distinti. Dopo l'integrazione
relazionale la suite ordinaria conta **410 passati**, con il solo embedding reale
opt-in eseguito separatamente offline. Risultati correnti, nuovi test e comandi
sono documentati in [ITINERARY_PERSISTENCE.md](ITINERARY_PERSISTENCE.md).
La baseline successiva è di 411 test distinti; il sistema di prenotazione aggiunge
le verifiche descritte nel [rapporto aggiornato](BOOKING.md).

File introdotti nella precedente implementazione Chat API: `app/repositories/conversation_repository.py`,
`app/services/conversation_persistence_service.py`, `app/schemas/chat.py`,
`app/routers/conversations.py`, `app/dependencies/conversations.py`,
i due file di test sopra e questo documento.
Modificati: `app/main.py` (router e redazione degli errori di validazione chat)
e `app/services/CONVERSATION.md` (rimando a questo flusso).

La successiva integrazione dello [storico](MESSAGE_HISTORY.md) estende ORM,
repository, schemi e migrazioni. Planner, RAG, motore conversazionale e CLI
restano invariati.
Nessuna nuova dipendenza o commit automatico.
Restano limiti MVP: cache senza TTL, paginazione offset non immutabile, assenza di
idempotency key e costo delle elaborazioni scartate sui conflitti. Un client che
perde la risposta dopo un commit deve prima recuperare il contesto, evitando un
reinoltro alla cieca. HTTPS e rate limiting restano necessari prima del rilascio.
