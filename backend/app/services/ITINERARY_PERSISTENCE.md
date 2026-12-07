# Persistenza relazionale degli itinerari

Questo documento descrive lo strato di generazione/persistenza. Il successivo
[sistema di prenotazione](BOOKING.md) aggiunge JSONB v3, selezione, conferma e
transizioni `booked`/`unavailable`; risultati correnti dei test nel relativo rapporto.

## Flusso e responsabilità

La Chat API autenticata salva le nuove proposte del planner nelle tabelle già
esistenti `itineraries`, `itinerary_flights`, `itinerary_hotels` e
`itinerary_activities`. Non sono necessari modifiche ORM, migrazioni o dipendenze.
`ConversationService`, planner, RAG e CLI rimangono invariati.

```text
get_current_user -> lettura conversazione e cache con ownership -> rollback
  -> ConversationService / Groq
     -> planner con sessione separata READ ONLY, chiusa prima della presentazione
  -> chiusura provider
  -> CAS conversazione -> validazione -> supersessione -> nuovi itinerari/risorse
  -> proiezione relazionale -> JSONB v3 e fase conversazione -> unico commit
```

- `repositories/itinerary_repository.py`: letture con ownership, caricamento
  dei grafi e del catalogo, lock ordinati, inserimenti senza commit.
- `services/itinerary_persistence_service.py`: coerenza dei risultati, prezzi
  snapshot, ricostruzione delle risposte e ciclo di vita.
- `services/conversation_persistence_service.py`: coordina il lavoro senza
  transazioni durante Groq e rende atomiche tutte le scritture.
- `schemas/persisted_itinerary.py`: proposta salvata, dettaglio, riepilogo e pagina.
- `routers/itineraries.py`: elenco e dettaglio autenticati; generazione diretta
  ancora separata e in sola lettura.

Il client invia soltanto messaggi alla chat. Non può specificare prezzi, risorse,
proposte complete, proprietari o stati da salvare. I risultati provengono dal
planner del backend. Il CAS controlla utente, conversazione e versione prima di
qualsiasi scrittura di itinerari; le letture verificano anche la corrispondenza
fra proprietario dell'itinerario e proprietario della conversazione.

## Snapshot economici

Gli importi restano `Decimal`, con precisione compatibile con `Numeric(12, 2)`.
Le associazioni hanno quantità separate dal prezzo; `price_snapshot` è unitario:

| Associazione | Unità del prezzo | Quantità | Costo complessivo |
| --- | --- | --- | --- |
| `itinerary_flights` | Un passeggero, una direzione | `passengers` | snapshot × passeggeri |
| `itinerary_hotels` | Una camera, una notte | `rooms` | snapshot × camere |
| `itinerary_activities` | Un partecipante, uno slot | `participants` | snapshot × partecipanti |

`itineraries.total_price` deve corrispondere alla somma di questi costi, con
ciascuna quantità moltiplicata una sola volta. Il dettaglio ricostruisce tutte le
componenti dagli snapshot e controlla la somma. Non utilizza i prezzi attuali del
catalogo, neppure per una proposta ancora `proposed`.

La generazione fotografa i prezzi selezionati dal planner. Il salvataggio non
riesegue la ricerca, non applica prezzi più recenti e non prenota inventario.
Prezzi e disponibilità vengono verificati dal nuovo servizio durante la conferma.

Lo schema esistente conserva gli snapshot economici, ma non copie storiche di
descrizioni, nomi, capacità e orari. Questi metadati vengono letti dal catalogo
corrente. Il dettaglio espone `prices_are_snapshots: true` e
`catalog_information_is_current: true`. Budget e punteggi non hanno colonne
relazionali: sono metadati della cache chat, assenti dal dettaglio storico.

## Validazione prima degli inserimenti

Si riutilizza `ItineraryPlanner._validate` senza duplicare ricerca e algoritmo:
copertura giornaliera, notti, capacità, buffer temporali, costi e budget.
Il livello di persistenza aggiunge verifiche degli ID contro il catalogo:

- paese, città, timezone, aeroporto di partenza, mese/anno e date locali;
- due voli con direzioni opposte, aeroporti coerenti, orari e passeggeri;
- stesso albergo per tutte le notti, città, date e numero corretto di camere;
- slot attività nella destinazione e giornata previste, orari e partecipanti;
- assenza di slot attività duplicati, prezzi finiti, non negativi e al centesimo;
- totale entro budget e coerente con le quantità e i prezzi unitari.

Tutte le proposte sono validate prima di supersedere quelle precedenti. Un errore
di validazione o inserimento annulla l'intera transazione con risposta sanitizzata.
Non vengono esposti traceback, SQL, credenziali o prompt.

## Identità, cache e versioni JSONB

Il documento corrente ha questa struttura esterna:

```json
{
  "schema_version": 3,
  "conversation_state": {"preferences": {}, "last_result": null},
  "itinerary_ids": [],
  "pending_booking": null,
  "booking_receipt": null
}
```

L'esempio abbrevia lo stato; la serializzazione reale conserva tutti i campi di
`ConversationState`. Gli ID sono positivi, unici e nell'ordine delle proposte del
planner e della presentazione LLM: posizione `i` del risultato corrisponde alla
posizione `i` di `itinerary_ids`. Ogni proposta pubblica aggiunge `itinerary_id`
e `status: proposed`; l'envelope JSONB non viene esposto al client.

Il riuso verifica ID, proprietario, conversazione, stato `proposed`, risorse,
quantità e prezzi contro le righe ufficiali. Le componenti economiche della
risposta vengono poi proiettate dal database relazionale. Nessun nuovo inserimento
avviene nel riuso, comprese risposte informative con cache compatibile.

Un collegamento assente/incompatibile non viene mostrato come proposta salvata:
la lettura prepara uno stato senza cache e richiede una nuova generazione.
`requires_regeneration` segnala questo caso quando i requisiti sono completi.
Un conflitto rilevato dopo l'elaborazione restituisce 409 e rollback.

Compatibilità con documenti precedenti:

- `{}` resta uno stato iniziale valido.
- v1 conserva preferenze, anno inferito, interessi noti, ambiguità e domanda
  precedente. La sola cache senza ID ufficiali viene rimossa dalla vista in memoria.
- Un GET non riscrive il documento v1 né crea itinerari. Il primo messaggio salva
  v3; quando avviene una nuova generazione, crea le identità relazionali.
- v2 conserva stato e identità già persistite, aggiungendo i campi di prenotazione
  null; nessuna selezione o conferma viene inventata durante la conversione.
- Versioni sconosciute o JSON non valido producono errore sicuro, senza cancellare
  preferenze o tentare conversioni arbitrarie.

## Ciclo di vita

| Evento | Risultato relazionale |
| --- | --- |
| Prima generazione valida | Nuove proposte `proposed` con tutte le associazioni |
| Riuso cache compatibile | Stessi ID e nessun inserimento |
| Rigenerazione esplicita | Vecchie `proposed` → `superseded`, nuove righe e nuovi ID |
| Cambio requisiti con nuove proposte | Sostituzione atomica delle proposte precedenti |
| Preferenze incomplete/ambigue | Vecchie `proposed` → `superseded`, cache non selezionabile |
| Nessun risultato | Vecchie proposte obsolete superseded, cause strutturate, HTTP 200 |
| Errore planner dopo cambio requisiti | Nuovi requisiti conservati, vecchie proposte superseded |
| Errore estrazione senza cambio requisiti | Proposte compatibili e ID conservati |
| Riga già `booked` | Stato e risorse invariati |

Le righe obsolete restano consultabili come storico. Una chiarificazione dopo
ambiguità richiede nuove proposte: gli ID superseded non vengono riattivati.
Lo strato di generazione non effettua transizioni verso `booked` o `unavailable`.
Queste appartengono al nuovo servizio [BookingService](BOOKING.md), che applica
la conferma esplicita e i lock. La generazione non modifica le disponibilità.

## Transazione, versione e ordine dei lock

L'autenticazione e le letture iniziali terminano con rollback prima di Groq.
Anche il planner chiude la propria sessione prima della presentazione. Il provider
viene chiuso prima di iniziare la transazione di persistenza.

Ordine da rispettare anche nei futuri writer/prenotazioni:

1. CAS sulla conversazione con `user_id`, `id` e `updated_at` dello snapshot.
   L'UPDATE prende il lock della conversazione e avanza la versione con
   `greatest(clock_timestamp(), updated_at + interval '1 microsecond')`.
2. Controllo dei risultati backend contro preferenze e catalogo.
3. Lock delle vecchie righe `proposed` in ordine crescente di ID; supersessione.
4. Inserimento delle nuove proposte nell'ordine del planner e relative risorse.
5. Salvataggio finale di JSONB v3 con ID ordinati e fase pubblica coerente,
   mantenendo la versione già assegnata dal CAS.
6. Unico commit del servizio applicativo.

La prenotazione acquisisce dopo questi lock quelli delle disponibilità in ordine
globale deterministico. La generazione acquisisce soltanto i lock `FOR KEY SHARE`
necessari alle FK, esplicitamente ordinati per Flight, HotelAvailability e
ActivityAvailability prima degli inserimenti: nessuna riserva di inventario.
Nessun repository esegue commit. Le scritture CAS intermedie restano invisibili
agli altri reader fino al commit. Qualunque errore annulla JSONB, versione, stati,
genitori e figli. Le sequenze PostgreSQL possono avanzare anche dopo rollback.

Due richieste sul medesimo snapshot possono eseguire entrambe LLM/planner; soltanto
una supera il CAS. La perdente riceve 409 prima di inserire itinerari, senza
orfani né retry LLM automatici. Il client ricarica il contesto prima di riprovare.
Tutti i writer futuri devono rispettare CAS e ordine dei lock; scritture SQL
esterne che ignorano il protocollo non sono coordinate automaticamente.

## API

Tutti gli endpoint richiedono `get_current_user` e Bearer JWT.

| Endpoint | Contratto |
| --- | --- |
| `GET /api/v1/itineraries` | `items`, `total`, `limit`, `offset`; solo propri itinerari, ordine `id DESC` |
| `GET /api/v1/itineraries/{itinerary_id}` | Dettaglio con destinazione, date, viaggiatori, voli, notti, attività e costi snapshot |
| `POST /api/v1/itineraries/generate` | Generazione diretta invariata, sola lettura, nessun ID persistente creato |

Filtri elenco: `conversation_id` e `status` (`proposed`, `superseded`,
`unavailable`, `booked`). `limit` 1–100, default 20; `offset` 0–1.000.000.
L'ORM non ha timestamp sugli itinerari: l'ordine stabile usa l'ID. La paginazione
offset non è uno snapshot immutabile in presenza di nuovi inserimenti.
ID validi inesistenti/altrui restituiscono lo stesso 404; token assente → 401,
input non valido → 422, errore interno di lettura → 503 sanitizzato.

## Verifica manuale Swagger

Dal backend, con PostgreSQL, JWT e Groq già configurati:

```powershell
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

1. Aprire `http://127.0.0.1:8000/docs`. Registrarsi tramite `/api/v1/auth/register`,
   poi fare login e inserire il solo access token in **Authorize → BearerAuth**.
2. Creare una conversazione con `POST /api/v1/conversations`, body `{}`;
   conservare l'ID restituito.
3. Inviare a `POST /api/v1/conversations/{id}/messages`:

   ```json
   {"message":"Vorrei un viaggio in Italia a marzo 2027, da MXP, quattro giorni per due persone, budget totale 1000 euro. Ci interessano cultura e gastronomia. Genera gli itinerari."}
   ```

   Rispondere alle eventuali domande. Il risultato dipende dal catalogo disponibile;
   proposte vuote con cause strutturate sono un esito valido.
4. Quando ci sono proposte, annotarne gli `itinerary_id` nell'ordine della risposta.
   Consultare `GET /api/v1/itineraries?conversation_id={id}&status=proposed&limit=2&offset=0`;
   verificare totale, pagina e seconda pagina con `offset=2`.
5. Aprire ogni `GET /api/v1/itineraries/{itinerary_id}`: confrontare quantità,
   snapshot unitari, costi delle componenti e `total_price` con la proposta chat.
6. Chiedere di mostrare gli itinerari già proposti: se il servizio riconosce il
   riuso, `reused_result` è true, gli ID restano uguali e il conteggio non cresce.
7. Inviare `{"message":"Genera nuovamente gli itinerari."}`: nuove proposte con nuovi
   ID. I vecchi ID restano recuperabili con stato `superseded`; verificarli anche
   con il filtro `status=superseded`.
8. Riavviare il backend e ripetere GET conversazione/dettagli: stato e snapshot
   provengono da PostgreSQL, senza una nuova chiamata LLM.
9. Usare un secondo account e tentare gli stessi ID: 404. Rimuovere il token: 401.
10. Eseguire il POST diretto `/api/v1/itineraries/generate` con preferenze valide:
    verificare che l'elenco salvato non cresca.

Per una conversazione preesistente v1, GET conserva le preferenze ma non mostra
offerte senza ID ufficiali; completare i requisiti e richiedere una nuova
generazione per ottenere proposte salvate v3. Queste prove manuali chiamano Groq
reale solo quando eseguite dall'utente, mai durante l'implementazione.

## Test e verifiche

- 23 nuovi test unitari: prezzi unitari/quantità, coerenza geografica e temporale,
  requisiti, importi non validi, conversione v1 e collegamenti v2 ordinati.
- 8 nuove integrazioni su PostgreSQL: grafo completo, nuove sessioni, JWT e
  ownership, pagine/filtri, storico, cache, rigenerazione, ambiguità, errori,
  protezione `booked`, v1, prezzi storici, rollback e race fra due generazioni.
- Variazioni di prezzo del catalogo limitate a una transazione non committata e
  annullata; nessun dataset viene modificato permanentemente.
- Errore SQL forzato dopo inserimento di genitore e figli: nessuna riga residua,
  JSONB/versione e vecchi stati invariati.
- Due generazioni concorrenti concluse prima del CAS: un 200, un 409, soltanto il
  grafo vincitore. Durante estrazione/presentazione non ci sono transazioni aperte.
- Cleanup dei soli utenti UUID di test: associazioni → itinerari → conversazioni
  → utenti. Fingerprint prima/dopo di tutte le tabelle identici, incluse
  disponibilità e `bookings`. Le sequenze non vengono resettate.
- Suite completa: **410 passati, 1 opt-in saltato**, in 103,85 s; embedding reale
  passato separatamente offline con modello locale già disponibile, in 44,59 s.
  Totale: **411 test distinti passati**, di cui 31 nuovi.
- `pip check`: nessuna dipendenza incompatibile. Nessuna chiamata Groq reale.
- Hash invariati su tutti i 35 file protetti; `git diff --check` riuscito.

Comandi dalla directory `backend` usando la `.venv` della root:

```powershell
..\.venv\Scripts\python.exe -m pytest tests/test_itinerary_persistence.py -q
..\.venv\Scripts\python.exe -m pytest tests/test_persisted_itineraries_api.py -q
..\.venv\Scripts\python.exe -m pytest -q
..\.venv\Scripts\python.exe -m pip check
..\.venv\Scripts\python.exe -c "import os; os.environ['RUN_REAL_EMBEDDINGS']='1'; os.environ['HF_HUB_OFFLINE']='1'; os.environ['HF_HUB_DISABLE_PROGRESS_BARS']='1'; import pytest; raise SystemExit(pytest.main(['tests/test_real_embeddings.py','-q','-s']))"
```

## File interessati e limiti

Percorsi relativi a `backend`:

| Creati | Modificati |
| --- | --- |
| `app/repositories/itinerary_repository.py` | `app/repositories/conversation_repository.py` |
| `app/services/itinerary_persistence_service.py` | `app/services/conversation_persistence_service.py` |
| `app/schemas/persisted_itinerary.py` | `app/schemas/chat.py` |
| `tests/test_itinerary_persistence.py` | `app/routers/itineraries.py` |
| `tests/test_persisted_itineraries_api.py` | `app/routers/conversations.py` |
| `app/services/ITINERARY_PERSISTENCE.md` | `tests/test_chat_persistence.py` |
| | `tests/test_conversations_api.py` |
| | `app/services/CHAT_API.md` |
| | `app/services/CONVERSATION.md` |
| | `app/services/README.md` |

La sola generazione non crea prenotazioni o riserve; nessuna modifica a ORM, migrazioni, dataset,
algoritmo del planner, autenticazione, RAG o CLI. Nessuna nuova dipendenza o commit.
Restano cache senza TTL, assenza di idempotency key e costo delle elaborazioni
scartate nei conflitti. Se una risposta viene persa dopo il commit, ricaricare il
contesto prima di reinviare una rigenerazione. Lo schema attuale non permette di
ricostruire descrizioni/orari storici se il catalogo cambia.
