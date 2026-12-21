# Documentazione tecnica

Questo documento spiega come funziona il tracker dall'interno: flusso dei dati, moduli,
schema del database, API JSON del server web e regole di calcolo delle statistiche.
Per installazione e uso quotidiano vedi il [README](../README.md).

## Panoramica

L'API di Clash of Clans restituisce solo lo **stato attuale** del clan. Il tracker la interroga
periodicamente (uno *snapshot*), salva ogni risposta in SQLite e ricava lo storico confrontando
gli snapshot tra loro.

```
API Clash of Clans ──► api.py (CocClient)
                            │
                            ▼
                      tracker.py (take_snapshot) ──► SQLite (db.py)
                                                         │
                       ┌─────────────────────────────────┤
                       ▼                                 ▼
              report.py (build_report)            queries.py (JSON)
                       │                                 │
                       ▼                                 ▼
                 report.html                  web.py ──► web/ (app.js)
```

Vincoli di progetto:

- **Solo libreria standard** (Python 3.10+): `urllib`, `sqlite3`, `http.server`, `argparse`.
  Non c'è un `requirements.txt` e non deve servire.
- **Interfaccia senza framework:** HTML, CSS e JavaScript puri, grafici disegnati in SVG.
- **Orari in UTC** nel database, nel formato `YYYY-MM-DDTHH:MM:SSZ`. La conversione al fuso
  locale avviene nel browser (parametro `tz`) o nel report HTML.
- **Testi in italiano**, sia nell'interfaccia sia nel codice.

## Moduli

| File | Ruolo |
|---|---|
| `coc_tracker/__main__.py` | Punto di ingresso per `python -m coc_tracker` |
| `coc_tracker/cli.py` | Comandi da riga di comando, lettura del `.env`, messaggi d'errore dell'API |
| `coc_tracker/api.py` | Client HTTP minimale (`CocClient`), normalizzazione dei tag |
| `coc_tracker/db.py` | Schema SQLite, connessione (WAL) e migrazioni |
| `coc_tracker/tracker.py` | Snapshot: clan, membri, eventi, guerre, CWL, raid |
| `coc_tracker/report.py` | Statistiche di base (`build_report`) e report HTML statico |
| `coc_tracker/queries.py` | Interrogazioni per l'interfaccia web, livelli di attività, indice CWL |
| `coc_tracker/web.py` | Server HTTP: API JSON e file statici |
| `coc_tracker/web/` | Interfaccia web a pagina singola (`index.html`, `app.js`, `style.css`) |
| `run_snapshot.pyw` | Snapshot + report senza finestra, per l'Utilità di pianificazione |
| `snapshot.bat`, `web.bat` | Avvio rapido su Windows |
| `tests/` | Test con `unittest` |

### `api.py`

`CocClient` espone un metodo per ogni endpoint usato:

| Metodo | Endpoint |
|---|---|
| `clan(tag)` | `GET /clans/{tag}` |
| `current_war(tag)` | `GET /clans/{tag}/currentwar` |
| `league_group(tag)` | `GET /clans/{tag}/currentwar/leaguegroup` |
| `cwl_war(war_tag)` | `GET /clanwarleagues/wars/{war_tag}` |
| `capital_raid_seasons(tag, limit=2)` | `GET /clans/{tag}/capitalraidseasons` |
| `war_log(tag, limit=20)` | `GET /clans/{tag}/warlog` (al momento non usato) |

Ogni risposta HTTP non 2xx diventa un `ApiError(status, reason, message)`.

`normalize_tag` porta ogni tag alla forma canonica: maiuscolo, con `#` iniziale e con la lettera
`O` sostituita da `0` (nei tag di Clash la O non esiste). Tutti i tag salvati passano da qui.

### `cli.py`

Legge `.env` dalla cartella corrente e da quella del progetto, senza sovrascrivere variabili
d'ambiente già impostate. Variabili riconosciute:

| Variabile | Obbligatoria | Significato |
|---|---|---|
| `COC_API_TOKEN` | sì (tranne `report` e `serve` in sola lettura) | Chiave da developer.clashofclans.com |
| `COC_CLAN_TAG` | sì, se non si passa `--clan` | Tag del clan |
| `COC_API_BASE` | no | URL base alternativo, per esempio il proxy di RoyaleAPI |
| `COC_DB_PATH` | no | Percorso del database (default `data/coc_tracker.db`) |

Comandi e opzioni:

| Comando | Opzioni | Effetto |
|---|---|---|
| `check` | — | Verifica token e tag, segnala se il registro guerre è privato |
| `snapshot` | `--report FILE`, `--days N` | Uno snapshot; facoltativamente rigenera il report |
| `watch` | `--interval MIN` (15), `--report FILE`, `--days N` | Snapshot in ciclo; gli errori di rete o API non lo interrompono |
| `report` | `--out FILE`, `--days N` (30), `--wars N` (10) | Report HTML dallo storico, senza chiamare l'API |
| `serve` | `--host` (127.0.0.1), `--port` (8787), `--open` | Interfaccia web |

Opzioni globali, da mettere **prima** del comando: `--clan TAG`, `--db PERCORSO`.

`_explain` traduce gli errori più comuni (403 IP non autorizzato, 403 token, 404 clan, 503
manutenzione) in un suggerimento leggibile.

### `tracker.py`

`take_snapshot(client, db, clan_tag)` esegue un giro completo dentro **una sola transazione**:

1. `GET /clans/{tag}`: se fallisce, lo snapshot viene annullato.
2. `record_clan`: inserisce `clan_snapshots` e `member_snapshots`, aggiorna `members` e genera
   gli eventi confrontando la lista attuale con quella salvata:
   - `join`: tag nuovo, oppure tag già noto con `in_clan = 0` (dettaglio "rientrato");
   - `leave`: tag con `in_clan = 1` che non compare più;
   - `role_change`, `name_change`: con dettaglio "vecchio → nuovo".

   Al **primo snapshot in assoluto** nessun membro genera l'evento `join`: è la base di partenza.
3. Guerra normale (`record_war`), CWL (`record_cwl`) e raid (`record_raids`). Queste parti sono
   facoltative: un loro errore diventa un avviso in `summary["warnings"]` e non annulla lo snapshot.
   Un 403 sulla guerra corrente significa registro guerre privato.

Restituisce un riepilogo: `clan`, `members`, `events`, `war` (stato), `cwl_wars`,
`raid_seasons`, `warnings`.

**Guerre.** `record_war` salva solo le guerre negli stati `preparation`, `inWar` e `warEnded`,
viste dal lato del nostro clan (che può essere `clan` o `opponent` nella risposta). La chiave
è `war_key = "<tag clan>|<inizio preparazione>"`, stabile per tutta la durata della guerra:
gli snapshot successivi aggiornano la stessa riga. L'esito (`win`/`lose`/`tie`) si calcola solo
a guerra finita: prima le stelle, poi la percentuale di distruzione. Una guerra già registrata
come CWL non viene declassata a `regular`.

Gli attacchi si aggiornano con un *upsert* che conserva `first_seen`, il momento del primo
snapshot in cui l'attacco compare: è il dato usato per stimare quando il giocatore ha giocato.

**CWL.** Per ogni round del gruppo, `record_cwl` cerca la guerra che coinvolge il clan. La tabella
`cwl_seen` ricorda quali `war_tag` sono nostri (`ours = 1`) e quali no (`ours = 0`): così gli
snapshot successivi riscaricano solo la nostra guerra del round, e nessuna se è già `warEnded`.
Al primo passaggio servono fino a 4 chiamate per round (una per guerra del gruppo).

**Raid.** `record_raids` salva gli ultimi 2 weekend della Capitale con i membri che hanno
attaccato. La chiave è `(clan_tag, start_time)`, quindi un weekend in corso viene aggiornato.

### `db.py`

`connect(path)` crea la cartella se manca, attiva il journal **WAL** (il server web legge mentre
lo snapshot scrive), applica lo schema con `CREATE TABLE IF NOT EXISTS` ed esegue `_migrate`.
Le righe sono `sqlite3.Row`. Il percorso speciale `:memory:` è usato dai test.

## Schema del database

| Tabella | Chiave | Contenuto |
|---|---|---|
| `clan_snapshots` | `id` | Uno per snapshot: livello, punti, numero membri, record guerre, leghe, stemma |
| `member_snapshots` | `(snapshot_id, tag)` | Stato di ogni membro in quello snapshot: ruolo, TH, livello, trofei, donazioni della stagione |
| `members` | `(clan_tag, tag)` | Anagrafica: nome e ruolo attuali, `first_seen`, `last_seen`, `in_clan` |
| `events` | `id` | Movimenti: `join`, `leave`, `role_change`, `name_change` con `detail` |
| `wars` | `war_key` | Una riga per guerra (normale o CWL): stato, orari, avversario, stelle, distruzione, esito |
| `war_members` | `(war_key, tag)` | Nostro schieramento: posizione, TH, attacchi usati |
| `war_attacks` | `(war_key, attacker_tag, attack_order)` | Ogni attacco: bersaglio, stelle, distruzione, durata, `first_seen` |
| `war_opponents` | `(war_key, tag)` | Schieramento avversario, per conoscere il TH dei bersagli |
| `cwl_seen` | `war_tag` | War tag CWL già esaminati e se riguardano il clan |
| `raid_seasons` | `(clan_tag, start_time)` | Weekend della Capitale: oro totale, raid, attacchi, distretti, ricompense |
| `raid_members` | `(clan_tag, start_time, tag)` | Attacchi, limiti e oro saccheggiato per membro |

Note:

- `donations` e `donations_received` in `member_snapshots` sono i **contatori di stagione del
  gioco**, che si azzerano a ogni reset. Le donazioni di un periodo si ricavano dalle differenze.
- `wars.war_type` vale `regular` o `cwl`; `war_tag` è valorizzato solo per la CWL.
- `wars.attacks_per_member` vale 2 nelle guerre normali e 1 in CWL, se l'API non lo indica.

Per aggiungere una colonna a una tabella esistente: aggiungila allo `SCHEMA` (per i database nuovi)
e a `_migrate` con `ALTER TABLE` (per quelli già creati), come è stato fatto per
`war_attacks.first_seen`.

## Regole di calcolo

### Donazioni in un periodo

`report.donation_delta(values)` somma gli incrementi di una serie di contatori. Se un valore è
minore del precedente, il contatore è stato azzerato dal cambio di stagione: l'incremento conta
come il nuovo valore. Così il totale degli ultimi N giorni resta corretto anche a cavallo del reset.

L'inizio della stagione (`queries.season_start`) è l'**ultimo lunedì del mese alle 05:00 UTC**.

### Ultima attività

`report._is_activity(prev, cur)` considera attivo un giocatore tra due snapshot consecutivi se
aumentano donazioni, truppe ricevute, livello esperienza o trofei, oppure se cambiano i trofei
della base del costruttore. Un attacco in guerra (`war_attacks.first_seen`) è un accesso certo e
ha la precedenza se più recente. È una stima: un giocatore che entra senza fare nessuna di queste
cose non risulta attivo.

### Livello di attività

`queries.activity_levels` classifica ogni membro sulle **ultime 48 ore** (`ACTIVITY_HOURS`):

| Livello | Condizione |
|---|---|
| `inactive` | 0 truppe donate e ricevute, 0 attacchi in guerra, 0 oro della Capitale |
| `at_risk` | Truppe donate + ricevute tra 1 e 99, nessun attacco né oro |
| `active` | Truppe ≥ 100 (`ACTIVE_TROOPS`), oppure almeno un attacco in guerra o oro della Capitale |
| `very_active` | I primi 10 (`VERY_ACTIVE_TOP`) per punteggio di stagione tra chi non è inattivo |

L'oro della Capitale conta se il weekend è in corso o è finito nelle ultime 48 ore.

**Punteggio di stagione.** Per ogni voce della stagione in corso (donate, ricevute, attacchi in
guerra, oro della Capitale) si divide il valore del membro per il migliore del clan, poi si fa
la media pesata con `SCORE_WEIGHTS`:

| Voce | Peso |
|---|---|
| Truppe donate | 0,50 |
| Attacchi in guerra | 0,20 |
| Truppe ricevute | 0,20 |
| Oro della Capitale | 0,10 |

Le voci in cui nessuno ha fatto nulla vengono escluse e i pesi rimanenti riproporzionati.
Il risultato (0–1) è mostrato anche come indice da 1 a 10 (`1 + 9 × punteggio`). I "molto attivi"
ricevono una fascia: Top 1, Top 3, Top 5, Top 10.

### Indice CWL

`queries.cwl_index` aiuta a scegliere chi schierare nella Lega. Per ogni membro calcola quattro
rapporti tra 0 e 1, li pesa con `CWL_WEIGHTS` e restituisce un indice da 1 a 10 e una classifica:

| Parametro | Peso | Calcolo |
|---|---|---|
| Affidabilità | 0,40 | Attacchi usati / attacchi a disposizione nel periodo |
| Efficacia | 0,30 | Percentuale di attacchi da 3 stelle |
| Forza | 0,15 | Municipio, dal più basso (0) al più alto (1) del clan |
| Attività | 0,15 | Punteggio di stagione rapportato al migliore |

I parametri senza dati (per esempio nessuna guerra registrata) non entrano nella media; in quel
caso l'indice è marcato `partial`.

### Statistiche attacchi

`queries.attack_stats` considera le guerre (normali e CWL) iniziate nel periodo e, per ogni membro,
conta le stelle (0–3), la distruzione media, il TH medio dei bersagli e la percentuale di 3 stelle
contro TH uguale, superiore di uno (`up`) e inferiore di uno (`down`). Gli attacchi mancati
contano solo le guerre concluse; quelli a disposizione escludono le guerre ancora in preparazione.

## Server web

`web.py` usa `ThreadingHTTPServer` e apre una connessione SQLite per ogni richiesta.
Per default ascolta solo su `127.0.0.1`.

### File statici

`/` e `/index.html` servono `web/index.html`; `/static/<file>` serve un file della cartella `web/`.
Sono rifiutati percorsi con sottocartelle e nomi che iniziano con un punto.

### API JSON

Tutte le risposte sono JSON UTF-8 con `Cache-Control: no-store`. Parametri comuni:

- `days`: periodo in giorni, da 1 a 365 (default 30);
- `tz`: scostamento del fuso del browser in minuti, da −840 a 840 (default 0), usato per
  raggruppare i grafici per ora o per giorno.

| Metodo e percorso | Parametri | Funzione | Contenuto |
|---|---|---|---|
| `GET /api/overview` | `days`, `tz` | `queries.overview` | Clan, totali, livelli di attività, guerra in corso e chi deve attaccare, ultimo raid, movimenti recenti, andamento membri/punti, donazioni al giorno, migliori donatori |
| `GET /api/members` | `days`, `wars`, `tz` | `queries.members` | Membri attuali con donazioni, attività, guerre e raid |
| `GET /api/stats` | `days`, `tz` | `queries.attack_stats` | Statistiche attacchi e indice CWL per membro |
| `GET /api/member/<tag>` | `days`, `tz` | `queries.member` | Scheda del giocatore: serie storiche, guerre con attacchi, raid, movimenti |
| `GET /api/wars` | — | `queries.wars` | Ultime 100 guerre e bilancio vittorie/sconfitte/pareggi |
| `GET /api/war/<war_key>` | — | `queries.war` | Dettaglio di una guerra con lo schieramento e gli attacchi |
| `GET /api/raids` | `start` | `queries.raids` | Ultimi 52 weekend raid, dettaglio di quello scelto, chi non ha attaccato |
| `GET /api/events` | `days` | `queries.events` | Movimenti del periodo |
| `POST /api/refresh` | — | `tracker.take_snapshot` | Esegue subito uno snapshot dall'API di Clash of Clans |

I tag e le `war_key` nel percorso vanno codificati (`encodeURIComponent`). Codici di risposta:
404 se il dato non esiste (o se non c'è ancora nessuno snapshot), 500 con `{"error": ...}` per
errori imprevisti.

`POST /api/refresh`:

- richiede l'header `X-Coc-Tracker: 1`, altrimenti 403. Un sito esterno non può inviarlo senza
  un preflight CORS, che il server non concede: solo l'interfaccia può avviare uno snapshot;
- restituisce 503 se manca `COC_API_TOKEN`, 502 se l'API di Clash of Clans risponde con errore;
- è protetto da un lock: due richieste ravvicinate non producono due snapshot paralleli;
- in caso di successo risponde `{"ok": true, "members", "war", "events", "warnings"}`.

### Interfaccia

`web/app.js` è un'applicazione a pagina singola con router basato sull'hash:

| Hash | Pagina |
|---|---|
| `#/` | Panoramica |
| `#/membri` | Membri |
| `#/membro/<tag>` | Scheda del giocatore |
| `#/statistiche` | Statistiche attacchi e indice CWL |
| `#/guerre` | Elenco guerre |
| `#/guerra/<war_key>` | Dettaglio guerra |
| `#/raid`, `#/raid/<start>` | Weekend raid |
| `#/movimenti` | Movimenti |

All'apertura la pagina chiama `POST /api/refresh` e poi mostra i dati; se la chiamata fallisce
mostra un avviso e gli ultimi dati salvati. Il selettore 7/30/90 giorni imposta `days` per tutte
le pagine. Con 7 giorni i grafici sono orari, altrimenti giornalieri.

## Report HTML statico

`report.write_report` genera un singolo file HTML autonomo (stili inclusi) da `build_report`:
membri con donazioni nel periodo, ultima attività, guerre e raid; guerra in corso; ultime
guerre concluse; movimenti. È utile da aprire senza avviare il server o da inviare a qualcuno.

## Test

```
python -m unittest discover -s tests -t .
```

| File | Copre |
|---|---|
| `tests/test_tracker.py` | Tag e date, donazioni con reset di stagione, eventi dei membri, guerre, snapshot completo (CWL e raid inclusi), registro guerre privato |
| `tests/test_stats.py` | Statistiche attacchi, conservazione di `first_seen`, livelli di attività, inizio stagione, indice CWL |
| `tests/test_web.py` | Endpoint JSON, file statici e blocco dei percorsi non ammessi, `/api/refresh` e il suo header |

I test usano un database in memoria e un client finto (`FakeClient`) al posto dell'API:
non serve una chiave.

## Limiti noti

- Lo storico parte dal primo snapshot: i dati precedenti non sono recuperabili.
- Un attacco viene registrato solo se uno snapshot lo vede prima che la guerra successiva
  sostituisca quella corrente: durante una guerra serve almeno uno snapshot ogni ora.
- Con il registro guerre privato le guerre normali non sono disponibili.
- La chiave API è legata a un IP pubblico: se l'IP cambia, la chiave smette di funzionare.
- "Ultima attività" e livelli di attività sono stime basate su ciò che l'API espone.
