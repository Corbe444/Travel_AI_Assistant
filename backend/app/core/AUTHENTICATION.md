# Autenticazione locale MVP

Il modulo aggiunge registrazione, login e profilo autenticato alla tabella `users`
esistente. Non modifica schema, ORM o migrazioni e non introduce persistenza delle
conversazioni, prenotazioni, frontend o endpoint chat. Il planner, il RAG, il servizio
conversazionale e `scripts.test_chat` mantengono le proprie logiche.

## Architettura e scelte

- `core/security.py`: password Argon2id tramite `pwdlib` e token firmati/validati
  con PyJWT. Nessuna dipendenza da HTTP o dal database.
- `schemas/auth.py`: richieste JSON Pydantic e risposte pubbliche separate.
- `repositories/user_repository.py`: lettura degli utenti e inserimento con flush;
  non decide commit, rollback o status HTTP.
- `services/auth_service.py`: registrazione transazionale, controllo credenziali,
  traduzione dei conflitti UNIQUE e creazione della risposta token.
- `dependencies/auth.py`: `HTTPBearer`, configurazione JWT e `get_current_user`.
  La dependency restituisce l'utente ORM attuale, riutilizzabile per futura ownership.
- `routers/auth.py`: contratti REST e traduzione degli errori in risposte fisse.

PyJWT consente una whitelist esplicita dell'algoritmo e la verifica dei claim,
senza implementare crittografia applicativa. `pwdlib[argon2]` usa l'implementazione
Argon2id di argon2-cffi: salt casuale per hash, memoria 65536 KiB, tre iterazioni,
parallelismo quattro, hash di 32 byte e salt di 16 byte. La libreria gestisce la
verifica; il backend non confronta direttamente hash di password.
Pydantic `EmailStr` usa `email-validator`, senza controlli DNS/deliverability.

Riferimenti primari consultati: [PyJWT API](https://pyjwt.readthedocs.io/en/latest/api.html),
[pwdlib](https://frankie567.github.io/pwdlib/guide/),
[FastAPI HTTPBearer](https://fastapi.tiangolo.com/reference/security/#fastapi.security.HTTPBearer),
[Pydantic EmailStr](https://docs.pydantic.dev/latest/api/networks/#pydantic.networks.EmailStr).

## Configurazione e chiave locale

Le normali variabili PostgreSQL restano invariate. Si aggiungono:

| Variabile | Regola |
| --- | --- |
| `JWT_SECRET_KEY` | Obbligatoria per login e accessi autenticati, nessun default. Letta come `SecretStr`. Generare almeno 32 byte casuali crittograficamente sicuri. |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | Default 60; intero da 1 a 1440. `expires_in` nella risposta è espresso in secondi. |

Il backend rifiuta chiavi sotto 32 byte UTF-8, spazi esterni, chiavi con meno di
otto caratteri distinti e alcuni segnaposto evidenti. Questi controlli non provano
l'entropia: usare sempre il generatore casuale, non una frase inventata.
La chiave non viene generata automaticamente dal server e non viene stampata nei
log. `.env.example` contiene solo il valore vuoto e la durata, senza segreti.

Dalla root, in PowerShell, il seguente comando genera la chiave e la assegna
direttamente all'ambiente del processo, senza mostrarla nel terminale:

```powershell
$env:JWT_SECRET_KEY = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
$env:JWT_ACCESS_TOKEN_EXPIRE_MINUTES = "60"
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Il comando Python emette la chiave soltanto verso l'assegnazione PowerShell:
non eseguirlo separatamente con stdout visibile, né stampare la variabile.
L'applicazione avviata da questa console eredita i valori. Per una configurazione
persistente usare un secret manager o il `.env` locale già escluso da Git,
inserendo il valore privatamente. Non commettere mai chiavi reali.
Il `.env` reale non è stato modificato né mostrato.

La chiave deve restare uguale fra processi/restart per mantenere validi i token.
Rigenerarla invalida tutti i token firmati con la precedente. Con chiave assente
o rifiutata, login e richieste Bearer restituiscono 503 con testo generico;
non viene emesso né accettato alcun token. Header assente/non Bearer restituisce
401. Una durata fuori dai limiti impedisce il caricamento di `Settings`, quindi
l'avvio del server: è un ulteriore fallimento sicuro della configurazione.
Registrazione, health check e documentazione restano pubblici; la registrazione
non richiede una chiave perché non emette token.

## Endpoint e validazione

| Metodo / percorso | Autenticazione | Esito |
| --- | --- | --- |
| `POST /api/v1/auth/register` | Pubblico | 201 con `id`, `name`, `email`, `created_at`; 409 se email esistente. |
| `POST /api/v1/auth/login` | Pubblico | 200 con `access_token`, `token_type: bearer`, `expires_in`; 401 generico per credenziali errate. |
| `GET /api/v1/auth/me` | Bearer | 200 con i soli dati pubblici dell'utente corrente. |
| `POST /api/v1/itineraries/generate` | Bearer | Contratto funzionale precedente invariato, incluso 200 con cause strutturate se non ci sono itinerari. |
| `GET /health` | Pubblico | Contratto precedente invariato. |

Registrazione JSON:

```json
{
  "name": "Mario Rossi",
  "email": "mario@example.com",
  "password": "Esempio-solo-docs-2026"
}
```

La password sopra è esclusivamente un esempio pubblico, non una credenziale
da usare. Registrazione: 12–128 caratteri Unicode, senza trim o trasformazioni.
Il limite contiene lavoro/consumo di risorse della richiesta senza troncare
silenziosamente. Login: password non vuota, massimo 128 caratteri; valori più
brevi di 12 possono essere verificati e fallire con lo stesso 401 generico.
Non si impongono regole arbitrarie su maiuscole, simboli o cifre.

Nome: stringa di 1–255 caratteri dopo normalizzazione degli spazi; non sono
ammessi caratteri di controllo. Email: formato verificato con `EmailStr`, spazi
esterni rimossi e intero indirizzo normalizzato con `casefold()` prima di ricerca
e salvataggio. Trattare anche la parte locale senza distinzione di maiuscole è
una scelta esplicita dell'applicazione. La ricerca riconosce inoltre varianti ASCII
maiuscole/minuscole dei record preesistenti, senza riscriverli. Il confronto SQL
su `lower(email)` non dispone di un nuovo indice funzionale in questa fase.

Le richieste rifiutano proprietà inattese. Input non validi restituiscono 422.
Solo per le route auth, l'handler rimuove input e contesto dagli errori Pydantic
e restituisce messaggi fissi con posizione/tipo: una password rifiutata non viene
riflessa nel JSON di errore. Le validazioni dell'endpoint itinerari sono conservate.
Password e hash non appartengono mai a `PublicUser`; `SecretStr` maschera il campo
password nei repr/serializzazioni dei modelli di richiesta.

Il servizio usa l'hash fittizio Argon2id generato una volta per processo quando
l'email non esiste. Utente inesistente e password errata producono lo stesso
messaggio e `WWW-Authenticate: Bearer`. Il costo della verifica è simile;
non si promette tempo costante dell'intera richiesta, che include ricerca DB e rete.

### Transazioni e concorrenza

La registrazione controlla prima l'email, poi inserisce e fa commit. Gli indirizzi
che arrivano dall'API sono già normalizzati, perciò registrazioni concorrenti della
stessa email collidono sul vincolo `users_email_key` esistente. SQLSTATE `23505`
su quel vincolo causa rollback e risposta 409; altri errori SQL non vengono
scambiati per duplicati. Il rollback rende la sessione nuovamente utilizzabile.
Errori DB/configurazione rispondono con 503 generico, senza query o dettagli interni.
`hide_parameters=True` sull'engine oscura i parametri anche con logging SQL abilitato.
Nessun codice auth registra password, hash, credenziali o token.

## Token e dependency

Si usa solo HS256; l'algoritmo consentito è fissato dal server, non scelto dal
contenuto del token. Claim obbligatori:

- `sub`: ID PostgreSQL positivo, rappresentato come stringa decimale canonica.
- `iat`: timestamp UTC intero di emissione; rifiutato se nel futuro.
- `exp`: timestamp UTC intero di scadenza, successivo a `iat`.
- `iss`: `travel-ai-assistant`.
- `aud`: `travel-ai-assistant-api`, singola stringa.

PyJWT verifica firma, algoritmo, scadenza, issuer, audience e presenza dei claim;
il backend aggiunge controlli di tipo e range dell'ID, evitando overflow SQL.
Il payload non contiene email, password, hash o preferenze. Un JWT è firmato,
non cifrato: il payload può essere letto da chi possiede il token.

`get_current_user` usa `HTTPBearer(auto_error=False)` per uniformare a 401 i
casi di header mancante, schema errato e token non valido, sempre con
`WWW-Authenticate: Bearer`. Dopo la validazione consulta PostgreSQL: un token
firmato per un utente inesistente non autentica. Gli endpoint protetti condividono
la normale sessione `get_db` tramite dependency injection FastAPI.

## Swagger e prova manuale

Aprire `http://127.0.0.1:8000/docs`. Eseguire `register`, poi `login` con JSON
email/password. Copiare l'`access_token` nella finestra **Authorize → BearerAuth**:
inserire soltanto il token, senza prefisso `Bearer`. Swagger costruisce l'header.
Provare `/auth/me` e `/itineraries/generate`; dopo logout da Authorize entrambi
devono rispondere 401. Health/register/login rimangono accessibili.

In alternativa, da una seconda console PowerShell, senza password o token nella
cronologia dei comandi e senza stampare la risposta login:

```powershell
$authEmail = Read-Host "Email per il nuovo utente locale"
$authName = Read-Host "Nome"
$authPassword = Read-Host "Password (12-128 caratteri)" -AsSecureString
$authCredential = New-Object System.Net.NetworkCredential("", $authPassword)
$authBody = @{name=$authName; email=$authEmail; password=$authCredential.Password}
$registered = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/auth/register -ContentType application/json -Body ($authBody | ConvertTo-Json)
$authBody.Remove("name")
$loginResult = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/auth/login -ContentType application/json -Body ($authBody | ConvertTo-Json)
$authHeaders = @{Authorization="Bearer $($loginResult.access_token)"}
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/v1/auth/me -Headers $authHeaders
$tripRequest = @{country="IT"; month=3; year=2027; departure_airport="MXP"; duration_days=4; travelers=2; total_budget="1000.00"; activity_preferences=@("culture","food")}
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/v1/itineraries/generate -Headers $authHeaders -ContentType application/json -Body ($tripRequest | ConvertTo-Json)
Remove-Variable authBody, authCredential, authPassword, loginResult, authHeaders
```

La prova manuale registra un utente reale locale e non esegue prenotazioni o
persistenza degli itinerari. Lo script chat resta utilizzabile direttamente dal
backend con `..\.venv\Scripts\python.exe -m scripts.test_chat`: non usa l'API REST
e conserva il flusso di sviluppo precedente. I test automatizzati non chiamano Groq.

## Dipendenze e verifiche

Verificati Python **3.11.9** e vincoli `Requires-Python` delle distribuzioni:

| Dipendenza diretta | Versione | Python richiesto |
| --- | --- | --- |
| PyJWT | 2.15.1 | >=3.9 |
| pwdlib[argon2] | 0.4.2 | >=3.11 |
| email-validator | 2.4.0 | >=3.10 |

Nuove transitive bloccate in `requirements.txt`: argon2-cffi 25.1.0,
argon2-cffi-bindings 26.2.0, cffi 2.1.1, pycparser 3.12 e dnspython 2.9.2.
Installazione e comandi di verifica eseguiti con la `.venv` della root:

```powershell
# Dalla root: installazione delle sole nuove dipendenze
.\.venv\Scripts\python.exe -m pip install PyJWT "pwdlib[argon2]" email-validator
# Dal backend
..\.venv\Scripts\python.exe -m pytest tests/test_auth_security.py tests/test_auth_service.py tests/test_auth_endpoint.py -q
..\.venv\Scripts\python.exe -m pytest tests/test_auth_integration.py -q
..\.venv\Scripts\python.exe -m pytest -q
..\.venv\Scripts\python.exe -m pip check
```

Per installazione ripetibile su un altro ambiente usare, dal backend:
`..\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt`.

Risultati: **91** nuovi test unitari/HTTP, **7** nuove integrazioni PostgreSQL;
suite ordinaria **337 passati**, un test embedding reale opt-in saltato, 18,83 s.
Tutti i 239 test ordinari precedenti restano presenti; i test itinerari aggiornano
solo il setup di autenticazione e l'aspettativa Swagger, mantenendo le verifiche
funzionali precedenti. Un'integrazione aggiuntiva esegue anche generazione reale
con JWT valido e lookup PostgreSQL, fino a nove SELECT (utente + otto del planner).

I casi coprono limiti degli input, hash salati/verifica/dummy hash, duplicati
case-insensitive, errori e rollback, token alterati/scaduti/unsigned/algoritmo
errato, claim mancanti o invalidi, configurazione assente/debole, utenti
inesistenti, route pubbliche/protette, dati pubblici, redazione degli errori e log.

Le integrazioni HTTP usano una transazione esterna con savepoint: i commit del
servizio non sopravvivono al rollback finale. La race usa due connessioni vere con
barriera dopo entrambi i pre-check, facendo intervenire realmente PostgreSQL:
un successo e un conflitto. L'email sintetica UUID del vincitore è rimossa in
`finally`; fingerprint della tabella utenti identico prima/dopo. Nessun record
preesistente viene modificato e nessuna tabella di catalogo viene scritta.
Come sempre in PostgreSQL, gli INSERT avanzano la sequenza ID anche con rollback:
possono restare salti negli ID, senza residui di utenti sintetici. Non si resetta
la sequenza, per non interferire con utenti/processi reali.

Il test embedding reale è passato separatamente con opt-in e modalità offline,
usando esclusivamente il modello già in cache: 1 passato in 28,93 s, incluso
caricamento/indicizzazione temporanea. Totale: **338 test distinti passati**.
Nessun download del modello o chiamata Groq durante l'intervento.

## File dell'intervento

Creati: `app/core/__init__.py`, `app/core/security.py`, questo documento,
`app/schemas/auth.py`, `app/repositories/user_repository.py`,
`app/services/auth_service.py`, `app/routers/auth.py`,
`app/dependencies/__init__.py`, `app/dependencies/auth.py`,
`tests/auth_helpers.py`, `tests/test_auth_security.py`, `tests/test_auth_service.py`,
`tests/test_auth_endpoint.py`, `tests/test_auth_integration.py`.

Modificati: `.env.example`, `backend/requirements.txt`, `app/config.py`,
`app/database.py` (sola redazione dei parametri SQL), `app/main.py`,
`app/routers/itineraries.py`, `tests/test_itineraries_endpoint.py`.
Nessuna modifica a ORM, migrazioni, dataset, planner, RAG, servizio conversazionale
o script chat: hash invariati su 30 file protetti. L'unico altro file controllato
modificato è `database.py`, esclusivamente per `hide_parameters=True` e newline
finale. `pip check` e `git diff --check` riusciti. Nessun commit automatico.

## Limiti prima di un rilascio pubblico

Questo è un **MVP locale, non pronto per la produzione**. Prima di esposizione
pubblica servono HTTPS e rate limiting per IP/account, soprattutto perché Argon2
ha un costo intenzionale di CPU e memoria. Occorrono inoltre gestione operativa
dei segreti/rotazione, controlli degli accessi e configurazione sicura dei log
di reverse proxy e infrastruttura: non registrare header Authorization o body auth.

I JWT sono stateless, ma ogni richiesta verifica ancora l'esistenza dell'utente.
Non esistono refresh token o revoca selettiva: logout del client non invalida un
token rubato, che resta utilizzabile fino a scadenza o rotazione globale della
chiave/eliminazione dell'utente. Non sono implementati verifica email, recupero
password, MFA o ruoli. Il 409 di registrazione rivela intenzionalmente che un'email
è registrata, come richiesto; il login mantiene invece un errore indistinguibile.
L'isolamento futuro di conversazioni/itinerari/prenotazioni dovrà usare l'ID
dell'utente restituito dalla dependency, senza affidarsi a ID forniti dal client.
