# Travel AI Assistant — Frontend, fase 3

SPA React/TypeScript con autenticazione, chat, proposte e prenotazione simulata.
La chat supporta anche [preferenze da immagini](../backend/app/services/VISION.md):
anteprima locale, analisi Groq separata e revisione esplicita prima di inviare
un normale messaggio testuale. Nessuna immagine nello storico.
`/chat` crea un viaggio; `/chat/:conversationId` recupera il contesto dal backend
anche dopo refresh. `/bookings` elenca le prenotazioni confermate dell'utente;
`/bookings/:bookingId` mostra il dettaglio ufficiale e la conversazione associata.

## Requisiti e versioni

Node.js `^22.22.0 || ^24.0.0 || >=26.0.0`, npm 10 o successivo.
Ambiente verificato: **Node 24.14.1 e npm 11.11.0**, Windows PowerShell.
Nessuna installazione globale di Vite, TypeScript o strumenti frontend richiesta.

| Dipendenza applicativa | Versione |
| --- | --- |
| React / React DOM | 19.3.1 |
| React Router, modalità dichiarativa | 8.5.3 |
| Lucide React | 1.88.0 |

| Strumento sviluppo/test | Versione |
| --- | --- |
| Vite / plugin React | 8.4.1 / 6.3.1 |
| TypeScript | 6.0.3 |
| ESLint / @eslint/js | 10.16.0 / 10.0.1 |
| typescript-eslint | 8.74.0 |
| eslint-plugin-react-hooks / react-refresh | 7.1.1 / 0.5.8 |
| globals | 17.15.0 |
| Vitest | 5.1.2 |
| React Testing Library / DOM | 16.3.3 / 10.4.2 |
| jest-dom / user-event | 8.0.0 / 14.6.14 |
| jsdom | 27.4.0 |
| @types/react / react-dom / node | 19.3.3 / 19.3.0 / 24.19.4 |

Versioni dirette esatte e dipendenze transitive registrate in `package-lock.json`.
TypeScript 6.0.3 è scelto perché rientra nel peer range di typescript-eslint
8.74.0 (`>=4.8.4 <6.1.0`); jsdom 27.4.0 supporta il Node locale, mentre il ramo
31 richiede almeno Node 24.15 nella serie 24. Non sono stati usati `--force` o
`--legacy-peer-deps`. `npm ci` riproduce l'installazione dal lockfile.

Riferimenti primari: [Vite](https://vite.dev/guide/),
[React Router dichiarativo](https://reactrouter.com/start/declarative/installation),
[Vitest](https://vitest.dev/guide/). Versioni e peer range verificati anche tramite
`npm view` sul registro npm, poi con typecheck/test/build.

## Avvio in Windows PowerShell

Terminale 1, dalla root del repository, con PostgreSQL e configurazione backend
già disponibili:

```powershell
Set-Location 'C:\Users\marco\OneDrive\Documenti\GitHub\Travel_AI_Assistant\backend'
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Terminale 2:

```powershell
Set-Location 'C:\Users\marco\OneDrive\Documenti\GitHub\Travel_AI_Assistant\frontend'
npm.cmd ci
Copy-Item .env.example .env.local
npm.cmd run dev
```

Aprire `http://127.0.0.1:5173`. Il suffisso `.cmd` evita di dipendere dalla
execution policy PowerShell per `npm.ps1`; non serve cambiare policy di sistema.
Eseguire `Copy-Item` solo per la prima configurazione, preservando eventuali
personalizzazioni locali. Fermare ciascun server con Ctrl+C nel suo terminale.
Se il backend è già avviato sulla porta 8000, non avviare una seconda istanza.

## Variabili d'ambiente e proxy

`.env.example` contiene soltanto una configurazione pubblica:

```dotenv
VITE_API_BASE_URL=/api/v1
```

Il client chiama, per esempio, `/api/v1/auth/me` sullo stesso origin del frontend.
Il proxy configurato in `vite.config.ts` inoltra `/api` a
`http://127.0.0.1:8000` **senza riscrivere il percorso**. È attivo sia in sviluppo
(5173) sia nell'anteprima locale della build (4173).

Questa soluzione evita modifiche CORS e modifiche al backend. Non sono state
abilitate origini wildcard. Un URL API assoluto verso un origin diverso aggira
il proxy e richiederebbe una configurazione CORS esplicita sul server: non è la
configurazione locale adottata.

Tutte le variabili `VITE_*` sono pubbliche, incluse nella build. Non inserire mai
segreti JWT, chiavi Groq, password o credenziali database. Il frontend non legge
il `.env` della root: Vite usa i file della directory `frontend`.
Riavviare Vite dopo un cambio delle variabili; per la build sono risolte al build time.

Per un deploy reale, servire `dist` tramite HTTPS, impostare un reverse proxy
`/api` verso il backend e il fallback SPA a `index.html` per `/login`, `/chat`,
`/register`, `/chat/:conversationId`, `/bookings` e `/bookings/:bookingId`.
Il server Vite preview è per verifiche locali.

## Struttura e responsabilità

```text
frontend/
  public/favicon.svg
  src/
    api/                 # Fetch, auth, conversations, bookings e dettaglio itinerario
    components/          # Componenti auth/chat, preferenze, card itinerari/prenotazioni e dettagli
    context/             # AuthProvider e ConversationsProvider
    hooks/               # useAuth e useConversations
    layouts/             # AuthLayout e AppLayout responsive con sidebar
    pages/               # Form auth, ChatPage, BookingsPage e BookingDetailPage
    routes/              # Guard protetti/pubblici e routing
    styles/global.css
    types/               # auth.ts e travel.ts, DTO pubblici Pydantic
    utils/               # Sessione, validazione, formattazione e messaggi sicuri
    test/setup.ts
    main.tsx
  .env.example
  eslint.config.js
  index.html
  package.json
  package-lock.json
  tsconfig.json
  vite.config.ts
```

CSS senza framework, font di sistema, icone Lucide e illustrazione SVG locale:
nessuna immagine o font esterno richiesto al caricamento. Palette verde/sabbia,
focus visibile, label associate agli input, feedback di errore e caricamento,
skip link, supporto reduced motion e menu mobile espandibile.

Il client Fetch aggiunge JSON e Bearer quando necessario, disabilita credenziali
cookie/cache e centralizza errori HTTP/rete/401/422. Non riflette il corpo raw
degli errori, password o dettagli interni. I 422 FastAPI vengono associati ai
campi del form con messaggi sicuri; i DTO sono tipizzati in TypeScript strict.

## Contratti auth effettivi

| Endpoint | Richiesta | Risposta |
| --- | --- | --- |
| `POST /api/v1/auth/register` | `name`, `email`, `password` | 201: `id`, `name`, `email`, `created_at` |
| `POST /api/v1/auth/login` | `email`, `password` | `access_token`, `token_type: bearer`, `expires_in` |
| `GET /api/v1/auth/me` | Bearer nell'header | Profilo pubblico come sopra |

Vincoli verificati in `backend/app/schemas/auth.py`:

- Nome obbligatorio, 1–255 caratteri, senza caratteri non stampabili; spazi ripetuti
  normalizzati prima dell'invio.
- Email obbligatoria, massimo 320 caratteri; controllo di formato per UX e
  validazione autorevole `EmailStr` sul backend.
- Password registrazione: **12–128 caratteri**. Login: **1–128**, così da non
  aggiungere un vincolo non previsto al contratto di accesso.
- Nessuna modifica, trim o normalizzazione della password.

La registrazione **non restituisce un token**: dopo il 201 il frontend apre
`/login`, precompila soltanto l'email e mostra conferma dell'account creato.
L'utente effettua quindi il login. Un 409 mostra l'email già registrata; un 401
del login mostra credenziali errate, senza confonderlo con una sessione scaduta.
Gli invii doppi sono impediti anche prima del successivo render React.

## Sessione e sicurezza MVP

`AuthProvider` gestisce profilo e stati `checking`, `anonymous`, `authenticated`,
`unavailable`. Il token e la scadenza derivata da `expires_in` sono conservati in
memoria e in **sessionStorage**, chiave `travel-ai.session.v1`. Il profilo viene
ottenuto da `/me`, non inventato o ricavato da un payload JWT non verificato.
Password soltanto nello stato temporaneo del form, svuotato al termine dell'invio;
mai in storage, URL, router state o log. Nessun token in localStorage.

Al refresh il frontend verifica il token con `/me` prima di mostrare contenuti
protetti. Una scadenza locale o un 401 autenticato elimina la sessione e riporta
al login. Un 401 tardivo di una richiesta con un vecchio token non cancella una
sessione nuova. Il timer è una misura UX: la validità effettiva resta verificata
dal backend. Un 503/errore di rete durante la ripresa conserva il token e mostra
un gate con Riprova o Torna al login, senza mostrare contenuti protetti.

`/chat` e `/bookings` richiedono una sessione verificata. Un utente autenticato
che apre direttamente login/registrazione viene portato alla chat. Se il login
è stato richiesto entrando in `/bookings`, `/bookings/:bookingId` o `/chat/:conversationId`, si ritorna a tale percorso; sono ammessi
soltanto percorsi interni noti, senza open redirect.

Logout elimina profilo/token locali e impedisce risposte asincrone obsolete di
ricreare la sessione. Non chiama un endpoint inesistente e **non revoca il JWT
sul server**: un'eventuale copia del token rimane valida fino alla sua scadenza.
Nessun refresh token introdotto.

Compromessi: sessionStorage sopravvive al refresh ed è normalmente legato alla
scheda, ma è accessibile a JavaScript e non protegge da XSS. Se il browser nega
lo storage, il login resta disponibile in memoria e si perde al refresh.
La chiusura/duplicazione/ripristino delle schede segue il comportamento del browser;
non è una garanzia di revoca. Prima del rilascio reale servono HTTPS e revisione
di CSP/XSS; non sono state modificate autenticazione o politiche backend.

## Comandi di verifica

```powershell
npm.cmd run typecheck
npm.cmd run lint
npm.cmd test
npm.cmd run test:watch
npm.cmd run build
npm.cmd run preview
```

Anteprima build: `http://127.0.0.1:4173`. Per fermare test in watch/preview: Ctrl+C.

## Chat: componenti e stato

`ConversationsProvider` vive nel layout autenticato: conserva pagina dell'elenco,
creazione in corso. Lo storico persistente è caricato da `ConversationChat`,
che si smonta al cambio conversazione/logout. Nessun messaggio,
preferenza o codice di conferma viene aggiunto a sessionStorage/localStorage.
La strategia JWT della fase 1 rimane invariata.

`ConversationChat`, montato con `key={conversationId}`, recupera sempre lo stato
ufficiale e lo storico tramite due GET prima di abilitare l'invio. Gestisce messaggi, draft,
richiesta attiva, stato recuperato, metadati dell'ultima risposta e dettaglio aperto.
Il contesto server non viene ricavato dal testo dell'assistente.

| File/componente | Responsabilità |
| --- | --- |
| `types/travel.ts` | DTO pubblici di chat, preferenze, planner, itinerari e prenotazione |
| `api/conversations.ts` | Endpoint conversazioni/storico/itinerari, deadline chat, riconoscimento del corpo ChatResponse anche su errori HTTP |
| `context/ConversationsProvider.tsx`, `conversations-context.ts`, `hooks/useConversations.ts` | Stato condiviso dell'elenco |
| `ConversationList` | Nuova conversazione, titoli deterministici `Conversazione #ID`, ordine aggiornamento DESC/ID DESC, badge booked e pagine da 20 |
| `ConversationChat` | Dialogo, recupero, errori, selezione e conferma esplicita |
| `PreferencesSummary` | Raccolta e chiarimenti, budget complessivo/per persona, anno dedotto; modifiche solo via chat |
| `ItineraryCard` | Proposte nell'ordine esatto del planner, prezzi ufficiali e selezione |
| `ItineraryDetails`, `TripDetails` | Pannello accessibile e contenuto viaggio riutilizzabile anche per il riepilogo prenotato |
| `utils/travel.ts` | Formattazione italiana, stati e messaggi sicuri per codici strutturati |

Modificati `AppLayout` (sidebar), `AppRoutes` (provider e URL della conversazione),
`ChatPage` (benvenuto e instradamento), `api/client.ts` (deadline/cancellazione),
`global.css`, test client/auth e questo README. Nessuna dipendenza aggiunta;
package.json e lockfile invariati.

Il pannello dettaglio è una sezione nella pagina, non un dialogo modale:
focus sul titolo all'apertura e ritorno al pulsante alla chiusura. Messaggi come
testo React, mai HTML interpretato. Tastiera: Enter invia, Shift+Enter aggiunge
una riga; composizione IME rispettata. Controllo di messaggi non vuoti e massimo
8000 caratteri Unicode; validazione server autorevole.

## Integrazione API e conversazioni

Tutte le chiamate riutilizzano `apiClient`, Bearer e proxy esistenti.

| Endpoint relativo a `/api/v1` | Utilizzo |
| --- | --- |
| `POST /conversations` con `{}` | Crea il contesto, poi apre `/chat/ID` |
| `GET /conversations?limit=20&offset=N` | Elenco paginato dell'utente |
| `GET /conversations/ID` | Stato autorevole, preferenze, proposte e pending_booking dopo refresh/conflitti |
| `GET /conversations/ID/messages?limit=50&before_id=ID` | Ultimi messaggi e pagine precedenti tramite cursore |
| `POST /conversations/ID/messages` con `{message}` | Dialogo, selezione, annullamento e conferma |
| `GET /itineraries/ID` | Dettaglio relazionale di una proposta salvata |

Nessun user_id, prezzo, disponibilità o parametro interno fornito dal client.
Un ID non valido nell'URL non viene inviato all'API; 404 o 422 di recupero mostrano
un contesto non disponibile senza rivelare se appartiene a un altro utente.
La sidebar si aggiorna dopo recupero, creazione e messaggi; ogni pagina conserva
l'ordine del server, con ordinamento locale coerente. Non sono presenti rinomina
ed eliminazione non supportate dal backend.

**Cronologia persistente:** i turni completati sono salvati dal backend e
recuperati dopo refresh, logout/login e riavvio. La chat mostra gli ultimi 50
messaggi, poi consente di caricare quelli precedenti mantenendo l'ancoraggio
dello scroll. Ordinamento timestamp/ID, con precisione dei microsecondi e
deduplicazione per ID anche tra POST, recupero e pagine concorrenti.
La UI aggiunge soltanto messaggi confermati dal server; gli errori restano
avvisi separati. Un POST con risposta persa viene recuperato tramite GET,
senza reinvio automatico. Le richieste vengono annullate al cambio pagina/logout;
le risposte tardive non possono aggiornare la nuova conversazione/sessione.
Le vecchie conversazioni senza trascrizione mostrano uno storico vuoto reale.
I testi passati non generano card selezionabili: le proposte dipendono solo
dallo stato corrente. Contratto, migrazione e collaudo in
[MESSAGE_HISTORY.md](../backend/app/services/MESSAGE_HISTORY.md).

`requires_regeneration` nasconde le proposte precedenti; un dettaglio con stato
superseded/unavailable/booked disabilita selezione e conferma per quell'ID nella
vista corrente. L'invalidazione resta anche dopo recupero o risposte successive
con gli stessi ID. Nuove proposte con nuovi ID restano selezionabili dopo una
rigenerazione riuscita; la conferma verifica l'ID della selezione pendente.
Gli issues del planner sono visibili anche con zero itinerari. `reused_result`
e `presentation_fallback` hanno indicazioni dedicate. Le risposte informative
o di errore che omettono le proposte vengono riallineate tramite GET, senza
scartare arbitrariamente offerte ancora valide sul server.

## Prezzi, date e catalogo

I Decimal ricevuti restano stringhe nei DTO. La conversione Number è usata solo
per `Intl.NumberFormat('it-IT', EUR)` nell'intervallo monetario del backend;
nessuna somma, riapplicazione di sconti o calcolo del budget residuo. I totali
ufficiali, incluso il residuo delle card, arrivano dal backend.

Le date di calendario sono formattate con UTC esplicito, senza passare al fuso
del browser. Per voli e attività si mantengono data, ora locale e offset UTC
nell'ISO ricevuto: gli aeroporti possono appartenere a fusi differenti.

Card e pending_booking rappresentano la proposta originale. Il dettaglio
relazionale e il viaggio prenotato riportano prezzi snapshot, ma descrizioni e
orari del catalogo corrente, come indicato da prices_are_snapshots e
catalog_information_is_current. L'interfaccia segnala questa differenza; non
presenta gli orari recuperati come uno snapshot storico. Catalogo sintetico,
nessuna immagine esterna o servizio a pagamento introdotto.

## Selezione e conferma simulata

1. Seleziona itinerario invia il normale messaggio
   `Vorrei prenotare l'itinerario ID.`. Non prenota e non riserva risorse.
2. Il server restituisce pending_booking. Si mostra destinazione, date,
   viaggiatori, ID e totale del suo snapshot, con chiara indicazione simulata.
3. Solo un click esplicito su Conferma prenotazione invia **esattamente**
   pending_booking.confirmation_message. Nessuna ricostruzione del codice,
   conferma automatica o endpoint alternativo. Nel transcript il click ha una
   descrizione leggibile, senza esporre il codice. Il normale composer continua
   ad accettare messaggi conversazionali.
4. Annulla selezione invia `Annulla la selezione` al medesimo endpoint chat.
   Non cancella una prenotazione già confermata.
5. Successo mostrato solo quando stato booked e booking.status confirmed
   provengono dai campi strutturati. Seguono ID, viaggio e costi ufficiali;
   altre azioni di prenotazione e composer disabilitati. Disponibile una nuova
   conversazione per il viaggio successivo.

La conferma strutturata espone anche il link `Visualizza prenotazione #ID`,
costruito esclusivamente da booking.booking_id. Aprire il link esegue il GET del
dettaglio; la successiva dashboard viene caricata di nuovo dal server, senza
affidarsi a copie della risposta chat. Una conversazione booked resta consultabile.

## Dashboard e dettaglio prenotazioni

| Route | Accesso e comportamento |
| --- | --- |
| `/login`, `/register` | Form pubblici; utenti autenticati instradati nell'area personale |
| `/chat` | Protetta, benvenuto e creazione conversazione |
| `/chat/:conversationId` | Protetta, recupero contesto e flusso conversazionale |
| `/bookings?offset=N` | Protetta, elenco con pagina indicata nell'URL |
| `/bookings/:bookingId` | Protetta, dettaglio letto dall'endpoint dedicato |

| Endpoint relativo a `/api/v1` | Contratto utilizzato |
| --- | --- |
| `GET /bookings?limit=20&offset=N` | BookingPage: items di BookingSummary, total, limit, offset; ordine server created_at DESC/id DESC |
| `GET /bookings/ID` | BookingDetail, con itinerario relazionale e conversation_id |

Nessun filtro aggiunto: l'elenco è solo quello dell'utente verificato dal backend.
`types/travel.ts` distingue ItinerarySummary, PersistedItinerary, BookingSummary,
BookingDetail e BookingPage secondo gli schemi Pydantic effettivi. Le card non
richiedono voli/albergo/attività assenti dalle risposte summary.

| File | Responsabilità nella fase 3 |
| --- | --- |
| `api/bookings.ts` (nuovo) | GET elenco/dettaglio tramite client centrale, Bearer, AbortSignal e timeout esistenti |
| `components/BookingCard.tsx` (nuovo) | ID, destinazione, date, viaggiatori, stato, totale confermato, creazione, etichetta simulata e link |
| `pages/BookingsPage.tsx` (sostituito placeholder) | Caricamento, vuoto, errore/riprova, aggiornamento e paginazione |
| `pages/BookingDetailPage.tsx` (nuovo) | Parametro validato, GET dedicato, stato/creazione/prezzo, TripDetails riutilizzato e navigazione |
| `utils/bookings.ts` (nuovo) | Validazione ID/offset e messaggi sicuri per errori HTTP/rete/timeout |
| `routes/bookings-flow.test.tsx` (nuovo) | Integrazione con API simulate, concorrenza, ownership e navigazione chat/dashboard |
| `AppRoutes`, `AppLayout`, `ConversationChat`, `types/travel.ts`, `global.css` | Nuova route, link, titoli, focus, DTO e stile coerente |
| `routes/auth-flow.test.tsx` | Mock dell'elenco prenotazioni nelle regressioni di autenticazione |

Stato locale per vista, senza cache globale di prenotazioni. Ogni ingresso nella
dashboard/dettaglio recupera dati aggiornati; refresh completo funziona usando
soltanto URL, sessione esistente e GET, anche senza memoria della chat.
Nessun cambiamento ad AuthProvider, JWT o controlli di ownership del backend.

Pagine da 20 elementi. L'offset nell'URL conserva la pagina dopo refresh;
il link dalla card ricorda l'offset nel router state e Torna alle prenotazioni
lo ripristina. Un dettaglio aperto direttamente torna alla prima pagina.
Offset non validi, negativi, superiori a 1.000.000 o non multipli di 20 sono
trattati come zero. Una pagina ormai oltre il totale torna alla prima pagina
con replace. La sequenza items viene visualizzata senza riordinarla.
`total` è il totale server dell'account; l'intervallo Visualizzate riguarda solo
la pagina corrente. Nessun indicatore economico aggregato parziale.

Ogni effetto di lettura crea un AbortController. Cambio route/offset, retry,
logout o smontaggio cancellano il precedente; una risposta tardiva viene
ignorata anche se il mock/server ignora la cancellazione. Durante aggiornamento
le vecchie card vengono rimosse e il pulsante disabilitato. Nessun polling,
retry automatico o recupero di tutte le pagine in background. Tornare dalla chat
confermata alla dashboard esegue una nuova lettura, rendendo visibile il booking
appena creato senza una cache da invalidare.

ID validi: interi positivi entro 2.147.483.647. Un parametro non valido non
produce un GET prenotazione. Il 404 usa lo stesso messaggio per prenotazione
inesistente o appartenente a un altro utente; non si tenta un endpoint alternativo.
401 riutilizza la scadenza della sessione; 422, 503, rete e timeout mostrano
messaggi locali sicuri e Riprova, senza credenziali o errori raw. Nessun dato di
prenotazione persistito in localStorage/sessionStorage o condiviso tra account.

Prezzi delle card: itinerary.total_price. Dettaglio: total_price e costi dei
servizi ricevuti dal backend, senza ricalcoli; prezzi storici conservati,
descrizioni/orari dal catalogo corrente. Stato confermato e simulazione sempre
espliciti. Navigazione al contesto originale tramite itinerary.conversation_id.

Rifiniture comuni: card adattive con la palette esistente, titoli coerenti anche
nelle route annidate, focus sul contenuto dopo navigazione e sul titolo durante
il recupero, menu compatto chiuso con Escape e focus restituito al pulsante.
Anche i link provenienti dal contenuto chiudono il menu al cambio route.
Testi lunghi delle proposte vanno a capo; pulsanti e pannelli rimangono utilizzabili
su viewport stretti. Nessun redesign, font, immagine remota o dipendenza aggiunta.

La selezione pendente viene recuperata dal GET dopo refresh. Cambi di preferenze,
prezzi, risorse, partenza o proposta vengono gestiti dai codici booking_problem
e dal contesto server: nessuna replica delle regole transazionali nel frontend.

## Errori, timeout e concorrenza

Il client combina cancellazione del chiamante con un AbortController interno.
Deadline predefinita **20 secondi**; messaggi chat **120 secondi**, configurata
tramite `CHAT_TIMEOUT_MS` in `api/conversations.ts`. Ogni chiamata può impostare
`timeoutMs`; il limite include lettura del corpo JSON. Timer e listener rimossi
nel finally. Non esiste retry automatico dei POST.

Cambio conversazione, uscita dalle route o logout cancellano le richieste della
vista. Le risposte ignorano i segnali cancellati anche se arrivano comunque;
le trascrizioni sono isolate per ID. Una creazione completata dopo che l'utente
ha già navigato altrove aggiorna l'elenco senza cambiare la vista selezionata.
Richieste dell'elenco superate vengono cancellate e non sovrascrivono la pagina
corrente. Ref sincroni impediscono doppi invii e doppie conferme.

- 401 autenticato: scadenza tramite lo stesso sessionStore della fase 1.
- 404/422 di recupero: conversazione inesistente/non accessibile/non valida.
- 422 del messaggio: errore leggibile, senza riflettere input o dettagli raw.
- 409: distingue un corpo ChatResponse con booking_problem da HTTPException
  detail (conflitto versione). Applica i campi pubblici strutturati e recupera
  sempre lo stato, senza reinviare il messaggio.
- 502/503/504, timeout o rete: nessun successo dedotto. Eventuale corpo chat
  pubblico elaborato, poi GET per recuperare anche modifiche già persistite.

**Conferma con esito incerto:** prima di abilitare qualsiasi nuovo invio viene
completato un GET della conversazione. Se la transazione era riuscita, compare
la prenotazione confermata. Se il GET fallisce, invio e conferma restano bloccati;
il pulsante Recupera stato esegue soltanto un GET. Un altro tentativo di POST
richiede sempre un'azione esplicita dopo il recupero. Abort/timeout del browser
non garantiscono l'interruzione del lavoro già iniziato sul server.

I dettagli raw di HTTPException, errori SQL e provider non vengono visualizzati.
I codici pubblici hanno messaggi locali sicuri; i messaggi conversazionali e gli
issues pubblici sono testo non attendibile, senza dangerouslySetInnerHTML.

## Verifiche eseguite

Suite frontend: **107 test**, con API simulate, incluse le regressioni auth della
fase 1. Typecheck strict, lint senza warning, build produzione e git diff --check.
Casi: creazione/ripresa/paginazione, messaggi, preferenze, dettaglio, ordine
planner, selezione e testo esatto, assenza di conferme automatiche, doppio click,
selezione recuperata, annullamento, successo strutturato, proposte obsolete,
variazione prezzo/risorse, timeout con transazione completata, recupero fallito,
409 versione, 422/502/503/504, 401, GET/POST tardivi, creazione durante navigazione,
limiti input e formattazione indipendente dal fuso del browser.

La fase 3 aggiunge **30 test**: summary reali senza campi del dettaglio, ordine
API, totale account/intervallo pagina, aggiornamento senza doppie richieste,
paginazione e ritorno alla stessa pagina, stati vuoti/rete/404/422/503, dettaglio
riutilizzato, refresh, ID non validi, route protette e ritorno dopo login,
scadenza 401, risposte tardive di elenco/dettaglio e della sessione precedente,
link chat → dettaglio → dashboard con prenotazione appena confermata, Escape/focus.

Verifica visiva Chrome con build e API isolate simulate: riepilogo preferenze,
card, dettaglio, selezione senza conferma implicita e successivo successo
strutturato; controllato anche il passaggio al layout compatto sotto 800px CSS.
Non è un collaudo con Groq/PostgreSQL reale, né un test su dispositivo mobile.
Per la fase 3 verificati visivamente dashboard e dettaglio in Chrome con API
simulate: desktop da 1280px e viewport mobile emulato da 400 × 498px, card su una
colonna, prezzi, pulsanti e ritorno dal dettaglio. Non è stato usato un telefono
fisico. Le letture reali dal PostgreSQL sono lasciate alla procedura seguente.
Il server temporaneo di verifica è stato fermato; non fa parte dell'applicazione.
Nessun account reale creato, nessuna chiamata Groq reale o scrittura sul DB.

Backend verificato invariato con hash SHA-256 dei **117 file versionati** e stato
Git limitato al frontend. Nessuna suite backend rieseguita: la baseline precedente
di 493 test non costituisce un nuovo risultato di questa fase.

## Procedura manuale completa: dashboard

1. Avviare PostgreSQL e backend sulla porta 8000, poi frontend con
   `npm.cmd run dev` dalla directory `frontend`, usando i comandi completi nella
   sezione Avvio. Aprire `http://127.0.0.1:5173/bookings`. Senza sessione deve
   apparire il login. Accedere con un account di sviluppo esistente.
2. Con zero prenotazioni verificare stato vuoto e Inizia una conversazione.
   Per le prenotazioni già presenti bastano le letture del backend: Groq non
   viene chiamato dalla dashboard o dal dettaglio. Se serve creare una
   prenotazione, completare il normale flusso chat descritto sotto; questo usa
   Groq e modifica le disponibilità sintetiche alla conferma simulata.
3. Controllare su ogni card ID, destinazione, date, viaggiatori, stato Confermata,
   prezzo complessivo, data di creazione con offset ed etichetta simulata.
   Confrontare con `GET /api/v1/bookings?limit=20&offset=0` in Network: stesso
   ordine e importi, nessun prezzo ricalcolato. Totale account e intervallo
   Visualizzate devono essere distinti. Premere Aggiorna prenotazioni: un GET,
   caricamento e pulsante temporaneamente disabilitato.
4. Se l'account ha oltre 20 prenotazioni, provare Successive e Precedenti:
   offset 20, 40 ecc., ultimo pulsante disabilitato al termine. Aggiornare la
   pagina a `/bookings?offset=20`: stessa pagina. Non serve creare molte
   prenotazioni per questo controllo: il caso con 21 elementi è coperto dai test.
5. Aprire Visualizza dettagli da una card. Verificare URL `/bookings/ID` e GET
   dedicato; controllare prezzo confermato, stato, voli e prezzi per passeggero,
   orari locali/offset, albergo, camere/notti/prezzi per notte, attività e costi.
   Deve essere visibile l'avviso su prezzi storici e catalogo corrente.
6. Usare Torna alle prenotazioni: ritorno alla pagina di elenco originaria.
   Aprire nuovamente il dettaglio e ricaricare: stessi dati dal GET, senza
   dipendere dalla cronologia chat. Un URL diretto senza provenienza torna
   alla prima pagina della dashboard.
7. Usare Apri conversazione associata: contesto booked consultabile, composer
   e ulteriori conferme bloccati. Il link Visualizza prenotazione #ID della
   chat deve aprire lo stesso dettaglio. Dopo una nuova conferma esplicita in
   chat, verificare che la dashboard mostri subito il booking appena creato.
8. Aprire `/bookings/abc`, `/bookings/0` e `/bookings/2147483648`: errore ID senza
   GET prenotazione. Provare un ID inesistente o non accessibile: 404 con
   messaggio uniforme, senza informazioni su un altro account. Nessuna azione
   di pagamento o cancellazione deve essere presente. La modifica di una
   prenotazione accessibile usa la procedura esplicita documentata sotto.
9. In DevTools mettere la rete offline o fermare il backend: messaggio sicuro e
   Riprova, senza vecchi dati presentati come aggiornati. Ripristinare la rete
   e riprovare. Per simulare precisamente 401/422/503 usare i test automatici;
   non occorre modificare configurazione o dati del backend.
10. Con throttling, aprire la dashboard/dettaglio e cambiare route prima della
    risposta: nessun dato tardivo nella vista nuova. Eseguire logout e accedere
    con un altro account: nessuna prenotazione della sessione precedente.
    Provare `/bookings/ID` senza sessione: login e ritorno al dettaglio richiesto.
11. Ripetere a 1280px e 400px, anche con Tab/Enter, skip link e menu compatto:
    Escape chiude il menu e riporta il focus sul pulsante. Controllare card,
    dettaglio, etichette, caricamenti e assenza di overflow orizzontale.
12. Eseguire dalla directory `frontend`: `npm.cmd test`, `npm.cmd run typecheck`,
    `npm.cmd run lint`, `npm.cmd run build`; dalla root `git diff --check`.
    Nessun test automatico deve raggiungere Groq o scrivere nel database.

La procedura con backend reale non è stata eseguita durante l'implementazione;
suite e controllo visivo usano API simulate. Nessun dato creato/cambiato sul DB.

## Procedura manuale: chat e regressioni

Questa procedura usa il backend reale e quindi, quando si inviano messaggi,
richiede Groq configurato. La conferma usa la normale transazione simulata locale,
con effetti sulle disponibilità sintetiche. Non è stata eseguita durante
l'implementazione; i test automatici e la verifica visiva usano API simulate.

1. Avviare PostgreSQL, backend e frontend come indicato sopra. Visitare
   `/chat/ID` senza sessione: login; dopo l'accesso, ritorno all'URL richiesto.
   Registrazione, login errato e logout devono mantenere il comportamento fase 1.
2. Premere Nuova conversazione: singolo POST, URL `/chat/ID`, contesto vuoto e
   titolo deterministico nella sidebar. Provare menu compatto, tastiera e focus.
3. Inviare, per esempio: «Vorrei tre giorni in Italia a marzo 2027, partenza
   MXP, due viaggiatori, budget complessivo 1000 euro, attività culturali».
   Le date sono un esempio: usare date future coperte dal dataset locale.
   Rispondere alle domande mancanti/ambigue e chiedere la generazione.
4. Controllare budget complessivo/per persona, paese, mese/anno, aeroporto,
   durata e attività. Provare Enter, Shift+Enter, messaggio vuoto, oltre 8000
   caratteri e invii ripetuti durante l'elaborazione: un solo POST deve partire.
5. Verificare numero/ordine delle proposte contro planning_result.itineraries,
   date, viaggiatori, albergo, attività, prezzi e residuo. Aprire dettagli:
   voli/orari con offset, notti, attività e costi. Chiudere e controllare il
   ritorno del focus. Le card usano lo snapshot, i dettagli il catalogo corrente.
6. Modificare una preferenza tramite chat: nessuna vecchia proposta invalida
   deve risultare prenotabile; chiedere nuove proposte. Se nessun itinerario è
   disponibile, verificare gli issues e continuare la conversazione.
7. Selezionare un itinerario: in Network verificare POST messages con il suo
   ID. Deve apparire il riepilogo pending, senza POST di conferma automatico.
   Aggiornare la pagina: selezione ancora disponibile, transcript precedente
   assente. Annullare la selezione: normale messaggio chat, nessuna prenotazione.
8. Selezionare di nuovo e premere Conferma prenotazione. Confrontare in Network
   il testo inviato con pending_booking.confirmation_message, identico byte per
   byte. Verificare singolo POST, stato booked, ID prenotazione e viaggio
   confermato soltanto dopo risposta strutturata; composer bloccato.
9. Aggiornare di nuovo: prenotazione ripresa dal server. Creare un altro viaggio.
   Passare tra conversazioni: storico e stato ricaricati dal server, senza reinvii.
   Con più di 20 conversazioni, provare avanti/indietro e ordine aggiornamento.
10. Durante una richiesta lenta, cambiare conversazione o uscire: nessuna
    risposta tardiva deve alterare la vista nuova. Riaprire la precedente:
    GET autorevole, senza reinvio automatico. Provare un ID inesistente.
11. Per riprodurre rete/timeout in un ambiente di sviluppo, usare DevTools
    Network offline o throttling dopo una selezione. Una conferma incerta deve
    essere seguita da GET prima di consentire un altro invio. Se anche GET
    fallisce, restano azioni bloccate; ripristinare rete e Recupera stato.
    I casi 409/prezzo/stock si verificano in modo riproducibile con la suite
    simulata: non occorre alterare manualmente dataset o disponibilità.
12. Fermare il backend: messaggi sicuri, nessuna credenziale. Riavviare e
    recuperare lo stato. Scadere la sessione locale o eseguire logout: ritorno
    al login, memoria chat rimossa. La dashboard resta protetta e si ricarica
    dal server quando viene riaperta dopo l'accesso.
13. Ripetere layout e tastiera a 1280, 768 e 390px, controllando assenza di
    overflow orizzontale, menu espandibile, dettagli e pulsanti di conferma.

## Limiti della fase

Nessun pagamento o cancellazione delle prenotazioni confermate.
Modifica disponibile tramite pulsante dedicato in dashboard/dettaglio e
conversazione originale: viaggio attivo preservato, confronto prezzi dal server,
conferma esatta o annullamento della procedura. Protocollo, test e checklist in
[BOOKING_MODIFICATION.md](../backend/app/services/BOOKING_MODIFICATION.md).
L'upload immagini è limitato a JPEG/PNG, 4 MiB, 12 megapixel e 8192 pixel per lato;
l'originale e l'analisi temporanea non sono recuperabili dopo il refresh.
Lo storico richiede la nuova migrazione backend descritta nel documento dedicato.
Nessuna sincronizzazione push tra client; riapertura/recupero rilegge il server.
Nessuna nuova dipendenza frontend o commit automatico. Il backend aggiunge
Pillow e python-multipart; non richiede nuove migrazioni per le immagini.
