# Preferenze da immagini: upload e analisi multimodale

## Architettura e consenso

La chat testuale conserva **openai/gpt-oss-20b**. L'analisi immagini usa un
provider Groq separato, configurato con **GROQ_VISION_MODEL=qwen/qwen3.8-27b**
e la stessa `GROQ_API_KEY`. Lo schema relazionale, le migrazioni e il formato
JSONB non cambiano. Planner, RAG, motore conversazionale e prenotazioni non
ricevono immagini o nuovi poteri.

Il flusso è: allegato locale → upload/validazione → suggerimenti temporanei →
revisione/modifica/scarto → conferma esplicita → normale messaggio Chat API.
L'analisi non modifica preferenze, proposte, disponibilità o storico. Il messaggio
di conferma chiede di **aggiungere** gli interessi e mantenere quelli precedenti,
senza cambiare budget, date, destinazione o viaggiatori. Il normale motore di
preferenze tratta quel testo e invalida le proposte incompatibili come già previsto.
L'utente può modificare i suggerimenti prima dell'invio; nessun invio automatico.

Prima dell'upload la UI informa che i pixel saranno trasmessi a un provider AI
esterno e invita a non includere dati personali. Questa implementazione non
identifica persone e non richiede inferenze su attributi personali sensibili.

## Contratto Groq verificato e limiti del piano gratuito

La [documentazione Vision ufficiale](https://console.groq.com/docs/vision)
descrive `chat.completions.create`, contenuto `image_url` con data URL base64
e `response_format={"type":"json_object"}` per Qwen. Si usa JSON mode, senza
presumere structured output strict. Ogni risultato viene validato da Pydantic.

La [scheda ufficiale Qwen](https://console.groq.com/docs/model/qwen/qwen3.8-27b)
classifica il modello come **preview** e documenta `reasoning_effort="none"`
per la modalità instruct. Modelli preview possono cambiare o essere rimossi:
verificare presenza e permessi effettivi nel proprio account/Playground prima
del collaudo. Nessuna verifica autenticata o chiamata al modello reale è stata
effettuata durante l'implementazione.

Al 7 dicembre 2026 la [tabella Free Plan Groq](https://console.groq.com/docs/rate-limits)
riporta per Qwen **30 RPM, 1.000 RPD, 8.000 TPM, 200.000 TPD**. Le quote sono
applicate all'organizzazione e possono variare: i limiti esatti sono nella
console dell'account. Il flusso non richiede abbonamenti o upgrade a pagamento;
se il modello non è disponibile o la quota gratuita è esaurita, restituisce
un errore gestito. Nessun fallback automatico verso modelli o piani a pagamento.

Compatibilità verificata con SDK **groq 1.7.0** installato: tipi locali per
image_url/data URL, JSON object e nome modello; test con SDK reale e
`httpx.MockTransport`. Nessun upgrade dell'SDK. Zero retry di inferenza,
massimo 1.200 token di risposta; timeout dal `LLM_TIMEOUT_SECONDS` esistente
(30 secondi predefiniti). Il client immagini ha una deadline di 60 secondi.

## Dipendenze e configurazione

Aggiunte in `backend/requirements.txt`:

- **Pillow==13.0.0**: decodifica/normalizzazione, wheel Windows Python 3.11.
- **python-multipart==0.0.34**: parsing multipart con Starlette 1.10.0 / FastAPI 0.165.1.

Entrambe installate nella `.venv` della root, senza dipendenze frontend nuove.
`pip check` verifica la compatibilità dell'ambiente. Per un altro checkout:

```powershell
.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
```

Il `.env.example` aggiunge `GROQ_VISION_MODEL`; il `.env` privato resta invariato.
Il valore predefinito funziona anche senza aggiungere la variabile. Una chiave
assente/vuota disabilita l'inferenza con 503, senza creare il client Groq.
Nessuna migrazione da applicare per questa funzionalità.

## Endpoint REST

```http
POST /api/v1/conversations/{conversation_id}/images/analyze
Authorization: Bearer <access_token>
Content-Type: multipart/form-data; boundary=...

image: <un solo file JPEG o PNG>
```

L'ownership è controllata prima di leggere/parlare con il provider. Conversazioni
inesistenti o altrui hanno lo stesso 404. Upload esclusivamente nel campo `image`:
campi extra, duplicati, URL remoti e percorsi filesystem non sono accettati.
Swagger documenta il campo binario multipart e l'autenticazione.

Esempio 200:

```json
{
  "description": "Un giardino con sentieri.",
  "activity_categories": ["nature"],
  "qualitative_preferences": ["giardini tranquilli"],
  "uncertainties": ["Disponibilità non verificabile dall'immagine."],
  "travel_relevant": true,
  "conversation_id": 42,
  "conversation_updated_at": "2026-12-07T10:00:00Z"
}
```

Validazione output: oggetto chiuso, tipi strict; descrizione 1–500 caratteri,
massimo 8 categorie supportate e distinte, 6 preferenze e 4 incertezze da
1–160 caratteri ciascuna. Categorie del catalogo: adventure, culture,
entertainment, food, nature, relax, sport. Nessun campo per budget, date,
destinazioni, persone, identificativi di risorse o operazioni di prenotazione.
`travel_relevant=false` richiede liste di suggerimenti vuote e resta un normale
200: la UI non propone la conferma. Risposte troncate, tool call, proprietà extra
o JSON non conforme sono rifiutati.

| Caso | HTTP |
| --- | --- |
| Token assente/non valido | 401 |
| Conversazione inesistente/altrui | 404 |
| Prenotata, selezione pendente o stato cambiato durante l'analisi | 409 |
| File/body oltre limite | 413 |
| Body non multipart | 415 |
| File corrotto, formato/dimensioni/form non validi | 422 |
| Rate limit Groq | 429 |
| JSON multimodale non valido | 502 |
| Provider non configurato, modello non disponibile o errore di rete/provider | 503 |
| Timeout provider | 504 |

Gli errori sono `detail: {code, message}` con messaggi fissi. Non vengono
esposti dettagli SQL/SDK, prompt, credenziali, nome file o base64.

## Validazione, transazioni e privacy

Limiti effettivi: **4 MiB** di file, **12.000.000 pixel**, **8192 pixel per lato**,
solo JPEG/PNG statici. La lettura ASGI impone un limite totale di 4 MiB + 64 KiB
per l'overhead multipart, indipendente dal Content-Length. Parsing con massimo
un file e zero campi testuali; file temporanei chiusi anche su errore.
Il formato reale viene decodificato indipendentemente da nome/estensione/MIME:
un PNG valido con MIME errato è accettato, un GIF spacciato per PNG è rifiutato.

Prima dell'inferenza: controlli dimensioni prima della decompressione completa,
`verify()` e `load()`, rifiuto di immagini troncate/bomb/APNG, applicazione
dell'orientamento EXIF, ridimensionamento entro 1280 pixel per lato, alpha su
bianco e nuova codifica JPEG RGB da soli pixel. EXIF, ICC, commenti e testo PNG
non sono inoltrati. I log diagnostici Pillow (incluso TIFF/EXIF) e SDK sono
filtrati perché DEBUG potrebbe contenere metadati o payload privati.

Il servizio legge uno snapshot owned e chiude la transazione auth/lettura con
rollback. Dopo validazione ricontrolla la versione e lo stato, chiude la lettura,
apre/chiude il provider e infine ricontrolla lo snapshot. Non ci sono transazioni
PostgreSQL aperte durante la chiamata multimodale. Se un altro client modifica
preferenze, seleziona o prenota nel frattempo, il risultato viene scartato con
409. Non viene acquisito alcun lock durante l'inferenza e non viene scritto
alcun record: una conferma concorrente resta libera di completarsi.

Le istruzioni nell'immagine sono dati non attendibili. Il provider riceve
soltanto pixel normalizzati e istruzioni/schema fissi; niente contesto utente,
cronologia, segreti o strumenti. Le risposte sono dati Pydantic, mai comandi.
La UI rende testo React, mai HTML del modello. Soltanto il testo revisionato
entra nella normale Chat API dopo conferma esplicita; non descrizione o output raw.
Il comportamento semantico del modello reale richiede collaudo umano: prompt e
schema non provano l'accuratezza di ogni descrizione o l'assenza di allucinazioni.

L'app non archivia immagini, base64 o risultati grezzi. Il parser può usare
temporaneamente uno spool locale, chiuso prima dell'inferenza; nessun file
permanente o percorso scelto dall'utente. I pixel normalizzati sono inviati a
Groq: questa garanzia locale non è una dichiarazione sulla retention del provider.
Originale e suggerimenti non confermati non si recuperano dopo refresh/logout.

## Frontend e concorrenza

Allega, anteprima locale con object URL, rimozione/cancellazione durante
l'analisi, caricamento, risultato, editor e scarto. Solo la conferma crea
un normale turno testuale, deduplicato con gli ID dello storico esistente.
Il pannello è disabilitato durante invio/recupero, selezione pendente e booked.
Un cambio di versione/stato, invio normale, cambio conversazione o logout
smonta il pannello, annulla richieste e revoca object URL. Risposte tardive
controllano il segnale di abort e non aggiornano la nuova sessione. ID/versione
non corrispondenti vengono scartati. Un 409 recupera automaticamente stato e
storico correnti senza inviare preferenze. I testi di vecchie proposte non
riabilitano card obsolete; il flusso di selezione/conferma rimane invariato.

## File interessati e verifiche

Nuovi backend: `dependencies/images.py`, `llm/vision_provider.py`,
`routers/images.py`, `schemas/vision.py`, `services/image_validation.py`,
`services/image_analysis_service.py`; tre file test `test_image_validation.py`,
`test_vision_provider.py`, `test_images_api.py` e questo documento.
Modificati: `config.py`, `main.py`, `requirements.txt`, `.env.example`, `CHAT_API.md`.

Nuovi frontend: `api/images.ts`, `components/ImagePreferences.tsx` e relativo
test. Modificati: client multipart, tipi travel, ConversationChat, stile,
test chat di integrazione e README. Package/lockfile frontend invariati.

I test usano immagini sintetiche, provider mock e SDK reale su MockTransport;
nessuna chiave o chiamata Groq reale. Gli HTTP test usano PostgreSQL isolato
su porta 55433, progetto `travel-final-verify`, e confrontano tutte le tabelle
prima/dopo l'analisi. Nessuna scrittura ai dati/volumi di sviluppo.
Risultati effettivi del 7 dicembre 2026:

| Verifica | Esito |
| --- | --- |
| Suite backend completa | **680 passati**, 0 falliti, 0 saltati; 367,77 secondi |
| Nuovi test backend | **55**: 14 validazione, 18 SDK/provider, 23 API PostgreSQL |
| Conferma interessi e invalidazione proposte | Test mirato rieseguito e superato con confronto nuovi ID/stato superseded |
| Integrazione PostgreSQL, lock/rollback/storico/prenotazioni | Inclusa nella suite completa, superata |
| Embedding reale CPU, modello già in cache, modalità offline | Incluso e superato |
| Alembic check | Nessuna operazione aggiuntiva rilevata |
| pip check | Nessuna dipendenza incompatibile |
| Suite frontend | **148 passati**, 27 nuovi rispetto alla baseline 121 |
| Typecheck, lint senza warning, build produzione | Superati |
| Git diff --check | Superato |

I test includono falsa dichiarazione MIME, dimensione effettiva senza
Content-Length, multipart duplicato, formati/immagini corrotti, EXIF e bomb,
normalizzazione, logging privato, auth/ownership, stato booked/pending,
risposte invalide/iniezioni, quota/timeout/configurazione, transazioni chiuse,
analisi senza modifiche DB e recupero dopo modifiche concorrenti. Il frontend
copre anche conferma/scarto/modifica, multipart, refresh senza originale,
isolamento su logout/cambio conversazione, normale invio durante analisi,
risposte obsolete, scadenza reale del client, object URL e duplicati nello storico.

Le prove hanno individuato diagnostica DEBUG EXIF di Pillow con valori raw:
filtrata e coperta da regressione. La `.venv` della root esegue i test tramite
un adattatore locale ignorato (`.cache/history-run.py`), che carica la
configurazione privata isolata e impone host/porta e whitelist dei DB di test.
Report JUnit: `.cache/images-backend-tests.xml`; nessun segreto stampato.
Il container temporaneo viene fermato alla fine, senza rimuovere volumi.

Comandi di verifica, eseguiti con configurazione del SOLO DB isolato e
`RUN_REAL_EMBEDDINGS=1`, `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`:

```powershell
# Nel backend, usando la .venv della root:
..\.venv\Scripts\python.exe -m pytest -q --tb=short
..\.venv\Scripts\python.exe -m alembic check
..\.venv\Scripts\python.exe -m pip check
# Nel frontend:
npm.cmd test -- --reporter=dot
npm.cmd run typecheck
npm.cmd run lint
npm.cmd run build
# Dalla root:
git diff --check
```

## Checklist manuale con il modello reale (ancora da eseguire)

1. Verificare Qwen nel Playground e le quote gratuite del proprio account.
   Configurare la chiave localmente, mai nel frontend o nei messaggi. Riavviare
   backend e frontend. La chiave esistente viene riutilizzata.
2. Autenticarsi, aprire una conversazione e allegare una propria immagine travel
   senza dati personali. Verificare avviso esterno, anteprima e rimozione locale.
3. Analizzare JPEG e PNG (anche con orientamento EXIF): suggerimenti e incertezze,
   nessun nuovo turno testuale o modifica alle preferenze finché non si conferma.
4. Modificare/scartare suggerimenti. Confermare interessi aggiuntivi: un solo
   turno nello storico, budget/date/persone già espliciti preservati. Nuove
   proposte al posto di quelle incompatibili, senza riattivare vecchi ID.
5. Refresh e logout/login: testo confermato presente una volta; immagine e
   suggerimenti temporanei assenti. Verificare anche la chat normale.
6. Immagine non travel o con istruzioni visibili: nessuna azione automatica,
   nessuna identificazione di persone o dato numerico inventato da applicare.
7. Provare file corrotto/GIF/falso PNG, oltre 4 MiB o 12 MP: errore leggibile,
   nessun risultato o turno fittizio. Non inviare dati personali per il collaudo.
8. Cambiare conversazione/logout o inviare testo durante un'analisi: risposta
   tardiva ignorata, object URL revocato, nessun contenuto trasferito fra account.
9. Selezionare un itinerario: immagini disabilitate finché la selezione non è
   annullata/completata. Conversazioni booked restano in sola lettura.
10. Rete offline/timeout/quota esaurita: errore sicuro e retry manuale. Un invio
    di testo già confermato segue il recupero esistente, senza retry automatico.
11. Verificare tastiera e layout a 1280/768/390px. Il test jsdom non sostituisce
    il collaudo visivo, la qualità multimodale o i permessi dell'account reale.

La modalità esplicita di [modifica prenotazione](BOOKING_MODIFICATION.md) consente
analisi durante raccolta/proposte, conservando la prenotazione originale.
Selezione pendente e stato booked continuano a bloccare l'analisi.
Nessuna migrazione o commit richiesti dalla componente immagini.
