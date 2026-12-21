# Pagina CWL e sito statico GDPR-compliant

**Scopo.** Scegliere con una spunta i giocatori per la CWL (con indice CWL e attacchi) e vedere il roster,
su un sito pubblicabile su GitHub Pages senza ospitare un database.

**Decisioni (con l'utente).**
- Hosting: GitHub Pages, sito statico. Dati raccolti da GitHub Actions (da fare in seguito), per ora solo in locale.
- Roster salvato nel browser (`localStorage`), condivisibile con un link `#/cwl/roster/<tag,tag>`.
  Scartato il salvataggio nel database: richiederebbe un server.
- GDPR: niente cookie, analisi o risorse di terzi (stemma copiato nel sito), `noindex`, pagina Privacy,
  conservazione 90 giorni (`purge`), esclusione su richiesta (`excluded.txt`).

**Realizzato.**
- `python -m coc_tracker export` → `site/` con `index.html` (`data-static`), `static/`, `data/*.json`
  (una vista per file; giorni 7/30/90; fuso di Roma), `robots.txt`, `.nojekyll`.
- `python -m coc_tracker purge [--keep-days 90] [--excluded excluded.txt]`.
- Interfaccia: voce "CWL" (Selezione / Roster), pagina `#/privacy`, piè di pagina con avviso Supercell.

**Da fare.** Workflow GitHub Actions: snapshot (proxy RoyaleAPI) → purge → export → deploy Pages,
con lo storico SQLite su un ramo `data` sovrascritto a ogni giro.
