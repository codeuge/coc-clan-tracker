# Rework grafico Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Palette nero/cremisi chiaro+scuro, Inter locale, pulsante del tema, homepage di benvenuto e animazioni, annullabile in un colpo.

**Architecture:** Si cambiano i valori dei token CSS esistenti (nessun rename), si aggiungono `@font-face` locale, un piccolo script inline nel `<head>` per il tema, una vista `viewHome` nel router e un modulo di animazioni in `app.js` (IntersectionObserver + transizioni CSS). Lavoro sul ramo `rework-grafico`, tag `pre-rework` per il rollback.

**Tech Stack:** CSS, JS vanilla, Python 3.14 stdlib (export/server), unittest.

**Spec:** `docs/superpowers/specs/2026-12-21-rework-grafico-design.md`

## Global Constraints

- Nessuna richiesta a host esterni; font `coc_tracker/web/inter.woff2` + `inter-LICENSE.txt` (OFL 1.1).
- Palette e contrasti come nella tabella della spec (AA ≥ 4,5:1 per il testo).
- `prefers-reduced-motion: reduce` → nessun movimento, contenuti visibili.
- Tema: `data-theme` su `<html>`, `localStorage['theme']` ∈ `auto|light|dark`, default `auto`.
- Rotte: `#/` homepage, `#/panoramica` panoramica.
- Nessun push prima dell'OK dell'utente sull'anteprima locale.

## Review Focus

- Script/stile JS disattivato o lento: il contenuto non deve restare invisibile (le classi di comparsa si applicano solo se JS gira e l'observer esiste).
- `localStorage` non disponibile (navigazione privata/bloccata): il tema resta automatico senza errori.
- Dati del clan mancanti (`war_league`/`capital_league` null): il dato sparisce, la homepage regge.
- Numeri con separatori italiani nei contatori: il valore finale mostrato deve essere identico a quello originale.
- Pagine molto lunghe (Membri): la comparsa allo scorrimento non deve far "saltare" lo scroll né rallentare.

---

### Task 0: Rollback e ramo
- [ ] `git tag -a pre-rework 86773b4 -m "Sito prima del rework grafico"`, `git push origin pre-rework`, `git switch -c rework-grafico`.

### Task 1: Font Inter locale
**Files:** Create `coc_tracker/web/inter.woff2`, `coc_tracker/web/inter-LICENSE.txt`; Modify `coc_tracker/web.py` (tipo `font/woff2`), `coc_tracker/web/style.css` (`@font-face`, `body` font). Test: `tests/test_static.py`, `tests/test_web.py`.
- [ ] Test RED: `ExportTest.test_font_is_local` (esistono `static/inter.woff2` che inizia con `wOF2` e `static/inter-LICENSE.txt`); `WebApiTest.test_font_served_as_woff2` (`/static/inter.woff2` → 200, `Content-Type` `font/woff2`).
- [ ] Scaricare Inter variabile latin da Fontsource (`inter:vf@latest/latin-wght-normal.woff2`) e la licenza OFL; `mimetypes.add_type("font/woff2", ".woff2")`.
- [ ] GREEN su tutta la suite; commit `feat: font Inter locale`.

### Task 2: Palette e tema
**Files:** Modify `style.css` (token chiaro/scuro, `[data-theme]`, `--accent-fill`), `index.html` (script tema nel `<head>`, pulsante `#theme` nell'header), `app.js` (ciclo del pulsante, `viewPrivacy` riga sul tema).
- [ ] Token: `:root` = chiaro; `@media (prefers-color-scheme: dark) { :root:not([data-theme=light]) {…scuro} }` e `[data-theme=dark] {…scuro}`.
- [ ] Pulsante: cicla `auto → light → dark`, aggiorna icona/`aria-label`/`title`, `try/catch` su `localStorage`.
- [ ] Verifica browser in entrambi i temi; suite verde; commit `feat: palette nero e cremisi e pulsante del tema`.

### Task 3: Homepage
**Files:** Modify `app.js` (`viewHome`, ROUTES `''→viewHome`, `panoramica→viewOverview`), `index.html` (voce menu Panoramica → `#/panoramica`, marchio → `#/`), `style.css` (stili `.home-*`).
- [ ] Contenuti e dati esattamente come la spec (sezione Homepage); selettore periodo nascosto su `#/`.
- [ ] Verifica browser; suite verde; commit `feat: homepage di benvenuto`.

### Task 4: Animazioni
**Files:** Modify `app.js` (`animatePage(root)`: ingresso + stagger, observer di comparsa, contatori; header compatto allo scroll), `style.css` (keyframes, `.reveal`, hover/press, barre, indicatore schede, reduced-motion).
- [ ] Contatori: animano solo elementi con `data-count` numerico; al termine il testo torna esattamente al valore formattato originale.
- [ ] Verifica browser con e senza "riduci animazioni" (emulazione via CSS media); suite verde; commit `feat: animazioni di pagina e componenti`.

### Task 5: Anteprima
- [ ] Export in scratchpad, server locale, aprire nel browser dell'utente su `#/`, fermarsi e attendere l'OK. Push solo dopo.
