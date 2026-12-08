# Prenotazioni simulate transazionali

## Ambito e architettura

Ogni prenotazione è **simulata nel catalogo PostgreSQL locale**. Nessun pagamento,
fornitore reale o cancellazione di prenotazioni viene implementato.
La modifica dei viaggi confermati è descritta in [BOOKING_MODIFICATION.md](BOOKING_MODIFICATION.md).
Le sole disponibilità consumate dall'applicazione sono quelle locali, dopo una
conferma esplicita separata dalla selezione.

Non cambiano ORM, tabelle, colonne, migrazioni o dataset. Si riutilizzano `bookings`
con `UNIQUE(itinerary_id)`, `itineraries` e le tre associazioni esistenti.

| Componente | Responsabilità |
| --- | --- |
| `schemas/conversation.py`, `llm/prompts.py` | Estrazione di selettori letterali e annullamento, senza autorità di conferma |
| `ConversationService` | Segnala selezione/rifiuto; resta senza sessione SQL |
| `ConversationPersistenceService` | Ownership, versione, stato pubblico, dispatch deterministico, unico commit |
| `BookingService` | Selezione, riepilogo, controllo della conferma, validazione e transizione atomica |
| `BookingRepository` | Letture con ownership, lock ordinati, quantità aggregate, decrementi e inserimento senza commit |
| `ItineraryPersistenceService` | Validazione esistente e ricostruzione dei prezzi snapshot |
| `routers/bookings.py` | Letture JWT e lifecycle della modifica; conferma esclusivamente in chat |
| `DetachedSemanticSearch` | Chiude la lettura SQL prima di embedding e accesso vettoriale |

Il planner, l'algoritmo di ricerca, il RAG e la CLI non vengono riscritti.
`POST /api/v1/itineraries/generate` resta una generazione indipendente in sola
lettura. La composizione HTTP rilascia ora la sessione prima della ricerca
semantica, usando i DTO immutabili già materializzati dai repository.

## Selezione e autorità

Il contratto di estrazione aggiunge `selection`, obbligatorio ma nullable, e
`cancel_booking` agli intenti. Una selezione contiene soltanto:

```json
{
  "kind": "position",
  "value": "1",
  "quote": "Vorrei prenotare il primo itinerario."
}
```

Sono supportati `position`, `destination`, `itinerary_id` e `cheapest`.
Il provider non riceve strumenti SQL, prezzi o risorse da inventare. Può copiare
un ID letteralmente indicato dall'utente, ma tale valore rimane non attendibile.

Il backend verifica la citazione nel messaggio e risolve il selettore soltanto
fra le proposte persistite della conversazione, nello stesso ordine del planner.
Controlla proprietà dell'utente e della conversazione, appartenenza, stato
`proposed`, collegamenti JSONB e compatibilità delle preferenze. Un ID altrui,
di un'altra conversazione o inventato non è selezionabile.

Posizioni contraddittorie, destinazioni condivise da più proposte e pareggi sul
costo minimo richiedono un chiarimento. Più criteri compatibili possono restringere
la scelta, per esempio posizione e destinazione. L'LLM non può scegliere al posto
dell'utente fra candidati ambigui e non autorizza mai decrementi di inventario.

La selezione restituisce `pending_booking`, salva `booking_in_progress` e mostra
un riepilogo interamente deterministico: ID, destinazione, date, viaggiatori,
entrambi i voli con aeroporti/orari, albergo, camere/notti, attività e totale EUR.
Il testo dichiara che la prenotazione è simulata e che nulla è ancora riservato.

## Conferma in una richiesta successiva

Ogni selezione genera un nuovo codice casuale di 12 caratteri esadecimali e una
frase esatta, per esempio:

```text
Confermo la prenotazione dell'itinerario 102, codice a1b2c3d4e5f6.
```

Il client deve copiare `pending_booking.confirmation_message`; ID e codice sopra
sono soltanto un esempio. Il codice lega la conferma alla specifica selezione e
impedisce il riuso della vecchia frase anche se si annulla e si riseleziona lo
stesso ID. Non è una credenziale di autenticazione; il JWT rimane obbligatorio.

Il confronto usa l'intero messaggio, ignorando solo maiuscole/minuscole e spazi
esterni. Non si rimuovono virgolette, prefissi, suffissi o istruzioni. `sì`,
`confermo`, citazioni della frase, un ID senza codice o una conferma riferita a
un'altra selezione non autorizzano la transazione. Conferma e selezione non
possono essere completate con la stessa richiesta iniziale.

Il controllo è effettuato sia dal coordinatore chat sia da `BookingService`.
Il ramo di conferma non costruisce il provider, non chiama Groq o embedding e
non interpreta un intento LLM come consenso. Anche gli esiti e i riepiloghi di
prenotazione sono composti dal backend a partire dai record effettivi.

La selezione pendente viene rimossa per cambio preferenze/ambiguità,
rigenerazione, nuova selezione, rifiuto oppure proposta non più valida. Rifiuti
letterali come `No`, `Annulla la prenotazione`, `Non voglio più prenotare` e
`Non confermo la prenotazione` sono gestiti senza LLM. Formulazioni ulteriori
possono essere estratte come `cancel_booking`. Un'affermazione generica richiede
ancora la frase esatta; non conferma implicitamente.

## Stati

```mermaid
stateDiagram-v2
    collecting_requirements --> generating_itinerary: requisiti completi
    generating_itinerary --> itinerary_proposed: proposte salvate
    generating_itinerary --> collecting_requirements: nessun risultato / errore
    itinerary_proposed --> booking_in_progress: selezione valida
    booking_in_progress --> booking_in_progress: nuova selezione / chiarimento
    booking_in_progress --> itinerary_proposed: annullamento selezione
    booking_in_progress --> collecting_requirements: proposta cambiata / requisiti incompleti
    booking_in_progress --> generating_itinerary: modifica requisiti / rigenerazione
    booking_in_progress --> booked: conferma esatta e risorse valide
    booked --> booked: recupero / conferma ripetuta
```

`generating_itinerary` rimane una fase di elaborazione, non un marcatore scritto
prima di Groq: un crash non lascia la conversazione bloccata in generazione.

```mermaid
stateDiagram-v2
    proposed --> superseded: rigenerazione / altra proposta confermata
    proposed --> unavailable: prezzi, orari o risorse non più validi
    proposed --> booked: prenotazione atomica confermata
```

Alla riuscita: una sola riga `bookings.confirmed`, itinerario selezionato `booked`,
altre proposte attive `superseded`, conversazione `booked`, selezione rimossa e
ricevuta salvata. Gli itinerari già booked non vengono alterati. Per un altro
viaggio serve una nuova conversazione; il normale planner non può sovrascrivere
una conversazione booked.

## JSONB v3 e ripresa

Struttura esterna del documento iniziale:

```json
{
  "schema_version": 3,
  "conversation_state": {},
  "itinerary_ids": [],
  "pending_booking": null,
  "booking_receipt": null
}
```

Lo stato reale contiene tutti i campi di `ConversationState`, senza rinominare
preferenze o flag. Gli ID restano nell'ordine delle proposte del planner.

Durante la selezione `pending_booking` conserva `itinerary_id`,
`confirmation_code` e la **proposta originale completa del backend**. In particolare
conserva gli orari originali dalla cache di generazione: non prende gli orari da
un dettaglio ricostruito successivamente dal catalogo mutevole. Il riepilogo
mostrato e il controllo finale si riferiscono alla stessa proposta.

Dopo la conferma, `booking_receipt` conserva `booking_id`, `itinerary_id` e
`confirmation_message`; `pending_booking` è null e la cache delle offerte è
rimossa. La ricevuta serve al riconoscimento idempotente del reinvio esatto.
Le tabelle relazionali restano la fonte ufficiale per booking e prezzi.

- v1: preferenze, flag, ambiguità e domanda precedente conservati; offerte senza
  identità ufficiali da rigenerare, nessuna prenotazione inventata.
- v2: stato/cache/ID preservati; campi di prenotazione inizializzati a null.
- v3: selezione, codice e proposta originale riprendono da PostgreSQL anche con
  nuove istanze del servizio/sessione o dopo riavvio del backend.
- GET non riscrive versioni precedenti; la successiva scrittura usa v3.
- Versioni sconosciute o dati corrotti causano errore sanitizzato, senza azzerare
  preferenze o interpretare dati non validati come consenso.

## Lock globali e transazione

Tutte le conferme seguono lo stesso ordine:

1. Verifica dell'utente, lettura della conversazione con ownership, fine della
   transazione di lettura. Controllo deterministico della frase.
2. CAS sulla conversazione con `id`, `user_id` e `updated_at` originali. L'UPDATE
   acquisisce il lock e avanza la versione con il meccanismo esistente.
3. `SELECT FOR UPDATE` su tutti gli itinerari della conversazione, ID crescenti.
   Verifica della selezione pendente e assenza di una prenotazione già presente.
4. Quantità aggregate per ID e `SELECT FOR UPDATE` nei gruppi seguenti, sempre
   con ID crescenti: **Flight → HotelAvailability → ActivityAvailability → Hotel
   → Activity → Airport → City → Country**. I gruppi aggiuntivi proteggono i
   metadati essenziali controllati insieme alle disponibilità.
5. Verifica completa di ogni gruppo prima di qualunque decremento.
6. Decrementi dei posti dei voli, camere di ciascuna notte e posti degli slot.
7. Inserimento `bookings.confirmed`, aggiornamento itinerari, stato conversazione
   e JSONB finale, mantenendo la versione già assegnata dal CAS.
8. Unico commit del coordinatore applicativo. Nessun repository esegue commit.

Le generazioni usano lo stesso ordine conversazione → itinerari → risorse.
Prima degli inserimenti delle associazioni acquisiscono esplicitamente
`FOR KEY SHARE` ordinati su Flight, HotelAvailability e ActivityAvailability,
anticipando i lock impliciti delle FK. Questo evita di acquisire riferimenti in
ordine inverso rispetto a una prenotazione concorrente di un'altra conversazione;
non riserva o decrementa inventario.

Due conversazioni con risorse comuni si serializzano sulle righe del catalogo:
la seconda verifica le quantità aggiornate dopo il commit della prima. Lo stesso
ordine globale evita cicli fra writer che rispettano questo protocollo. Le
quantità ripetute per risorsa vengono sommate prima del controllo/decremento.

Due writer sulla stessa conversazione si serializzano sul CAS. Una rigenerazione
o nuova selezione vincente rende obsoleta la conferma precedente; una prenotazione
vincente impedisce al planner già in corso di salvare nuovi risultati. Il
perdente riceve 409 senza retry LLM automatici.

Qualunque errore SQL o inatteso produce rollback completo, anche se una parte
delle disponibilità era già stata aggiornata. Non rimangono decrementi, prenotazioni
o stati parziali. Le sequenze PostgreSQL possono avanzare anche con rollback.

Nessuna transazione/lock di persistenza, autenticazione o pianificazione rimane
aperta durante Groq. L'adattatore semantico rilascia anche la lettura del catalogo
prima di embedding/accesso vettoriale; i DTO del planner non dipendono più dalla
sessione. Una sessione sporca viene rifiutata, mai annullata silenziosamente.

## Ricontrollo del catalogo e rifiuti atomici

Si riutilizzano le validazioni del planner e del servizio di persistenza:
due voli coerenti, geografia, aeroporti, calendario, buffer, stesso albergo,
numero di camere/passeggeri/partecipanti, copertura di notti e giornate, budget e
somma dei costi. Si verifica inoltre che la partenza non sia già avvenuta.

Prezzi correnti letti **sotto lock** e confrontati esattamente agli snapshot
unitari; disponibilità correnti lette dalle righe SQL, mai dalla cache. Gli orari
correnti vengono confrontati con quelli originali conservati nel pending/JSONB.
Sono controllati anche capacità/stelle/nome dell'albergo, aeroporti e
nome/categoria/pubblico delle attività. Nessun rimpiazzo automatico di risorse.

| Problema | Esito |
| --- | --- |
| Prezzo differente | 409 `booking_problem.price_changed` |
| Posti/camere insufficienti o risorsa assente | 409 `resources_unavailable` |
| Partenza già avvenuta | 409 `departure_passed` |
| Orari, caratteristiche o proposta incompatibili | 409 `proposal_changed` |
| Versione/selezione modificata da un altro writer | 409 con `detail.code=concurrent_update` |

Nei primi quattro casi non avviene alcun decremento: la proposta ancora proposed
diventa `unavailable`, le altre proposte attive vengono rese `superseded`, la
selezione/cache vengono rimosse e la conversazione torna a
`collecting_requirements`, conservando le preferenze. Queste modifiche di stato
vengono committate atomicamente. Serve una nuova generazione e una nuova conferma;
gli snapshot precedenti non vengono ritoccati. Stati superseded/unavailable già
presenti non vengono trasformati in booked.

## Idempotenza e vincoli

Il vincolo `UNIQUE(bookings.itinerary_id)` rimane la protezione SQL finale. Il
controllo sotto lock della conversazione impone una sola prenotazione confermata
per conversazione, senza aggiungere colonne o vincoli. Tutti i futuri writer
devono rispettare lo stesso protocollo; SQL esterno che lo ignora non è coordinato.

Un reinvio della stessa frase dopo commit restituisce la prenotazione esistente
dell'utente, senza decrementi e senza Groq. Anche due conferme identiche sullo
stesso snapshot restituiscono lo stesso booking: il perdente del CAS annulla la
propria transazione, rilegge la ricevuta e verifica la corrispondenza esatta.
È coperto il caso di risposta HTTP persa dopo un commit riuscito.

Altri messaggi su una conversazione booked restituiscono deterministicamente il
booking con `booking_problem.already_booked`; non selezionano o prenotano altri
itinerari. Una conferma precedente a una nuova selezione non corrisponde al nuovo
codice e non può consumare disponibilità.

## Prezzi confermati e limite dello schema

Tutti gli importi sono `Decimal`. `price_snapshot` resta unitario per passeggero,
camera/notte o partecipante; il totale moltiplica ogni quantità una sola volta.
Il booking punta all'itinerario e ricostruisce i costi dai suoi snapshot, non dai
prezzi attuali. Variazioni successive del catalogo non cambiano il prezzo confermato.

Lo schema relazionale non conserva copie storiche di descrizioni e orari. Prima
di confermare questa limitazione è gestita confrontando la proposta originale
nel JSONB. Dopo la conferma i GET continuano a leggere descrizioni/orari dal
catalogo corrente e dichiarano `catalog_information_is_current: true`; i prezzi
restano storici (`prices_are_snapshots: true`). Non si promette uno storico completo
di ogni metadato senza una futura estensione di schema.

## API e sicurezza

| Endpoint | Risposta |
| --- | --- |
| `GET /api/v1/bookings` | Pagina `items`, `total`, `limit`, `offset`, solo proprie prenotazioni |
| `GET /api/v1/bookings/{booking_id}` | Booking ID, stato, timestamp e dettaglio itinerario con costi confermati |
| `POST /api/v1/conversations/{conversation_id}/messages` | Unico ingresso di selezione e conferma |

JWT tramite `get_current_user` per tutte le operazioni. Elenco ordinato
`created_at DESC, id DESC`; `limit` 1–100 (default 20), `offset` 0–1.000.000.
Inesistente/altrui → stesso 404; senza token → 401; input invalido → 422;
errore infrastrutturale → 503 sanitizzato. La paginazione offset non è uno
snapshot immutabile se arrivano nuove prenotazioni fra richieste.

La Chat API aggiunge `pending_booking`, `booking` e `booking_problem`; il body
di ingresso rimane soltanto `message`. Non accetta prezzi, risorse, stato o user ID.
Gli endpoint di modifica avviano/annullano soltanto la procedura; il cambio del
viaggio prenotato richiede sempre la conferma esatta nel dialogo.
Nessun log di prompt, chiavi o credenziali viene aggiunto.

## Procedura manuale Swagger

Dal backend, con PostgreSQL/Groq/JWT già configurati localmente:

```powershell
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

1. Aprire `http://127.0.0.1:8000/docs`. Registrarsi con
   `POST /api/v1/auth/register`, fare login e inserire il solo access token in
   **Authorize → BearerAuth**. Non inserire chiavi Groq nei messaggi.
2. Creare una conversazione con `POST /api/v1/conversations`, body `{}`;
   conservare l'ID restituito.
3. Inviare a `POST /api/v1/conversations/{id}/messages`:

   ```json
   {"message":"Vorrei un viaggio in Italia a marzo 2027, da MXP, quattro giorni per due persone, budget totale 1000 euro. Ci interessano cultura e gastronomia. Genera gli itinerari."}
   ```

   Rispondere alle domande fino a ottenere proposte. Date/inventario fuori catalogo
   possono produrre normalmente proposte vuote con cause strutturate.
4. Inviare `{"message":"Vorrei prenotare il primo itinerario."}`. Verificare
   `state=booking_in_progress`, riepilogo SIMULATO, `pending_booking` e assenza di
   un booking. In alternativa selezionare un ID della stessa conversazione o una
   destinazione non ambigua. In caso di ambiguità specificare la posizione/ID.
5. Eseguire GET conversazione, eventualmente dopo riavvio del backend: selezione,
   proposta originale e `confirmation_message` devono essere ancora disponibili.
6. Inviare `{"message":"sì"}`: nessuna prenotazione. Copiare poi **esattamente**
   `pending_booking.confirmation_message` come `message` in una richiesta nuova.
   Non usare ID/codice degli esempi della documentazione.
7. Verificare `state=booked`, `booking.status=confirmed`, `booking.simulated=true`,
   `pending_booking=null`; annotare `booking_id` e `itinerary_id`. Il riepilogo
   dichiara l'esito simulato e il costo confermato.
8. Aprire `GET /api/v1/bookings` e `GET /api/v1/bookings/{booking_id}`: confrontare
   snapshot unitari × quantità, componenti e totale. Il dettaglio dell'itinerario
   deve essere booked; le altre proposte della conversazione superseded.
9. Reinviare la stessa conferma: stesso `booking_id` e nessun ulteriore consumo.
   Chiedere di rigenerare: la conversazione rimane booked e invita a crearne una
   nuova per un altro viaggio.
10. In una nuova conversazione selezionare, inviare `Annulla la selezione`, poi
    tentare la vecchia frase: nessun booking. Riselezionare anche lo stesso ID:
    il codice deve cambiare.
11. Autenticare un secondo account e tentare i GET del primo booking/conversazione:
    404. Rimuovere Authorize: 401. Verificare pagine con `limit=1&offset=0/1`.

Le prove di variazione prezzi/orari, esaurimento stock, rollback e concorrenza sono
automatizzate su copie isolate delle risorse: non richiedono di modificare il
dataset manualmente. Le prove Swagger invocano Groq reale soltanto quando
eseguite dall'utente; nessuna chiamata reale è avvenuta durante l'implementazione.

La CLI `..\.venv\Scripts\python.exe -m scripts.test_chat` resta utilizzabile per
conversazione/generazione in memoria. Senza persistenza non può prenotare e lo
dichiara esplicitamente, senza consumare disponibilità.

## Test e verifica integrità

I test unitari coprono selettori/ambiguità, evidenza letterale, conferme esatte,
citazioni/injection, cambio codice, riepilogo, JSONB v1/v2/v3, quantità aggregate
e rifiuto di sessioni sporche prima di embedding.

Le integrazioni usano JWT e PostgreSQL reali con Groq simulato e risorse dedicate:
copie di voli, alberghi, attività e disponibilità. Il dataset originario non viene
consumato. Le copie vengono eliminate in ordine FK insieme a booking, associazioni,
itinerari e utenti UUID di test. Il fingerprint di tutte le tabelle prima/dopo
deve essere identico; le sequenze ID non vengono resettate.

Sono coperti selezione/ripresa/conferma, decrementi esatti, prezzi/costi storici,
prezzi/orari/capacità/caratteristiche cambiati, anche prima della selezione,
scorte insufficienti, date trascorse, proposte obsolete, rifiuto/annullamento,
cross-user/cross-conversation, pagine e API, rollback SQL reale dopo un decremento
già flushato e idempotenza dopo una risposta persa.

Le race reali coprono due conferme identiche, due utenti sugli ultimi posti,
conferme per proposte diverse nella stessa conversazione, nuova selezione o
rigenerazione contro conferma in entrambi gli ordini e generazione di un'altra
conversazione su risorse condivise. Le verifiche di transazione durante Groq e
ricerca semantica usano provider/adattatori finti che controllano tutte le sessioni.

Comandi eseguiti dalla directory `backend` con la `.venv` della root:

```powershell
..\.venv\Scripts\python.exe -m pytest tests/test_booking_service.py tests/test_bookings_api.py -x -q
..\.venv\Scripts\python.exe -m pytest tests/test_conversations_api.py tests/test_persisted_itineraries_api.py -x -q
..\.venv\Scripts\python.exe -m pytest -q
..\.venv\Scripts\python.exe -m pip check
git diff --check
```

Il test embedding reale è opt-in e viene eseguito separatamente offline con il
modello locale già in cache, senza Groq:

```powershell
..\.venv\Scripts\python.exe -c "import os; os.environ['RUN_REAL_EMBEDDINGS']='1'; os.environ['HF_HUB_OFFLINE']='1'; os.environ['HF_HUB_DISABLE_PROGRESS_BARS']='1'; import pytest; raise SystemExit(pytest.main(['tests/test_real_embeddings.py','-q','-s']))"
```

Risultati:

- Suite completa: **492 passati, 1 opt-in saltato**, in 225,71 s.
- Embedding reale offline: **1 passato**, in 49,61 s.
- Totale: **493 test distinti passati**, mantenendo i 411 precedenti e
  aggiungendo **82 test** (32 unitari, 50 integrazioni).
- `pip check`: `No broken requirements found.`
- OpenAPI verificato: JWT, sole letture booking, body chat invariato e risposta
  `PlanningResult` del POST diretto invariata, nessun `now` esposto.
- `git diff --check` riuscito; Git segnala soltanto la conversione LF/CRLF
  prevista dalla configurazione locale.
- Hash invariati su **34 file protetti**: ORM, migrazioni, dataset/script seed,
  planner, servizio generazione, preferenze, presenter, RAG, CLI, configurazione,
  database, dipendenze dichiarate e autenticazione.
- Nessuna chiamata Groq reale, nessuna nuova dipendenza, nessun commit.

## File interessati

Creati, percorsi relativi a `backend`:

- `app/repositories/booking_repository.py`
- `app/services/booking_service.py`
- `app/services/detached_semantic_search.py`
- `app/schemas/booking.py`
- `app/routers/bookings.py`
- `tests/test_booking_service.py`
- `tests/test_bookings_api.py`
- `app/services/BOOKING.md`

Modificati:

- `app/main.py` (registrazione router)
- `app/dependencies/conversations.py` (confine transazionale della ricerca semantica)
- `app/llm/prompts.py`, `app/schemas/conversation.py` (estrazione selezione/rifiuto)
- `app/schemas/chat.py` (v3 e contratti pubblici)
- `app/services/conversation_service.py` (segnali di selezione/rifiuto; CLI senza prenotazioni)
- `app/services/conversation_persistence_service.py` (coordinamento e conferma)
- `app/repositories/itinerary_repository.py`, `app/services/itinerary_persistence_service.py`
  (ordine dei lock delle FK)
- `app/routers/conversations.py`, `app/routers/itineraries.py` (Swagger e confine embedding)
- `tests/test_chat_persistence.py`, `tests/test_conversation_service.py`,
  `tests/test_conversations_api.py`, `tests/test_groq_provider.py`,
  `tests/test_itineraries_endpoint.py`, `tests/test_itinerary_persistence.py`,
  `tests/test_persisted_itineraries_api.py`
  (contratto estrazione, v3, nuovo comportamento e cleanup FK)
- `app/services/CHAT_API.md`, `CONVERSATION.md`, `ITINERARY_PERSISTENCE.md`, `README.md`

## Limiti residui

Prenotazioni solo simulate, senza fornitori, pagamenti o annullamenti dei booking.
Per modificare un viaggio booked occorre la procedura esplicita dedicata.
Nessuna scadenza automatica delle selezioni e nessun inventario
riservato prima della conferma. La comprensione delle formulazioni naturali resta
soggetta all'accuratezza del provider; i selettori non provati richiedono chiarimenti.
I test mock non misurano qualità o latenza di Groq reale.

Storico completo di descrizioni/orari non disponibile nello schema attuale;
prezzi confermati invece immutati. La regola di un booking per conversazione
richiede che tutti i writer rispettino il protocollo applicativo. Nessuna nuova
dipendenza, migrazione, modifica ORM o commit automatico.
