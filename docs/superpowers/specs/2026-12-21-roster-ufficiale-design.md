# Roster CWL ufficiale — design (versione breve)

Data: 21/12/2026 · Stato: in attesa di approvazione

## Perché

Ogni roster CWL oggi vive solo nel browser di chi lo compone. Il clan vuole **un roster ufficiale
unico** visibile a tutti sul sito. L'utente non vuole server, account né password: pubblica solo
chi gestisce il repository.

## Approcci considerati

| | Approccio | Esito |
|---|---|---|
| A | Login con il token API del gioco (server Cloudflare) | scartato: troppo lavoro |
| B | Password unica dei capi su un Worker Cloudflare | scartato: richiede un account Cloudflare e un server |
| **2** | **File del roster nel repository, aggiornato dal proprietario** | **scelto** |

Una password scritta nel sito statico sarebbe leggibile da chiunque, e il sito non ha dove salvare:
per questo senza server l'unico modo è che il roster ufficiale stia nel repository.

## Design

- **File** `cwl_roster.json` nella radice del repository:
  `{"roster": {"#TAG": "t"|"s"|"c"}, "published_at": "ISO-8601 UTC"}`. Se manca, nessun roster ufficiale.
- **Comandi** (CLI):
  - `python -m coc_tracker roster set "<link o codice>"`: accetta il link di "Copia link"
    (`…#/cwl/roster/<codice>`) o solo il codice, lo decodifica con le stesse regole di `decodeRoster`
    e scrive il file con l'ora attuale. Rifiuta link vuoti o non validi.
  - `python -m coc_tracker roster clear`: cancella il file.
- **Workflow**: `cwl_roster.json` si aggiunge ai `paths` del trigger `push`, così il sito si aggiorna
  appena il file viene inviato su GitHub.
- **Export**: scrive `data/roster.json` (stesso formato) se il file esiste, **togliendo i tag in
  `excluded.txt`** e **non pubblicandolo se `published_at` è più vecchio di `keep_days`** (90 giorni),
  coerente con la conservazione GDPR. Il server locale (`serve`) offre la stessa cosa sulla route `roster`.
- **Sito**: le schede CWL diventano **Ufficiale** · Selezione · Roster.
  - `#/cwl` apre Ufficiale; Selezione passa a `#/cwl/selezione`.
  - Ufficiale riusa la vista del roster in sola lettura (come il roster ricevuto via link), con
    sottotitolo "Pubblicato il … alle …" e il pulsante "Salva come mio roster".
  - Senza roster ufficiale: messaggio "Nessun roster ufficiale pubblicato" e invito a usare Roster.
  - Nella scheda Roster, il testo spiega che per renderlo ufficiale si manda il link al gestore del sito.
- **GDPR**: il file contiene solo tag già pubblicati dal sito; esclusi e scadenza a 90 giorni gestiti
  dall'export. La pagina Privacy cita il roster ufficiale in una riga. README: sezione "Roster ufficiale".

## Test

- Python: `roster set` con link completo, con solo codice, con input non valido; `roster clear`;
  export con/senza file, con tag escluso, con `published_at` scaduto; route `roster` del server locale.
- Browser: sito locale con e senza `cwl_roster.json`.

## Non obiettivi

Password, account, server, storico dei roster, pubblicazione direttamente dal sito.
