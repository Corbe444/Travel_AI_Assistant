# Modifica delle prenotazioni simulate

## Architettura e compatibilità

`BookingModificationService` estende i controlli deterministici di `BookingService`.
`ConversationPersistenceService` gestisce lifecycle, conversazione e commit unico.
Il planner, il servizio conversazionale, il RAG e i provider esistenti sono riutilizzati;
il modello LLM può estrarre preferenze e selettori, mai autorizzare una modifica.

Non occorrono migrazioni, nuove dipendenze o modifiche ORM. Si riutilizzano:

- `Booking.id`: identità stabile della prenotazione confermata;
- `Booking.itinerary_id`: cambia soltanto alla conferma riuscita;
- `Itinerary.status`: originale `booked` durante la procedura, poi `superseded`;
  alternativa selezionata `proposed` → `booked`; altre proposte `superseded`;
- JSONB v3: estensione additiva con campi opzionali `modification` e
  `modification_history`. Envelope v1/v2/v3 precedenti restano leggibili;
  i campi nuovi sono omessi quando non utilizzati.

Esiste una sola prenotazione attiva per conversazione attraverso il protocollo
applicativo sotto lock della conversazione, come nel flusso di prima prenotazione.
Nessun itinerario storico viene cancellato. Il vincolo SQL `UNIQUE(itinerary_id)`
rimane in vigore; non sostituisce il protocollo per eventuali writer esterni.

## Stato persistente

`modification` contiene token casuale della procedura, booking ID, snapshot completo
dell'itinerario originale, `ConversationState` e ricevuta originali. Lo snapshot
conserva prezzi, quantità e dati presentati all'avvio, anche durante il confronto.
La ricevuta originale resta presente e il booking resta consultabile dalle API
di lettura mentre la chat attraversa `collecting_requirements`,
`itinerary_proposed`, `booking_in_progress`. La modalità è esplicita nel JSONB
e nella risposta pubblica `modification`; non richiede un nuovo stato SQL.

Alla conferma: stato `booked`, ricevuta del nuovo itinerario, modalità rimossa,
record append-only nell'envelope con ID procedura, booking, vecchio/nuovo itinerario,
prezzi e timestamp. All'annullamento: ripristino esatto dello stato/preferenze e
della ricevuta precedenti, alternative invalidate e record `cancelled`.
Lo storico pubblico resta nel modello `Message`, mai ripristinato o cancellato.
L'estensione JSONB è un audit applicativo; non è un registro immutabile contro
modifiche amministrative dirette.

```mermaid
stateDiagram-v2
    booked --> collecting_requirements: avvio modifica (originale attivo)
    collecting_requirements --> itinerary_proposed: generazione alternative
    itinerary_proposed --> booking_in_progress: selezione + challenge
    booking_in_progress --> itinerary_proposed: annulla selezione
    booking_in_progress --> collecting_requirements: modifica preferenze
    booking_in_progress --> booked: conferma atomica del nuovo viaggio
    collecting_requirements --> booked: annulla modifica e ripristina originale
    itinerary_proposed --> booked: annulla modifica e ripristina originale
    booking_in_progress --> booked: annulla modifica e ripristina originale
```

L'avvio elimina soltanto la cache delle proposte: conserva requisiti, provenienza
delle inferenze e flag conversazionali. Non genera alternative automaticamente.
In caso di errore provider resta recuperabile la modalità di modifica già avviata.
Refresh, nuova istanza del servizio o riavvio del processo rileggono lo stesso
documento, selezione e challenge; non dipendono da memoria del processo/browser.

## API autenticate

### Avvio/ripresa

`POST /api/v1/bookings/{booking_id}/modification`

```json
{"expected_itinerary_id": 102}
```

Restituisce `200 ConversationDetail`, senza chiamate LLM o aggiornamenti stock.
Lo stesso avvio sulla procedura attiva restituisce lo stato esistente e non
duplica lo storico. Il confronto con l'ID attivo protegge un dashboard obsoleto.
Viaggio già iniziato o booking cambiato → 409; altrui/inesistente → stesso 404;
token mancante → 401; input invalido → 422; errore interno → 503 sanitizzato.

### Raccolta, generazione, selezione, conferma

Usare `POST /api/v1/conversations/{conversation_id}/messages`, body `message`.
Tutte le preferenze esistenti possono cambiare: paese, mese/anno, durata,
viaggiatori, aeroporto, budget, categorie e preferenze testuali. I controlli
Pydantic/deterministici e il planner restano invariati.

La risposta mantiene `booking` originale e aggiunge `modification` con snapshot,
prezzo originale e, dopo la selezione, nuovo totale e differenza economica calcolati
dal server con `Decimal`. `pending_booking` contiene il nuovo itinerario e una
challenge del tipo:

```text
Confermo la modifica aabbcc112233 della prenotazione 88, da itinerario 102 a 108, codice 123456abcdef.
```

La conferma è confrontata integralmente, senza accettare citazioni, testo aggiunto,
conferme generiche o codici di selezioni/procedure precedenti. Token procedura,
booking, originale, alternativa e token selezione sono associati dal server.
La conferma non chiama provider o planner. Dopo successo, il retry esatto restituisce
la ricevuta già salvata, senza inventario o messaggi duplicati. Due conferme
concorrenti condividono CAS/lock e producono un solo aggiornamento.

`Annulla la selezione` rimuove soltanto la challenge: la modifica resta attiva.
L'annullamento dell'intera modifica usa l'endpoint seguente oppure una richiesta
esplicita in linguaggio naturale nella stessa Chat API.

### Annullamento procedura

`POST /api/v1/bookings/{booking_id}/modification/cancel`

```json
{"modification_id": "aabbcc112233"}
```

Restituisce `200 ConversationDetail` ripristinato. Non è cancellazione del booking.
Un retry della stessa operazione annullata è idempotente. Il token di una vecchia
procedura non può annullarne una nuova: 409 con recupero obbligatorio dello stato.
L'annullamento è consentito anche se la partenza è nel frattempo avvenuta: serve
solo a chiudere la procedura, senza cambiare la prenotazione.

### Annullamento tramite linguaggio naturale

Con modalità di modifica attiva, la chat riconosce deterministicamente frasi
complete come `Voglio mantenere la prenotazione precedente.`, `Preferisco il
viaggio originale.`, `Annulla la modifica.` e `Ho cambiato idea, mantieni la
prenotazione.`. Invoca lo stesso `BookingModificationService.cancel` del pulsante,
con token della procedura e versione del contesto appena letto. Il controllo
della versione avviene sotto il lock della conversazione: una richiesta lenta
non può annullare una nuova selezione o una nuova procedura concorrente.

Stato/preferenze originali, invalidazione delle alternative e coppia di messaggi
(testo effettivamente inviato dall'utente e risposta pubblica) sono salvati con
unico commit. Un errore nello storico annulla anche l'annullamento. Nessuna
chiamata LLM per le espressioni riconosciute, nessun aggiornamento dello stock
e nessuna cancellazione della prenotazione originale.

`Annulla la selezione`, `Annulla solo la selezione` e `Solo la selezione` rimuovono
invece soltanto la scelta pendente; la modifica e le proposte valide restano
disponibili. `Annulla`, `Ho cambiato idea` e richieste senza ambito certo producono
un chiarimento tra intera modifica e sola selezione, senza alterare il contesto.
Negazioni, citazioni, domande condizionali e istruzioni miste non autorizzano
automaticamente l'annullamento. Le altre preferenze continuano a usare il normale
motore conversazionale. Se il modello propone `cancel_booking` senza evidenza
letterale sufficiente, il server chiede il chiarimento anziché scegliere l'ambito.
Il pulsante di annullamento resta disponibile e conserva il comportamento esistente.

Verifiche dell'annullamento in chat: **749 test backend superati** (zero errori,
fallimenti o skip, 458,89 s; embedding reale offline incluso), **171 test frontend
superati**, typecheck, ESLint e `git diff --check` superati. I 29 casi mirati
su linguaggio, ambiguità, ripristino, ownership, rollback e concorrenza sono stati
verificati anche separatamente. Report locale ignorato:
`.cache/natural-cancellation-backend-tests.xml`, generato eseguendo dalla root
`.venv/Scripts/python.exe .cache/failed-confirmation-run.py -m pytest -q --tb=short --junitxml=../.cache/natural-cancellation-backend-tests.xml`.
Provider simulati; test con scritture sul solo PostgreSQL isolato 15433.
Nessuna migrazione o commit; pulsante e dati di sviluppo invariati.

## Transazione, locking e inventario

Ordine della conferma:

1. CAS della conversazione su `updated_at`: acquisisce il primo lock e verifica
   che preferenze/selezione/procedura non siano state cambiate nel frattempo.
2. Lock del booking posseduto, poi itinerari della conversazione per ID crescente.
3. Lock dell'unione delle risorse originali e nuove, una volta per ID:
   `Flight` → `HotelAvailability` → `ActivityAvailability` → `Hotel` → `Activity`
   → `Airport` → `City` → `Country`; ID crescenti dentro ciascun tipo.
4. Verifica proprietario, stato confirmed/booked, booking ancora collegato
   all'originale, snapshot/quantità originali invariati, proposta corrente,
   requisiti, date, prezzi live e metadati essenziali. Il viaggio originale e il
   nuovo devono essere futuri. Se l'orario originale viene spostato in avanti
   durante la procedura, si conserva anche il limite dello snapshot originale.
5. Per ogni risorsa: `libero + quantità_originale >= quantità_nuova`.
   Dopo tutti i controlli, unico aggiornamento per risorsa:
   `libero_finale = libero + quantità_originale - quantità_nuova`.
6. Collegamento del booking al nuovo itinerario, vecchio `superseded`, nuovo
   `booked`, altre proposte invalidate, ricevuta/JSONB/audit/storico aggiornati.
7. Validazione della risposta pubblica, poi unico commit del coordinatore.

Le risorse comuni non vengono consumate due volte. Quelle non più necessarie
sono rilasciate; quelle aggiuntive sono acquisite soltanto per la differenza.
Prezzi e associazioni storici non sono riscritti. Nessun pagamento reale.

Prima prenotazione e modifica rispettano lo stesso ordine globale delle risorse;
la prima prenotazione non ha un booking preesistente da bloccare. La generazione
mantiene il protocollo esistente dei lock `KEY SHARE` prima degli inserimenti FK.
Provider/RAG/ricerca non attraversano transazioni SQL di scrittura aperte.
I timestamp dei messaggi sono assegnati dopo il lock della conversazione;
ordinamento timestamp/ID e paginazione a cursore restano invariati.

Un controllo di dominio fallito non modifica il booking o l'inventario originale.
Prima di qualunque scrittura sulle disponibilità, la transazione che detiene
già il lock CAS invalida invece la selezione: `pending_booking=null`, ID e cache
delle proposte rimossi, selezionata `unavailable` (se ancora `proposed`), altre
proposte attive `superseded`, stato `collecting_requirements`. Conserva preferenze,
ricevuta originale, audit e modalità di modifica. Il commit di questa sola
invalidazione avanza la versione e restituisce `409 ChatResponse.booking_problem`
con causa sicura: prezzi, disponibilità, partenza o proposta cambiata.
Non aggiunge un turno allo storico per la conferma rifiutata.

L'invalidazione mantiene il lock della conversazione senza rollback/riacquisizione.
Una richiesta con versione vecchia non può invalidare una nuova selezione o
sovrascrivere l'invalidazione già confermata. Errori SQL/commit producono invece
503 sicuro e rollback completo, anche se successivi al flush dell'inventario,
dell'invalidazione o dello storico.

Se cambia il prezzo live, la vecchia challenge non può autorizzare quel prezzo:
occorre rigenerare, selezionare un nuovo ID e confermare la nuova challenge.
Non si aggiornano silenziosamente prezzo e token di una proposta esistente.
Se il prezzo torna al valore precedente, il vecchio codice rimane invalido:
il ripristino del catalogo non riattiva cache, proposte o selezione.

## Frontend e immagini

Dashboard e dettaglio hanno `ModifyBookingButton`: POST autenticato, ID originale
atteso, blocco doppio click, navigazione alla conversazione originale, errore
sicuro e abort su smontaggio/logout. La chat mostra modalità, originale ancora
valido, dettagli originali espandibili, prezzo originale/nuovo/differenza, alternative,
`Conferma modifica` e `Annulla modifica`. I totali provengono dal backend.

La selezione e la conferma restano messaggi Chat API. Dopo successo il dashboard
rilegge il booking con lo stesso ID e il nuovo itinerario. Risposte incerte,
409, cambio conversazione e refresh riusano il recupero server; nessun reinvio
automatico. Il frontend conserva inoltre gli ID delle proposte rifiutate tra quelli
obsoleti: anche un GET temporaneamente arretrato non riabilita quei pulsanti.
Nuovi identificativi e nuova challenge rimangono utilizzabili.
Logout cancella il contesto locale e interrompe richieste pendenti.

Immagini consentite durante raccolta/proposte in modalità modifica, malgrado
esista una ricevuta originale. Restano bloccate con selezione pendente e dopo
ritorno a `booked`. Analisi read-only, revisione e conferma delle preferenze
seguono lo stesso percorso normale; nessuna immagine entra nello storico.

## Limiti espliciti

- Ricerca **conservativa**: il planner vede soltanto stock libero; le risorse
  già prenotate non vengono aggiunte alla disponibilità di ricerca. Può non
  proporre una sostituzione fattibile quando quelle risorse hanno stock libero
  insufficiente. La conferma usa comunque crediti originali e delta esatti;
  nessuno stock viene alterato preventivamente o condiviso con altri utenti.
- Nessuna sincronizzazione push, pagamento, rimborso o cancellazione del booking.
  La differenza economica è solo informativa nella simulazione.
- Il normale dettaglio storico continua a usare descrizioni/orari del catalogo
  corrente e prezzi salvati. Lo snapshot della procedura conserva il confronto
  presentato all'avvio; i prezzi originali restano nelle associazioni relazionali.
- Nessuna scadenza automatica della procedura. Se la partenza avviene mentre è
  aperta, la conferma è rifiutata; si può ancora annullare la sola modifica.
- Nessuna misurazione di qualità/latenza Groq reale o verifica visiva browser
  automatizzata: provider simulati e test frontend jsdom.

## File interessati e verifiche

Backend: `schemas/{booking,chat}.py`, `repositories/booking_repository.py`,
`services/{booking_service,booking_modification_service,conversation_persistence_service,image_analysis_service}.py`,
`routers/bookings.py`; test nuovi `test_booking_modification.py` e
`test_booking_modifications_api.py`. Documentazione collegata aggiornata.

Frontend: `api/bookings.ts`, `types/travel.ts`, `ModifyBookingButton.tsx`,
`BookingCard.tsx`, `BookingDetailPage.tsx`, `ConversationChat.tsx`, CSS,
fixture e test dei flussi booking/chat.

Copertura della funzionalità: 32 test unitari e 37 PostgreSQL, comprese
proprietà/compatibilità, persistenza, preferenze, delta condivisi e quantità,
stock insufficiente per ogni tipo, prezzi, partenza, rollback dopo flush,
challenge obsolete/generiche, annullamento, retry/concorrenza,
competizione con nuove prenotazioni, storico e immagini. Le regressioni delle
conferme fallite includono prezzo che cambia e torna al valore originale,
codice rifiutato dopo recupero, selezione di vecchi ID, generazione di nuovi ID,
aggiornamenti concorrenti vincenti e invalidazione sotto lock contro generazione
su versione precedente. Il frontend copre recupero, rimontaggio e GET arretrato,
oltre alla riabilitazione delle sole proposte nuove.

I test con scritture usano esclusivamente il container `travel-final-verify`,
porta locale 15433 per le regressioni delle conferme fallite (55433 nella prima
verifica, ora riservata da Windows), catalogo sintetico e copie isolate delle risorse. Ogni
fixture ripulisce i propri dati e confronta l'impronta di tutte le tabelle.
Nessun dato di sviluppo sulla porta 5433 viene modificato; nessun Groq reale.

Comandi della prima verifica dalla root (il runner locale ignorato `.cache/history-run.py`
carica esclusivamente la configurazione privata di verifica, controlla host,
porta e nome del DB, svuota Groq e abilita embedding reale/offline):

```powershell
docker compose -p travel-final-verify --env-file .cache/final-verification/docker.env -f .cache/final-verification/checkout/docker-compose.yml up -d --wait postgres
.venv/Scripts/python.exe .cache/history-run.py -m pytest -q --tb=short --junitxml=../.cache/booking-modifications-backend-tests.xml
.venv/Scripts/python.exe .cache/history-run.py -m alembic check
.venv/Scripts/python.exe -m pip check
```

Da `frontend`: `npm.cmd test -- --maxWorkers=2 --reporter=dot`,
`npm.cmd run typecheck`, `npm.cmd run lint`, `npm.cmd run build`.
Concorrenza dei worker frontend limitata per contenere la contesa CPU con la
suite PostgreSQL e il modello embedding. Verificato anche `git diff --check`
(override locale `safe.directory` per il proprietario del checkout, nessuna
modifica alla configurazione globale Git). Nessun commit.

Risultati della prima implementazione, precedenti alla correzione delle conferme fallite:

| Verifica | Esito |
| --- | --- |
| Suite backend completa | **715 passed**, 0 failed/error/skipped, 485,50 s |
| Embedding reale multilingue offline | Incluso, test retrieval/persistenza/dimensione superato |
| Suite frontend completa | **165 passed**, 7 file |
| Typecheck / ESLint / build produzione | Superati |
| Alembic check (DB isolato) | `No new upgrade operations detected.` |
| pip check nella `.venv` root | `No broken requirements found.` |
| git diff --check | Superato |

Il test di annullamento è stato rafforzato verificando preferenze effettivamente
persistite prima del ripristino e rieseguito separatamente: 1 passed.
Report backend locale ignorato: `.cache/booking-modifications-backend-tests.xml`.
Al termine è stato fermato il solo container di verifica, conservandone il volume.
Nessuna migrazione applicata o dato di sviluppo modificato.

## Correzione delle conferme fallite

La conferma rifiutata per prezzi, disponibilità o proposta non valida ora
persiste l'invalidazione sotto il lock CAS già acquisito. Booking e inventario
non vengono modificati; lo stato della modifica resta attivo, ma richiede nuove
proposte e un nuovo codice. Il rollback non può più ripristinare la vecchia
selezione. Il frontend blocca inoltre gli ID rifiutati anche quando il recupero
restituisce temporaneamente una risposta arretrata.

Verifiche aggiunte: prezzo che cambia e torna al valore precedente, rifiuto
della vecchia conferma e dei vecchi ID, generazione/selezione di nuovi ID,
concorrenza con selezione/rigenerazione/annullamento e scritture in attesa del
lock d'invalidazione. Regressioni frontend per tutte le cause richieste,
recupero dopo rimontaggio, recupero arretrato e riabilitazione delle sole nuove
proposte. Gli errori di infrastruttura continuano a produrre rollback completo.

Per questa verifica Windows riservava la porta 55433. È stato riutilizzato il
solo container/volume isolato, pubblicato su 15433; il runner locale ignorato
`.cache/failed-confirmation-run.py` mantiene i controlli sulla configurazione
di verifica e sostituisce soltanto la porta. Nessun dato di sviluppo coinvolto.

```powershell
$env:POSTGRES_PORT='15433'
docker compose -p travel-final-verify --env-file .cache/final-verification/docker.env -f .cache/final-verification/checkout/docker-compose.yml up -d --wait postgres
.venv/Scripts/python.exe .cache/failed-confirmation-run.py -m pytest -q --tb=short --junitxml=../.cache/failed-confirmation-backend-tests.xml
```

Frontend: `npm.cmd test -- --maxWorkers=2 --reporter=dot`,
`npm.cmd run typecheck`, `npm.cmd run lint`, `npm.cmd run build`.

Risultati della correzione: **720 test backend superati**, zero errori/fallimenti/
skip, 721,51 s, embedding reale offline incluso; **169 test frontend superati**.
Typecheck, ESLint, build e `git diff --check` superati. Report backend ignorato:
`.cache/failed-confirmation-backend-tests.xml`. I quattro casi mirati di
concorrenza sono stati verificati anche separatamente: 4 passed.
Nessun commit o modifica al DB di sviluppo. Al termine fermato soltanto il
container di test, con volume preservato.

## Checklist manuale (ambiente locale autorizzato)

1. Dalla dashboard e dal dettaglio aprire `Modifica prenotazione`; verificare
   conversazione originale, indicatore e prenotazione ancora attiva.
2. Cambiare preferenze, generare alternative, aprire dettagli e confrontare
   date/destinazione/viaggiatori/prezzo con l'originale.
3. Selezionare: verificare totale originale, nuovo e differenza prima di confermare.
   `Confermo` generico non deve sostituire la conferma esplicita.
4. Refresh o riavvio backend: stessa modalità, originale e challenge recuperati.
5. Confermare una volta, poi ripetere la stessa richiesta: stesso booking ID,
   nuovo itinerario, nessun secondo consumo. Riaprire dashboard/dettaglio.
6. Ripetere annullando: preferenze e viaggio originale ripristinati, alternative
   obsolete, storico ancora consultabile. Non cancellare la prenotazione.
7. In due schede selezionare/rigenerare/annullare/confermare: lo stato corrente
   prevale; un vecchio token non deve modificare una procedura nuova.
8. Durante raccolta provare immagine e revisione delle preferenze; con selezione
   pendente e dopo conferma verificare blocco dell'upload.
9. Provare rete interrotta, logout e cambio conversazione durante una richiesta:
   errore sicuro e recupero, nessun dato o risultato tardivo nella nuova vista.
10. Verificare layout e tastiera a 1280/768/390px. Per stock/prezzi/concorrenza
    usare i test isolati, senza alterare manualmente il catalogo di sviluppo.
