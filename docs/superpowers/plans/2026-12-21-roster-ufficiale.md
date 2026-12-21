# Roster CWL ufficiale Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Un roster CWL ufficiale salvato in `cwl_roster.json` nel repository, impostato da CLI e mostrato a tutti nella scheda "Ufficiale" del sito.

**Architecture:** Nuovo modulo `coc_tracker/roster.py` (decodifica del link, lettura/scrittura del file, filtro GDPR). La CLI lo usa per `roster set/clear`; `export` e il server locale espongono il payload filtrato come `roster` (file `data/roster.json` / route `/api/roster`). Il frontend aggiunge la scheda Ufficiale riusando la vista roster in sola lettura.

**Tech Stack:** Python 3.14 solo libreria standard, unittest; JS vanilla in `coc_tracker/web/app.js`.

**Spec:** `docs/superpowers/specs/2026-12-21-roster-ufficiale-design.md`

## Global Constraints

- File: `cwl_roster.json` nella radice, `{"roster": {"#TAG": "t"|"s"|"c"}, "published_at": "YYYY-MM-DDTHH:MM:SSZ"}`.
- Formato del codice nel link: `t:#A,#B|s:#C|c:#D` (URL-encoded nel link `…#/cwl/roster/<codice>`), stesse regole di `decodeRoster` in app.js.
- Payload esposto al sito (sempre presente): `{"roster": {...}, "published_at": str|None}`; vuoto se file mancante, illeggibile o più vecchio di `keep_days` (90).
- Tag in `excluded.txt` mai esposti.
- Nessuna dipendenza esterna; testi UI in italiano.

## Review Focus

- Link copiato con spazi/virgolette attorno o con `%23` non decodificato → deve funzionare comunque (strip + unquote).
- Tag in minuscolo nel codice (incollato a mano) → normalizzati in maiuscolo come fa `normalize_tag`.
- `cwl_roster.json` corrotto o con valori non validi → il sito mostra "nessun roster", export non fallisce.
- Roster ufficiale con tag non più nel clan → mostrati come "non più nel clan" (comportamento esistente della vista).
- Workflow: modifica a `cwl_roster.json` deve far ripartire il deploy (paths del trigger push).

---

### Task 1: Modulo roster e comandi CLI

**Files:**
- Create: `coc_tracker/roster.py`
- Modify: `coc_tracker/cli.py` (nuovo sottocomando `roster`)
- Test: `tests/test_roster.py`

**Interfaces:**
- Produces:
  - `decode_roster(text: str) -> dict[str, str]` — accetta link completo o codice; prende la parte dopo l'ultimo `/cwl/roster/` se presente, `strip()` di spazi e virgolette, `urllib.parse.unquote`, poi parsing `k:lista|…`; tag passati per `normalize_tag`; ignora parti con chiave non in `t,s,c`.
  - `save_official(path: str, roster: dict, now: datetime | None = None) -> dict` — scrive il file (JSON indentato, chiavi ordinate) e restituisce il contenuto.
  - `official_payload(path: str, excluded: set[str] = frozenset(), keep_days: int = KEEP_DAYS, now: datetime | None = None) -> dict` — `{"roster": ..., "published_at": ...}` filtrato; vuoto (`{"roster": {}, "published_at": None}`) se mancante/illeggibile/scaduto.
  - CLI: `python -m coc_tracker roster set TEXT [--file PATH]`, `python -m coc_tracker roster clear [--file PATH]`; default `--file` = `PROJECT_ROOT/cwl_roster.json`.

- [ ] **Step 1: Write the failing tests** in `tests/test_roster.py`:
  - `test_decode_full_link`: `decode_roster("https://diabolik-cwl.it/#/cwl/roster/" + quote("t:#AAA,#BBB|s:#CCC|c:#DDD", safe=""))` == `{"#AAA":"t","#BBB":"t","#CCC":"s","#DDD":"c"}`
  - `test_decode_code_only_and_messy_input`: `decode_roster('  "t:#aaa|x:#ZZZ|c:"  ')` == `{"#AAA":"t"}`
  - `test_save_and_payload`: save `{"#AAA":"t"}` con `now=2026-12-21T10:00:00Z` → payload con stesso roster e `published_at == "2026-12-21T10:00:00Z"`
  - `test_payload_filters_excluded`: excluded `{"#AAA"}` → `#AAA` assente
  - `test_payload_expired`: `now` = published + 91 giorni, keep_days 90 → payload vuoto
  - `test_payload_missing_or_corrupt`: file inesistente e file con `"{non json"` e file con valore `"x"` per un tag → payload vuoto / tag con valore non valido scartato
  - `test_cli_set_and_clear`: `cli.main(["roster","set","t:#AAA","--file",p])` crea il file; `set` con `"|||"` → `SystemExit` con codice ≠ 0 e file invariato; `clear` lo rimuove (e non fallisce se già assente).

- [ ] **Step 2: Run** `python -m unittest tests.test_roster -v` — Expected: FAIL (ModuleNotFoundError `coc_tracker.roster`).

- [ ] **Step 3: Implement** `coc_tracker/roster.py` e il sottocomando in `cli.py` (`cmd_roster`, stampa "Roster ufficiale salvato: N titolari, N sostituti, N convocati." / "Roster ufficiale rimosso."; input senza tag → `SystemExit("Link o codice del roster non valido.")`).

- [ ] **Step 4: Run** `python -m unittest tests.test_roster -v` — Expected: tutti OK.

- [ ] **Step 5: Commit** `feat: comando roster per il roster CWL ufficiale`

### Task 2: Export e server locale espongono il roster

**Files:**
- Modify: `coc_tracker/static_site.py` (`export_site(..., official=None)` scrive `data/roster.json`)
- Modify: `coc_tracker/cli.py` (`cmd_export` e `cmd_serve` passano roster + excluded)
- Modify: `coc_tracker/web.py` (`make_handler(..., roster_path=None, excluded_path=None)`, route `roster`; `serve` inoltra i due argomenti)
- Test: `tests/test_static.py`, `tests/test_web.py`

**Interfaces:**
- Consumes: `official_payload`, `load_excluded` (privacy.py).
- Produces: `data/roster.json` e `/api/roster` con il payload di Global Constraints; in assenza di `official`/`roster_path` → payload vuoto.

- [ ] **Step 1: Write failing tests**
  - `ExportTest.test_roster_written`: `export_site(..., official={"roster":{"#AAA":"t"},"published_at":"2026-12-21T10:00:00Z"})` → `data/roster.json` uguale; senza `official` → `{"roster":{},"published_at":null}`.
  - `WebApiTest.test_roster_route`: handler creato con `roster_path` di un file salvato con `save_official` ed `excluded_path` che esclude un secondo tag → `/api/roster` restituisce solo il tag non escluso; senza `roster_path` → payload vuoto.
- [ ] **Step 2: Run** `python -m unittest tests.test_static tests.test_web -v` — Expected: FAIL sui due nuovi test.
- [ ] **Step 3: Implement.** In `cmd_export`: `official_payload(args.roster, load_excluded(args.excluded), args.keep_days)`; aggiungere `--roster` e `--excluded` (default in PROJECT_ROOT) a `export` e `serve`. La route `roster` legge il file a ogni richiesta (modifiche visibili senza riavvio).
- [ ] **Step 4: Run** `python -m unittest discover tests` — Expected: tutti OK.
- [ ] **Step 5: Commit** `feat: export e server locale pubblicano il roster ufficiale`

### Task 3: Scheda Ufficiale, workflow, Privacy e README

**Files:**
- Modify: `coc_tracker/web/app.js` (`staticPath`: `roster` → `roster.json`; `cwlTabs`; `viewCwl`; `cwlRoster` con modalità ufficiale; testo nella scheda Roster; `viewPrivacy` una riga)
- Modify: `.github/workflows/update.yml` (paths push + `cwl_roster.json`)
- Modify: `README.md` (sezione "Roster ufficiale")

**Interfaces:**
- Consumes: `api('roster')` → payload.
- Produces: rotte `#/cwl` (Ufficiale), `#/cwl/selezione`, `#/cwl/roster`, `#/cwl/roster/<codice>`.

- [ ] **Step 1:** `cwlTabs(active)` con tre schede: `#/cwl` "Ufficiale", `#/cwl/selezione` "Selezione", `#/cwl/roster` "Roster". `viewCwl`: `''` → ufficiale, `selezione` → `cwlSelect`, `roster` → come oggi.
- [ ] **Step 2:** `cwlRoster(d, sharedRoster, official)`: se `official` è passato → sola lettura, titolo "Roster ufficiale", sottotitolo "Pubblicato il GG/MM/AAAA alle HH:MM", azione "Salva come mio roster"; se vuoto → card con "Nessun roster ufficiale pubblicato." e link alla scheda Roster. Scheda Roster: il piede spiega "Per renderlo ufficiale manda il link (Copia link) a chi gestisce il sito."
- [ ] **Step 3:** Privacy: una riga "Il roster CWL ufficiale contiene solo tag di giocatori, è pubblicato dai gestori del sito e non viene mostrato oltre i 90 giorni." Workflow: aggiungere `"cwl_roster.json"` ai `paths`. README: comandi `roster set/clear` e flusso capi → link → gestore.
- [ ] **Step 4: Verifica nel browser** sul sito locale (`python -m coc_tracker export --out <scratch>` + server statico): senza file → messaggio vuoto; con `roster set` di 3 tag → sezioni corrette, data mostrata, "Salva come mio roster" funziona; schede Selezione/Roster invariate. `python -m unittest discover tests` tutti OK.
- [ ] **Step 5: Commit** `feat: scheda Ufficiale nella sezione CWL`
