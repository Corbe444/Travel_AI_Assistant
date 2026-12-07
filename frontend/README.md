# Travel AI Assistant — Frontend, fase 1

SPA React/TypeScript per autenticazione e struttura dell'area personale.
Le pagine `/chat` e `/bookings` sono **placeholder protetti**: non inviano messaggi,
non recuperano itinerari/prenotazioni e non eseguono operazioni di prenotazione.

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
`/register` e `/bookings`. Il server Vite preview è per verifiche locali.

## Struttura e responsabilità

```text
frontend/
  public/favicon.svg
  src/
    api/                 # Fetch centralizzato, errori e contratti auth
    components/          # Brand, input, password, artwork, gate sessione
    context/             # AuthContext e AuthProvider
    hooks/useAuth.ts
    layouts/             # AuthLayout e AppLayout responsive con sidebar
    pages/               # Form auth e placeholder chat/prenotazioni
    routes/              # Guard protetti/pubblici e routing
    styles/global.css
    types/auth.ts        # DTO corrispondenti agli schemi Pydantic
    utils/               # Sessione e validazione form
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
è stato richiesto entrando in `/bookings`, si ritorna a tale percorso; sono ammessi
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

**Verifiche eseguite:** TypeScript strict, lint senza warning, 38 test frontend
passati, build di produzione riuscita e `git diff --check`. I test simulano tutte
le risposte HTTP: client JSON/Bearer/errori/rete, login, registrazione, 409/422,
AuthContext, ripresa, scadenza, 401 successivi, retry, race logout, route protette,
logout, password visibile/nascosta e invii multipli. Nessuna chiamata Groq reale.

Login/registrazione pubblici verificati visualmente in Chrome. Il controllo
automatico completo auth usa HTTP simulato; nessun account reale creato durante
l'implementazione. La verifica manuale su backend reale è descritta sotto.
Proxy verificato anche con backend locale avviato: `/auth/me` senza Bearer → 401,
login senza campi → 422; `/bookings` servito dal fallback SPA → 200.
Non sono stati modificati file backend: confronto hash su tutti i 117 file
versionati invariato. La suite backend non è stata rieseguita: nessun cambio di
configurazione/backend da verificare. La precedente baseline resta 493 test.

## Procedura manuale

1. Avviare backend e frontend come sopra; aprire `/chat` senza sessione:
   deve apparire il login. Lo stesso vale per `/bookings`.
2. Aprire Registrati. Provare nome/email mancanti o password sotto 12 caratteri:
   errori sul form, senza invio. Verificare Mostra/Nascondi password.
3. Registrare un account di sviluppo usando un'email propria/dedicata e una
   password valida. Dopo il 201 verificare il ritorno al login con email
   precompilata e messaggio di successo, senza login implicito.
4. Accedere prima con password errata: messaggio credenziali non corrette.
   Poi usare le credenziali corrette: chat placeholder, nome dell'utente,
   navigazione e Logout. Il backend deve essere raggiungibile sulla porta 8000.
5. Aprire Le mie prenotazioni: placeholder coerente, nessuna prenotazione caricata
   o modificata. Aggiornare la pagina: sessione ripristinata tramite `/me`.
6. Verificare menu espandibile su viewport stretto e navigazione con Tab/Enter.
7. Eseguire Logout: ritorno al login; tentare `/chat` e il pulsante Indietro:
   nessun contenuto protetto deve risultare accessibile.
8. Riprovare la stessa registrazione: 409 con messaggio email già registrata.
9. Fermare il backend: accesso mostra indisponibilità; una ripresa di sessione
   mostra il gate con Riprova. Riavviare backend e riprovare.
10. Per testare scadenza senza cambiare configurazione backend, in DevTools del
    proprio browser eliminare il valore di sessione oppure, con pagina ricaricata,
    impostare nel record `expiresAt` una data passata e ricaricare. La sessione
    deve essere rimossa e richiesto un nuovo login. Le race/401 sono coperte dai test.

I dati creati manualmente restano nel PostgreSQL locale come normale account di
sviluppo; il frontend non introduce cancellazione account.

## File e limiti della fase

Creata l'intera struttura `frontend` sopra, inclusi i tre file test
`src/api/client.test.ts`, `src/utils/session.test.ts`,
`src/routes/auth-flow.test.tsx`, setup test, favicon, artwork, configurazione e lockfile.
Fuori dal frontend è stato modificato soltanto `.gitignore` per node_modules,
dist, coverage, cache e configurazioni locali; `.env.example` e lockfile sono inclusi.

Chat, itinerari, prenotazioni, upload e dashboard funzionali restano alle fasi
successive. Non è stato aggiunto codice backend, ORM, migrazione, dataset, refresh
token, Redux, Next.js o un ulteriore client HTTP. Nessun commit automatico.
