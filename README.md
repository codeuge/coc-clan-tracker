# CoC Clan Tracker

Tiene uno storico del tuo clan di Clash of Clans usando l'API ufficiale e genera un report HTML.
Solo Python 3.10+ e la libreria standard: non c'è niente da installare.

## Cosa traccia

L'API restituisce solo lo stato attuale. Il tracker salva uno snapshot periodico in SQLite
e ricostruisce lo storico:

- **Membri:** entrate, uscite, rientri, cambi di ruolo e di nome.
- **Donazioni:** il valore della stagione e il totale degli ultimi N giorni,
  calcolato anche a cavallo dei reset di stagione.
- **Ultima attività** stimata: donazioni, truppe ricevute, trofei in salita, livello,
  trofei della base del costruttore. Evidenzia chi è fermo da 7 giorni o più.
- **Guerre normali e CWL:** ogni attacco con stelle e distruzione, attacchi usati e mancati
  per giocatore, esito. Durante una guerra mostra chi deve ancora attaccare.
- **Raid della Capitale:** attacchi e oro saccheggiato per membro.

## Configurazione

1. Vai su <https://developer.clashofclans.com>, accedi e crea una chiave
   (*My Account → Create New Key*). Come IP inserisci il tuo **IP pubblico**
   (lo vedi per esempio su <https://api.ipify.org>).
2. Copia `.env.example` in `.env` e inserisci `COC_API_TOKEN` e `COC_CLAN_TAG`.
3. Verifica:

   ```
   python -m coc_tracker check
   ```

> La chiave funziona solo dall'IP che hai indicato. Se l'IP di casa cambia, crea una nuova chiave
> oppure usa il proxy di RoyaleAPI (vedi `.env.example`).

## Uso

```
python -m coc_tracker snapshot                 # raccoglie i dati una volta
python -m coc_tracker snapshot --report report.html
python -m coc_tracker watch --interval 15 --report report.html   # continua finché non premi Ctrl+C
python -m coc_tracker report --days 30 --wars 10                  # genera report.html dallo storico
```

Ogni comando accetta `--clan` e `--db` per sovrascrivere i valori del `.env`.

### Interfaccia web

```
python -m coc_tracker serve --open          # oppure doppio clic su web.bat
```

Apre <http://localhost:8787> con:

- **Panoramica:** stato del clan, guerra in corso con chi deve ancora attaccare,
  truppe donate al giorno, andamento di membri e punti.
- **Membri:** tabella ordinabile con ricerca e filtro "solo inattivi".
  Ogni giocatore ha una scheda con grafici, guerre, raid e movimenti.
  Ogni membro ha un livello di attività sulle ultime 48 ore (inattivo, a rischio, attivo,
  molto attivo) e un punteggio di stagione da 1 a 10.
- **Statistiche attacchi:** stelle, distruzione media, % di 3 stelle contro TH uguale, superiore
  o inferiore, attacchi mancati e un indice CWL da 1 a 10 per scegliere chi schierare in Lega.
- **CWL:** scheda **Ufficiale** con il roster scelto dai capi (vedi sotto) e scheda **Crea un roster**,
  con le sotto-schede **Selezione** per assegnare titolari, sostituti e convocati (con indice CWL e
  attacchi) e **Roster** con i selezionati, l'indice medio e i municipi. Le scelte restano salvate solo nel browser;
  "Copia link" crea un indirizzo per condividere il roster.
- **Guerre:** elenco delle guerre normali e CWL, con il dettaglio attacco per attacco.
- **Raid:** weekend della Capitale, oro per giocatore e chi non ha attaccato.
- **Movimenti:** entrate, uscite, cambi di ruolo e di nome.

Il periodo (7/30/90 giorni) in alto vale per tutte le pagine. All'apertura della pagina e con il
pulsante **Aggiorna** il sito scarica subito i dati dall'API di Clash of Clans (serve `COC_API_TOKEN`
nel file `.env`) e li salva: sono la base dello storico e del livello di attività.
Il server ascolta solo su questo PC. Con `--host 0.0.0.0` diventa raggiungibile anche dagli
altri dispositivi della rete di casa, come il telefono, all'indirizzo `http://<IP-del-PC>:8787`.

### Sito statico (per GitHub Pages)

```
python -m coc_tracker purge                  # cancella i dati più vecchi di 90 giorni e i tag in excluded.txt
python -m coc_tracker export --contact "email o nick per la privacy"   # scrive il sito in site/
python -m http.server 8790 -d site           # anteprima su http://localhost:8790
```

`export` genera la stessa interfaccia, ma senza server: i dati sono file JSON in `site/data/`
e il pulsante Aggiorna sparisce. Per il GDPR il sito non usa cookie né servizi di terze parti
(lo stemma del clan viene copiato nel sito), chiede ai motori di ricerca di non indicizzarlo e ha
una pagina **Privacy**. `purge` limita la conservazione a 90 giorni e cancella del tutto i
giocatori elencati in `excluded.txt` (un tag per riga, per chi chiede di essere escluso):
eseguilo dopo ogni snapshot e prima di `export`.

### Online 24/7 con GitHub Pages

Il workflow `.github/workflows/update.yml` ogni 30 minuti fa uno snapshot, esegue `purge` ed
`export` e pubblica il sito su GitHub Pages. Lo storico SQLite è salvato **cifrato** (AES-256) nel
ramo `data`, che viene sovrascritto a ogni giro (niente cronologia che si accumula): il repository
è pubblico, ma il database grezzo non è leggibile senza la chiave. Configurazione, una volta sola:

1. Su <https://developer.clashofclans.com> crea una chiave per l'IP **45.79.218.79**
   (il proxy di RoyaleAPI: GitHub Actions cambia IP a ogni giro).
2. Nel repository, *Settings → Secrets and variables → Actions*:
   - secret `COC_API_TOKEN` (la chiave), `COC_CLAN_TAG` (il tag del clan) e `COC_DB_KEY`
     (una chiave casuale per cifrare lo storico: tienine una copia nel file `.env` come `COC_DB_KEY=`);
   - variabile facoltativa `PRIVACY_CONTACT` (email o nick mostrato nella pagina Privacy).
3. *Settings → Pages → Source*: **GitHub Actions**.
4. *Actions → Aggiorna sito → Run workflow* per il primo giro.

Il sito sarà su `https://<utente>.github.io/<repository>/` (o sul tuo dominio, vedi sotto). Per scaricare e aprire lo storico in locale
(Git Bash; `COC_DB_KEY` deve essere impostata):

```
git fetch origin data && git show FETCH_HEAD:coc_tracker.db.enc > storico.enc
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -pass env:COC_DB_KEY -in storico.enc -out data/coc_tracker.db
```

GitHub può ritardare di qualche minuto le esecuzioni programmate. Per escludere un giocatore
aggiungi il suo tag a `excluded.txt`.

#### Dominio personalizzato (facoltativo)

1. *Settings → Pages → Custom domain*: scrivi il dominio (es. `esempio.it`) e salva. Il sito è
   pubblicato da GitHub Actions, quindi non serve un file `CNAME` nel repository.
2. Nel pannello DNS del registrar, cancella i record `A`/`AAAA` di parcheggio del dominio principale
   (`@`) e aggiungi:

   | Tipo | Nome | Valore |
   |---|---|---|
   | A | `@` | `185.199.108.153`, `185.199.109.153`, `185.199.110.153`, `185.199.111.153` (quattro record) |
   | AAAA | `@` | `2606:50c0:8000::153`, `2606:50c0:8001::153`, `2606:50c0:8002::153`, `2606:50c0:8003::153` |
   | CNAME | `www` | `<utente>.github.io` |

3. Consigliato: verifica il dominio nel tuo profilo GitHub (*Settings → Pages → Add a domain*,
   record `TXT` `_github-pages-challenge-<utente>`), così nessun altro può usarlo su GitHub Pages.
4. Quando il controllo DNS in *Settings → Pages* è verde e il certificato è pronto, attiva
   **Enforce HTTPS**.

### Esecuzione automatica su Windows (facoltativa)

Non serve per usare il sito. Il task "CoC Clan Tracker" è disattivato: riattivalo con
`schtasks /Change /TN "CoC Clan Tracker" /ENABLE` se vuoi uno storico continuo anche a sito chiuso.

Invece di lasciare aperto `watch`, puoi pianificare `run_snapshot.pyw` con `pythonw.exe`,
che non apre finestre e scrive il log in `data\snapshot.log`. Per esempio ogni 15 minuti:

```
schtasks /Create /TN "CoC Clan Tracker" /SC MINUTE /MO 15 /TR "\"<percorso>\pythonw.exe\" \"%CD%\run_snapshot.pyw\""
```

`snapshot.bat` fa la stessa cosa, ma apre una finestra del terminale a ogni esecuzione.

Lo storico si costruisce da quando parte il primo snapshot: le donazioni degli ultimi 30 giorni
e "ultima attività" diventano significative dopo qualche giorno. Durante una guerra, uno snapshot
almeno ogni ora assicura di registrare tutti gli attacchi prima che la guerra successiva la sostituisca.

## Test

```
python -m unittest discover -s tests -t .
```

### Roster CWL ufficiale

Il roster che tutti vedono nella scheda **Ufficiale** è il file `cwl_roster.json` del repository:
non serve un server né una password, lo aggiorna chi gestisce il repository.

1. Un capo prepara il roster in **Crea un roster** e manda il link di "Copia link" (sotto-scheda Roster).
2. Chi gestisce il sito lo salva e lo invia su GitHub:

   ```
   python -m coc_tracker roster set "<link o codice>"
   git add cwl_roster.json && git commit -m "Roster CWL" && git push
   ```

   Il workflow ripubblica il sito in un paio di minuti. `python -m coc_tracker roster clear` lo toglie.

Il file contiene solo tag di giocatori; i tag in `excluded.txt` non vengono mai mostrati e il roster
sparisce dal sito 90 giorni dopo la pubblicazione. Se un giocatore chiede l'esclusione, aggiungilo a
`excluded.txt`: verrà tolto anche dal roster ufficiale al prossimo aggiornamento.

## Struttura

| File | Ruolo |
|---|---|
| `coc_tracker/api.py` | Client HTTP per l'API |
| `coc_tracker/db.py` | Schema SQLite |
| `coc_tracker/tracker.py` | Snapshot: clan, membri, guerre, CWL, raid |
| `coc_tracker/report.py` | Statistiche di base e report HTML |
| `coc_tracker/queries.py` | Dati per l'interfaccia web, livelli di attività, indice CWL |
| `coc_tracker/web.py` | Server web: API JSON e file statici |
| `coc_tracker/static_site.py` | Esportazione del sito statico |
| `coc_tracker/privacy.py` | Conservazione limitata ed esclusione dei giocatori |
| `coc_tracker/roster.py` | Roster CWL ufficiale (`cwl_roster.json`) |
| `coc_tracker/web/` | Interfaccia web (HTML, CSS, JavaScript) |
| `coc_tracker/cli.py` | Comandi da riga di comando |
| `tests/` | Test |

Schema del database, API JSON del server e regole di calcolo delle statistiche sono descritti in
[docs/ARCHITETTURA.md](docs/ARCHITETTURA.md).
