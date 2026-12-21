# Rework grafico del sito — design

Data: 21/12/2026 · Stato: in attesa di approvazione

## Perché

Il sito (`https://diabolik-cwl.it`) è aperto a chiunque, non solo ai membri. L'utente vuole che
sembri **professionale** e che la prima pagina presenti il clan a chi arriva: "facciamo sempre CWL e
guerre" e "facciamo sempre i Giochi del Clan e gli assalti alla capitale". Vuole anche un sito
più vivo (animazioni) e senza dipendenze esterne per i font. Ogni passo deve poter essere annullato.

## Obiettivi

1. **Palette "Nero e cremisi"** (opzione B scelta nelle bozze), una variante per il tema chiaro e
   una per lo scuro.
2. **Font Inter**, salvato dentro il sito (nessun collegamento esterno).
3. **Homepage di benvenuto** come prima pagina (`#/`).
4. **Animazioni**: ingresso delle pagine, comparsa durante lo scorrimento, componenti animati.
5. **Pulsante del tema**: automatico / chiaro / scuro (scelta dell'utente, vedi "Decisioni mie").
6. **Rollback** semplice dell'intero rework.

## Non obiettivi

- Framework, librerie o passaggi di build (scartati: vedi Approcci).
- Statistiche di bottino della capitale (esclusione chiesta dall'utente).
- Tracciamento dei punti dei Giochi del Clan (rimandato; per ora solo testo).
- Sezione "Clan attivo" nella homepage (tolta dall'utente).
- Cambiare dati, calcoli o funzionalità delle pagine esistenti.

## Anti-obiettivi

- Animazioni che rallentano la lettura o che non si spengono con "riduci animazioni" del sistema.
- Richieste a server esterni (font, librerie, CDN): il sito deve restare senza terze parti (GDPR).
- Testo poco leggibile: contrasto almeno WCAG AA (4,5:1 per il testo normale) in entrambi i temi.
- Il layout che "salta" (resta valida la correzione `scrollbar-gutter: stable`).

## Approcci considerati

| | Approccio | Esito |
|---|---|---|
| **1** | **Rinnovare CSS e JS esistenti, animazioni con CSS + IntersectionObserver** | **scelto** |
| 2 | Framework (Tailwind/React) con build | scartato: riscrittura quasi totale, Node nel workflow, sito più pesante, non serve per le animazioni richieste |
| 3 | Landing come pagina separata, tracker in `/tracker/` | scartato: due set di stili, cambiano gli indirizzi già condivisi |

## Rollback

- Prima di iniziare: tag annotato **`pre-rework`** sull'ultimo commit pubblicato di `main`
  (`86773b4`), inviato anche su GitHub.
- Tutto il lavoro su ramo **`rework-grafico`**; il fix della barra (`7a56bed`, ancora locale) entra
  nel ramo.
- L'utente vede l'anteprima in locale e approva **prima** del push (vedi memoria del progetto).
- Unione in `main` con **un solo merge commit** (`--no-ff`). Rollback: `git revert -m 1 <merge>`
  + push → il workflow ripubblica la versione precedente. Non serve riscrivere la storia.

## Design

### Palette (token CSS in `style.css`)

Si sostituiscono i valori dei token esistenti (`--page`, `--surface*`, `--ink*`, `--border`,
`--accent*`, `--header-*`, `--shadow`…), senza rinominarli, così tutte le pagine si aggiornano.

| Token | Chiaro | Scuro |
|---|---|---|
| `--page` | `#f7f6f5` | `#0d0c0e` |
| `--surface` | `#ffffff` | `#17151a` |
| `--surface-2` / `-3` | `#faf9f8` / `#f1efee` | `#1d1a20` / `#241f26` |
| `--ink` / `-2` / `-3` | `#141214` / `#5b5558` / `#757073` | `#efeaea` / `#a39b9d` / `#8b8386` |
| `--border` | `#e7e3e2` | `#2a2629` |
| `--accent` (testi, bordi, dettagli) | `#9f1d2b` (cremisi) | `#e5484d` |
| `--accent-fill` (nuovo: fondo dei pulsanti pieni e della scheda attiva) | `#9f1d2b` | `#c8323a` |
| `--accent-ink` | `#ffffff` | `#ffffff` |
| `--header-bg` | grafite `#141214 → #241a1e` | `#0a090b → #1a1216` |

- Contrasti verificati (WCAG): testo secondario 6,7–7,2:1, testo terziario 4,9:1, accento su
  pagina 7,3:1 (chiaro) e 5,0:1 (scuro), testo bianco sui pulsanti 7,8:1 (chiaro) e 5,3:1 (scuro).
- I colori **semantici** restano distinti dall'accento: buono/attenzione/male, e i ruoli CWL
  (titolare verde, sostituto ambra, convocato blu) — ritarati per armonizzare con la palette ma
  non rossi, così il rosso resta "marca" e "errore" non si confonde con "titolare".
- Le serie dei grafici restano due colori distinguibili (serie 1 cremisi/rosso, serie 2 grafite o
  blu-ardesia), controllate per contrasto su entrambi gli sfondi.
- Valori finali di dettaglio (toni `--t-*`, `-bg`, ombre) lasciati al builder entro questi vincoli,
  verificando il contrasto AA.

### Tema

- Attributo `data-theme="light|dark"` su `<html>`; senza attributo vale `prefers-color-scheme`.
- Pulsante nell'header che cicla **Automatico → Chiaro → Scuro**, con icona e `aria-label`.
- Scelta in `localStorage` (chiave `theme`), letta da un piccolo script inline nel `<head>` prima
  del CSS, così non c'è il lampo del tema sbagliato. Nessun cookie.
- Pagina Privacy: la memoria locale contiene anche la preferenza del tema.

### Font

- **Inter** variabile (pesi 100–900), sottoinsieme latin, file `coc_tracker/web/inter.woff2`
  scaricato da Fontsource, più `coc_tracker/web/inter-LICENSE.txt` (SIL OFL 1.1).
- `@font-face` con `font-display: swap`; fallback all'attuale pila di font di sistema per caratteri
  fuori dal sottoinsieme (nomi dei giocatori con simboli).
- File singoli accanto a `style.css` perché l'export copia solo file sciolti e il server locale
  rifiuta sottocartelle. Il server locale registra il tipo `font/woff2`.
- Numeri delle tabelle con `font-variant-numeric: tabular-nums`.

### Homepage (`#/`)

- La Panoramica passa a `#/panoramica`; nel menu "Panoramica" punta lì; il marchio nell'header porta a `#/`.
- Struttura:
  1. **Apertura**: stemma, "Diabolik CWL" (nome dal clan), frase "Un clan attivo, sempre in guerra.",
     pulsante "Entra nel tracker" → `#/panoramica`.
  2. **Blocco CWL e guerre** (senza titoletto): testo "Facciamo sempre la CWL e guerre di continuo."
     con tre dati: vittorie in guerra (`war_wins`), serie di vittorie (`war_win_streak`), lega CWL
     (`war_league`). Dati mancanti → il dato non viene mostrato.
  3. **Giochi del Clan e Capitale**: testo "Completiamo sempre i Giochi del Clan e ogni weekend
     attacchiamo la capitale." più la lega della capitale (`capital_league`). Nessun dato di bottino.
  4. Piede come le altre pagine (Privacy, disclaimer Supercell).
- Dati dalla stessa API `overview` già pubblicata (nessun dato nuovo, nessun nome di giocatore).
- Nella homepage il selettore del periodo (7/30/90 giorni) è nascosto.

### Animazioni

Tutte disattivate con `prefers-reduced-motion: reduce` (contenuti visibili subito, senza movimento).

- **Ingresso pagina**: a ogni cambio di rotta il contenuto entra con dissolvenza + spostamento di
  8 px (≈240 ms); card e riquadri entrano a scalare (40 ms l'uno, massimo 8).
- **Comparsa allo scorrimento**: gli elementi sotto la piega (card, sezioni della homepage)
  compaiono quando entrano nello schermo (IntersectionObserver, una sola volta).
- **Contatori**: i numeri dei riquadri e della homepage salgono da 0 al valore (≈700 ms) quando
  diventano visibili; il valore finale formattato è sempre quello originale.
- **Componenti**: card/riquadri si sollevano leggermente al passaggio del mouse; pulsanti con lieve
  pressione al clic; le barre dell'indice CWL e di attività si riempiono da 0; l'indicatore della
  scheda attiva scorre sotto le schede; menu a tendina come oggi.
- **Header dinamico**: allo scorrimento l'header diventa più compatto e prende un'ombra.

### Verifica

- Test Python esistenti verdi + nuovi: l'export copia `inter.woff2` e la licenza; il server locale
  serve `inter.woff2` come `font/woff2`; nessun URL di terze parti nel sito esportato.
- Anteprima locale nel browser: tutte le pagine in tema chiaro e scuro, pulsante del tema,
  homepage, animazioni, "riduci animazioni" attivo; controllo del contrasto dei colori principali.
- Push solo dopo l'OK dell'utente sull'anteprima.

## Decisioni mie (da confermare leggendo)

1. Pulsante del tema a tre stati, con "Automatico" come predefinito.
2. La Panoramica si sposta a `#/panoramica`: chi aveva salvato `#/` ora vede la homepage.
3. Colori dei ruoli CWL e degli stati non rossi, per non confonderli con l'accento cremisi.
4. Testi esatti della homepage come sopra (modificabili in anteprima).

## Lasciato al builder

Valori di dettaglio dei toni secondari e delle ombre, curve e durate esatte delle animazioni entro
i limiti sopra, icone del pulsante del tema, organizzazione interna del codice JS/CSS.
