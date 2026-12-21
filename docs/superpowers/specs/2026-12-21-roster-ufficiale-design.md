# Roster CWL ufficiale pubblicato dai capi — design

Data: 21/12/2026 · Stato: in attesa di approvazione

## Perché

Oggi ogni roster CWL vive solo nel browser di chi lo compone (localStorage) e si condivide a mano
con un link. Il clan vuole **un roster ufficiale unico**, che tutti vedono sul sito, e che **solo i
capi** possono pubblicare. Deve restare gratuito e conforme al GDPR.

## Obiettivi

- Una scheda **Ufficiale** nella sezione CWL, visibile a chiunque apra il sito, con l'ultimo roster
  pubblicato (titolari, sostituti, convocati) e data/ora di pubblicazione.
- Dalla scheda **Roster** (il roster personale), chi conosce la **password dei capi** può
  pubblicarlo come ufficiale o ritirare quello pubblicato.
- Gratis: Cloudflare Workers + Workers KV nel piano gratuito.

## Non obiettivi

- Account personali, ruoli per singolo capo, registro di chi ha pubblicato.
- Storico dei roster ufficiali (ne esiste uno solo; ogni pubblicazione sostituisce il precedente).
- Modifica del roster ufficiale direttamente dalla scheda Ufficiale (si compone nel proprio roster e
  poi si pubblica).
- Login per i membri: il sito resta pubblico in lettura come oggi.

## Anti-obiettivi (sarebbe un fallimento anche se funziona)

- La password finisce nel repository, nel sito pubblicato, in un URL o nei log.
- Il server raccoglie dati personali che oggi non raccogliamo (IP salvati, email, nomi).
- Se il server è giù, il resto del sito smette di funzionare.

## Vincoli

- Il sito resta statico su GitHub Pages (`https://diabolik-cwl.it`), Python solo libreria standard.
- Il DNS resta su IONOS: il server usa l'indirizzo gratuito `*.workers.dev`, non un sottodominio.
- Nessun cookie; l'unico archivio nel browser è localStorage, già usato per il roster personale.

## Approcci considerati

| | Approccio | Pro | Contro |
|---|---|---|---|
| A | Login con il token API del gioco, permessi dal ruolo Capo/Co-capo | Permessi automatici, si sa chi pubblica | Lavoro doppio, token da ricopiare a ogni login |
| **B** | **Password unica dei capi su un Worker Cloudflare** | **Metà lavoro, uso immediato** | **Password condivisa, non si sa chi ha pubblicato** |
| C | Pubblicazione via GitHub (file nel repository) | Nessun server nuovo | Ogni capo deve avere un account GitHub; ritardo di 1–2 minuti |

**Scelto dall'utente: B.**

## Design

### Server (`worker/`)

Un Cloudflare Worker in JavaScript (`worker/src/index.js`, `worker/wrangler.toml`), con:

- **KV** `ROSTER`, una sola chiave `official` = `{ "roster": { "#TAG": "t"|"s"|"c" }, "published_at": ISO-8601 }`,
  scritta con `expirationTtl` di 90 giorni (stessa conservazione del resto del sito).
- **Secret** `CAPI_PASSWORD` (impostato dall'utente nel pannello Cloudflare o con `wrangler secret put`, mai nel repository).
- **Variabile** `ALLOWED_ORIGIN = https://diabolik-cwl.it` per il CORS.

API:

| Metodo | Percorso | Auth | Risposta |
|---|---|---|---|
| GET | `/roster` | nessuna | `200 {roster, published_at}` oppure `404` se non c'è |
| PUT | `/roster` | `Authorization: Bearer <password>` | valida e salva, `200 {roster, published_at}` |
| DELETE | `/roster` | `Authorization: Bearer <password>` | ritira, `204` |
| POST | `/login` | `Authorization: Bearer <password>` | `204` se corretta (per il controllo all'accesso) |
| OPTIONS | `*` | — | preflight CORS |

Regole:
- Password confrontata a tempo costante; sbagliata → `401` senza dettagli.
- Validazione del corpo di PUT: solo tag nel formato `#[0-9A-Z]{3,15}` (maiuscolo, alfabeto dei tag CoC),
  valori solo `t`/`s`/`c`, al massimo 100 voci, corpo ≤ 16 KB. Altrimenti `400`.
- **Limite tentativi**: dopo 10 password sbagliate in 15 minuti il Worker rifiuta le richieste
  autenticate con `429` per 15 minuti (contatore in KV, chiave globale, senza salvare IP).
- CORS consentito solo da `ALLOWED_ORIGIN` (e `http://localhost:*` per lo sviluppo); `GET` con
  `Cache-Control: no-store`.
- Log del Worker (observability) disattivati, così Cloudflare non conserva richieste/IP per noi.

### Sito

- `export` legge la variabile d'ambiente `COC_ROSTER_API` (nel workflow da `vars.ROSTER_API`) e la
  scrive in `site.json` come `roster_api`. In modalità server locale lo stesso valore arriva dalla
  route `site`. Se è vuota, la funzione è spenta e la sezione CWL è identica a oggi.
- Schede CWL: **Ufficiale** · Selezione · Roster. `#/cwl` apre **Ufficiale** se la funzione è attiva,
  altrimenti Selezione (come oggi); Selezione passa a `#/cwl/selezione`.
- **Ufficiale** riusa la vista del roster in sola lettura (come il roster condiviso via link), con
  sottotitolo "Pubblicato il … alle …" e il pulsante "Salva come mio roster". Senza roster
  pubblicato: messaggio vuoto. Se il server non risponde: avviso, il resto del sito funziona.
- **Roster** (personale): area "Capi" in fondo.
  - Non autenticato: pulsante "Accesso capi" → piccolo modulo in pagina (non `window.prompt`) con
    campo password; verifica con `POST /login`, poi la password resta in `sessionStorage`
    (si cancella chiudendo la scheda) — mai in localStorage.
  - Autenticato: "Pubblica come ufficiale" (chiede conferma in pagina se esiste già un ufficiale),
    "Ritira ufficiale", "Esci".
- La password non compare mai in URL, log della console o messaggi di errore.

### GDPR

- Il roster ufficiale contiene solo tag di giocatori, dati già pubblicati dal sito; nessun dato dei capi.
- Aggiornare la pagina **Privacy**: il roster ufficiale è conservato su Cloudflare (Workers KV, UE/USA,
  responsabile del trattamento con DPA standard), si cancella da solo dopo 90 giorni o quando viene ritirato;
  il sito ora contatta anche il dominio `workers.dev` del server, senza cookie.
- `excluded.txt`: il Worker non lo conosce; la vista filtra comunque solo i tag presenti e quelli
  "non più nel clan". Chi chiede l'esclusione va tolto anche dal roster ufficiale ripubblicando (nota nel README).

### Test

- Worker: `node --test` con un KV finto in memoria (lettura senza roster, PUT/DELETE con password
  giusta/sbagliata, validazione, limite tentativi, CORS).
- Python: `export` scrive `roster_api` in `site.json`; route `site` lo restituisce.
- Prova nel browser sul sito locale con il Worker in `wrangler dev`, poi sul sito pubblicato.

### Messa online (passi dell'utente)

1. Creare un account Cloudflare gratuito (lo fa l'utente).
2. `wrangler login`, poi io creo il KV e pubblico il Worker.
3. L'utente imposta `CAPI_PASSWORD` (`wrangler secret put CAPI_PASSWORD`, la digita lui) e la dà ai capi.
4. Variabile del repository `ROSTER_API` = URL del Worker; il workflow riesporta il sito.

### Limiti accettati

- Workers KV è "eventualmente coerente": dopo una pubblicazione, altri visitatori possono vedere il
  roster precedente fino a circa 60 secondi. Chi pubblica vede subito il nuovo (usa la risposta del PUT).
- Anche il contatore dei tentativi sta in KV, quindi è approssimato; la vera difesa è una password
  lunga (consigliati almeno 16 caratteri casuali).
- Il blocco dopo 10 errori è globale: chi prova password a caso può bloccare per 15 minuti anche i capi.
  Accettato: il roster non è urgente al minuto.

## Lasciato a chi costruisce

Testi esatti dei messaggi, stile dell'area Capi (coerente con `st-card`/`btn`), nomi interni delle funzioni.
