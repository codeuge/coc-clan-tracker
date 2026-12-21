> **Superato:** il roster ora è salvato nel browser e il sito è statico; vedi la spec aggiornata.

# CWL roster Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Pagina "CWL" con spunte per scegliere i giocatori (salvate nel DB) e scheda Roster con i selezionati.

**Architecture:** Tabella SQLite `cwl_roster`; funzioni in `queries.py` per leggere/scrivere; `GET/POST /api/cwl` in `web.py`; vista `viewCwl` in `app.js` con due schede.

**Tech Stack:** Python 3.10+ solo libreria standard, SQLite, JS vanilla. Test con `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-21-cwl-roster-design.md`

## Global Constraints

- Nessuna dipendenza esterna. Testi dell'interfaccia in italiano.
- Il POST richiede l'header `X-Coc-Tracker: 1` (altrimenti 403), come `/api/refresh`.
- Nessun limite 15/30 imposto.

## Review Focus

- Tag con `#` nel corpo JSON: va normalizzato (`normalize_tag`) come gli altri tag.
- Giocatore spuntato poi uscito dal clan: compare nel Roster come "non più nel clan", con il nome da `members`.
- Spuntare due volte lo stesso giocatore non crea duplicati; togliere uno non selezionato non dà errore.
- Corpo POST non valido (JSON rotto, `tag` mancante): 400, non 500.
- Doppio click veloce sulla casella: lo stato mostrato deve seguire la risposta del server (in caso di errore la spunta torna com'era e compare un avviso).

---

### Task 1: Tabella, query e API

**Files:**
- Modify: `coc_tracker/db.py` (SCHEMA)
- Modify: `coc_tracker/queries.py` (nuove funzioni in fondo)
- Modify: `coc_tracker/web.py` (`_api` e `do_POST`)
- Test: `tests/test_web.py` (nuova classe `CwlRosterTest(WebApiTest)`)

**Interfaces:**
- Produces: `GET /api/cwl?days=N` → `{...attack_stats(...), "selected": [{"tag", "name", "in_clan": bool}]}`; `POST /api/cwl` body `{"tag": str, "selected": bool}` → `{"ok": true, "selected": [tag, ...]}`.

- [ ] **Step 1: Test che falliscono** in `CwlRosterTest`:
  - `test_roster_empty_by_default`: `api("/api/cwl")["selected"] == []` e `members` presente.
  - `test_select_and_unselect`: POST `{"tag": "#A", "selected": true}` due volte → `selected` contiene `#A` una sola volta; POST `{"tag": "#A", "selected": false}` → vuoto; togliere `#B` non selezionato → 200.
  - `test_select_needs_header`: POST senza header → 403.
  - `test_bad_body_is_400`: body `b"{"` e `{"selected": true}` → 400.
  - `test_left_member_marked`: seleziona `#Z` dopo aver inserito in `members` una riga `(CLAN, "#Z", "Zed", in_clan=0)` → elemento `{"tag": "#Z", "name": "Zed", "in_clan": False}`.
  Pulire `cwl_roster` in `setUp` (la classe eredita i test della base: va bene).
- [ ] **Step 2:** `python -m unittest tests.test_web -v` → i nuovi test falliscono (404).
- [ ] **Step 3:** Schema `CREATE TABLE IF NOT EXISTS cwl_roster (clan_tag TEXT NOT NULL, tag TEXT NOT NULL, added_at TEXT, PRIMARY KEY (clan_tag, tag))`. In `queries.py`: `cwl_roster(db, clan_tag) -> list[dict]` (LEFT JOIN `members`, `in_clan` bool, ordine `added_at`) e `set_cwl_selected(db, clan_tag, tag, selected: bool) -> None` (INSERT OR IGNORE / DELETE, commit). In `web.py`: route `cwl` nel GET = `attack_stats` + `selected` (se `attack_stats` è None → 404 come gli altri); in `do_POST` gestire `/api/cwl` con lo stesso controllo header, leggere `Content-Length`, validare → 400 `{"error": "richiesta non valida"}`.
- [ ] **Step 4:** `python -m unittest discover tests -v` → tutto PASS.

### Task 2: Interfaccia

**Files:**
- Modify: `coc_tracker/web/index.html` (voce menu `<a href="#/cwl" data-route="cwl" data-icon="shield">` con testo "CWL", dopo Statistiche attacchi; usare un'icona esistente in `icon()`)
- Modify: `coc_tracker/web/app.js` (route `cwl: viewCwl`; `viewCwl(arg)`)
- Modify: `coc_tracker/web/style.css` (schede e casella, se servono stili)

**Interfaces:**
- Consumes: `GET/POST /api/cwl` del Task 1; `dataTable`, `toolbar`, `tiles`, `card`, `cwlPill`, `player`, `thPill`, `flash`.

- [ ] **Step 1:** `viewCwl(arg)`: `arg === 'roster'` → scheda Roster, altrimenti Selezione. In testa due link-scheda (`#/cwl`, `#/cwl/roster`) con quello attivo evidenziato.
- [ ] **Step 2: Selezione:** colonne ✓ (checkbox; `onclick` con `stopPropagation` per non aprire la scheda membro; ordinabile per selezionato), Giocatore, TH, Indice CWL (`cwlPill`), Attacchi (stessa cella di `viewStats`: estrarre una funzione `attacksCell(m)` condivisa). Ricerca, contatore "N selezionati". Al cambio: POST, poi aggiorna il set locale dalla risposta; su errore ripristina la spunta e `flash(..., 'bad')`. Ordine iniziale: indice CWL decrescente.
- [ ] **Step 3: Roster:** righe = selezionati; per chi è nel clan usa i dati di `members`, per gli altri riga con nome e tag "non più nel clan". Ordine TH desc poi indice CWL desc. Tessere: Giocatori, Indice CWL medio, distribuzione TH (es. "TH17 ×5 · TH16 ×3"). Colonna con pulsante "Togli". Vuoto → messaggio con link a `#/cwl`.
- [ ] **Step 4:** Riavviare il server, aprire `http://localhost:8787/#/cwl`, spuntare due giocatori, aprire Roster, togliere uno, ricaricare la pagina: lo stato è conservato. `node --check coc_tracker/web/app.js` senza errori; `python -m unittest discover tests` PASS.
