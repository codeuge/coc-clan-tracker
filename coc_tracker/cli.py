"""Riga di comando: python -m coc_tracker <comando>."""

import argparse
import os
import sys
import time
from datetime import datetime

from . import db as dbmod
from .api import DEFAULT_BASE_URL, ApiError, CocClient, normalize_tag
from .report import write_report
from .tracker import take_snapshot

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_dotenv(path):
    """Legge un file .env semplice (CHIAVE=valore) senza sovrascrivere le variabili già impostate."""
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            value = value.strip().strip('"').strip("'")
            os.environ.setdefault(key.strip(), value)


def _client():
    token = os.environ.get("COC_API_TOKEN")
    if not token:
        sys.exit("Manca COC_API_TOKEN: mettilo nel file .env (vedi .env.example).")
    return CocClient(token, os.environ.get("COC_API_BASE") or DEFAULT_BASE_URL)


def _explain(e):
    if e.status == 403 and "invalidIp" in (e.reason or ""):
        return (f"{e}\n-> La chiave non è abilitata per l'IP da cui stai chiamando. "
                "Crea una chiave con il tuo IP pubblico attuale su developer.clashofclans.com.")
    if e.status == 403:
        return f"{e}\n-> Token non valido o scaduto."
    if e.status == 404:
        return f"{e}\n-> Clan non trovato: controlla il tag."
    if e.status == 503:
        return f"{e}\n-> API in manutenzione, riprova più tardi."
    return str(e)


def _print_summary(s):
    stamp = datetime.now().strftime("%H:%M:%S")
    print(f"[{stamp}] {s['clan']}: {s['members']} membri, guerra={s['war'] or '-'}, "
          f"CWL salvate={s['cwl_wars']}, stagioni raid={s['raid_seasons']}")
    labels = {"join": "+ entrato", "leave": "- uscito", "role_change": "* ruolo", "name_change": "* nome"}
    for kind, tag, name, detail in s["events"]:
        extra = f" ({detail.replace('→', '->')})" if detail else ""
        print(f"    {labels.get(kind, kind)}: {name} {tag}{extra}")
    for w in s["warnings"]:
        print(f"    ! {w}")


def cmd_check(args):
    client = _client()
    clan = client.clan(args.clan)
    print(f"OK: {clan['name']} {clan['tag']} - livello {clan['clanLevel']}, {clan['members']} membri, "
          f"registro guerre {'pubblico' if clan.get('isWarLogPublic') else 'PRIVATO'}")


def cmd_snapshot(args):
    conn = dbmod.connect(args.db)
    _print_summary(take_snapshot(_client(), conn, args.clan))
    if args.report:
        write_report(conn, args.clan, args.report, days=args.days)
        print(f"Report aggiornato: {os.path.abspath(args.report)}")


def cmd_watch(args):
    client = _client()
    conn = dbmod.connect(args.db)
    print(f"Tracciamento di {args.clan} ogni {args.interval} minuti (Ctrl+C per fermare).")
    while True:
        try:
            _print_summary(take_snapshot(client, conn, args.clan))
            if args.report:
                write_report(conn, args.clan, args.report, days=args.days)
        except ApiError as e:
            print(f"Errore API: {_explain(e)}")
        except OSError as e:
            print(f"Errore di rete: {e}")
        try:
            time.sleep(args.interval * 60)
        except KeyboardInterrupt:
            print("Fermato.")
            return


def cmd_report(args):
    conn = dbmod.connect(args.db)
    path = write_report(conn, args.clan, args.out, days=args.days, wars_n=args.wars)
    print(f"Report scritto in {os.path.abspath(path)}")


def cmd_purge(args):
    from .privacy import load_excluded, purge
    conn = dbmod.connect(args.db)
    excluded = load_excluded(args.excluded)
    purge(conn, args.clan, keep_days=args.keep_days, excluded=excluded)
    conn.execute("VACUUM")  # i dati cancellati non restano nel file
    print(f"Pulizia fatta: tenuti gli ultimi {args.keep_days} giorni, {len(excluded)} giocatori esclusi.")


def cmd_export(args):
    from .privacy import load_excluded
    from .roster import official_payload
    from .static_site import export_site
    conn = dbmod.connect(args.db)
    official = official_payload(args.roster, load_excluded(args.excluded), args.keep_days)
    r = export_site(conn, args.clan, args.out, contact=args.contact or "", keep_days=args.keep_days,
                    official=official)
    print(f"Sito statico in {os.path.abspath(args.out)} ({r['files']} file di dati)")


def cmd_roster(args):
    from .roster import decode_roster, save_official
    if args.action == "clear":
        if os.path.exists(args.file):
            os.remove(args.file)
        print("Roster ufficiale rimosso.")
        return
    roster = decode_roster(args.text or "")
    if not roster:
        sys.exit("Link o codice del roster non valido.")
    save_official(args.file, roster)
    n = {k: sum(1 for v in roster.values() if v == k) for k in ("t", "s", "c")}
    print(f"Roster ufficiale salvato: {n['t']} titolari, {n['s']} sostituti, {n['c']} convocati.")


def cmd_serve(args):
    from .web import serve
    factory = _client if os.environ.get("COC_API_TOKEN") else None
    serve(args.db, args.clan, host=args.host, port=args.port, open_browser=args.open, client_factory=factory,
          roster_path=args.roster, excluded_path=args.excluded)


def build_parser():
    p = argparse.ArgumentParser(prog="coc_tracker", description="Tracker per un clan di Clash of Clans")
    p.add_argument("--clan", default=os.environ.get("COC_CLAN_TAG"), help="Tag del clan (default: COC_CLAN_TAG)")
    p.add_argument("--db", default=os.environ.get("COC_DB_PATH") or os.path.join(PROJECT_ROOT, "data", "coc_tracker.db"),
                   help="Percorso del database SQLite")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("check", help="Verifica token e tag del clan").set_defaults(func=cmd_check)

    s = sub.add_parser("snapshot", help="Raccoglie i dati una volta")
    s.add_argument("--report", metavar="FILE", help="Rigenera anche il report HTML")
    s.add_argument("--days", type=int, default=30)
    s.set_defaults(func=cmd_snapshot)

    w = sub.add_parser("watch", help="Raccoglie i dati a intervalli regolari")
    w.add_argument("--interval", type=float, default=15, help="Minuti tra uno snapshot e l'altro (default 15)")
    w.add_argument("--report", metavar="FILE", help="Rigenera il report HTML dopo ogni snapshot")
    w.add_argument("--days", type=int, default=30)
    w.set_defaults(func=cmd_watch)

    r = sub.add_parser("report", help="Genera il report HTML dallo storico")
    r.add_argument("--out", default=os.path.join(PROJECT_ROOT, "report.html"))
    r.add_argument("--days", type=int, default=30, help="Finestra per donazioni e movimenti (default 30)")
    r.add_argument("--wars", type=int, default=10, help="Quante guerre concluse considerare (default 10)")
    r.set_defaults(func=cmd_report)

    g = sub.add_parser("purge", help="Cancella i dati vecchi e i giocatori esclusi (GDPR)")
    g.add_argument("--keep-days", type=int, default=90, help="Giorni da conservare (default 90)")
    g.add_argument("--excluded", default=os.path.join(PROJECT_ROOT, "excluded.txt"),
                   help="File con i tag da escludere, uno per riga (default excluded.txt)")
    g.set_defaults(func=cmd_purge)

    e = sub.add_parser("export", help="Genera il sito statico (per GitHub Pages)")
    e.add_argument("--out", default=os.path.join(PROJECT_ROOT, "site"))
    e.add_argument("--contact", default=os.environ.get("COC_PRIVACY_CONTACT"),
                   help="Contatto per le richieste privacy (default COC_PRIVACY_CONTACT)")
    e.add_argument("--keep-days", type=int, default=90, help="Giorni di conservazione indicati nell'informativa")
    e.add_argument("--roster", default=os.path.join(PROJECT_ROOT, "cwl_roster.json"),
                   help="File del roster CWL ufficiale (default cwl_roster.json)")
    e.add_argument("--excluded", default=os.path.join(PROJECT_ROOT, "excluded.txt"),
                   help="Tag esclusi da non mostrare (default excluded.txt)")
    e.set_defaults(func=cmd_export)

    o = sub.add_parser("roster", help="Imposta o toglie il roster CWL ufficiale (cwl_roster.json)")
    o.add_argument("action", choices=["set", "clear"])
    o.add_argument("text", nargs="?", help="Link di \"Copia link\" o codice del roster (per set)")
    o.add_argument("--file", default=os.path.join(PROJECT_ROOT, "cwl_roster.json"))
    o.set_defaults(func=cmd_roster)

    v = sub.add_parser("serve", help="Avvia l'interfaccia web")
    v.add_argument("--host", default="127.0.0.1",
                   help="127.0.0.1 = solo questo PC (default); 0.0.0.0 = anche dalla rete locale")
    v.add_argument("--port", type=int, default=8787)
    v.add_argument("--open", action="store_true", help="Apre il browser all'avvio")
    v.add_argument("--roster", default=os.path.join(PROJECT_ROOT, "cwl_roster.json"),
                   help="File del roster CWL ufficiale (default cwl_roster.json)")
    v.add_argument("--excluded", default=os.path.join(PROJECT_ROOT, "excluded.txt"),
                   help="Tag esclusi da non mostrare (default excluded.txt)")
    v.set_defaults(func=cmd_serve)
    return p


def main(argv=None):
    load_dotenv(os.path.join(os.getcwd(), ".env"))
    load_dotenv(os.path.join(PROJECT_ROOT, ".env"))
    args = build_parser().parse_args(argv)
    if args.command == "roster":  # non usa il clan né l'API
        return args.func(args)
    if not args.clan:
        sys.exit("Manca il tag del clan: usa --clan o imposta COC_CLAN_TAG nel file .env.")
    args.clan = normalize_tag(args.clan)
    try:
        args.func(args)
    except ApiError as e:
        sys.exit(f"Errore API: {_explain(e)}")
    except RuntimeError as e:
        sys.exit(str(e))
