"""Server web locale: API JSON sullo storico + interfaccia statica (solo libreria standard)."""

import json
import mimetypes
import os
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

from . import db as dbmod
from . import queries
from .api import ApiError
from .privacy import KEEP_DAYS, load_excluded
from .roster import official_payload
from .tracker import take_snapshot

mimetypes.add_type("font/woff2", ".woff2")  # Windows non lo conosce sempre
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")


def _int(q, name, default, lo, hi):
    try:
        return max(lo, min(hi, int(q.get(name, [default])[0])))
    except (TypeError, ValueError):
        return default


def make_handler(db_path, clan_tag, client_factory=None, roster_path=None, excluded_path=None):
    """client_factory: funzione che crea il client dell'API di Clash of Clans (per "Aggiorna")."""
    snapshot_lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        server_version = "CocClanTracker"

        def log_message(self, fmt, *args):  # niente log per ogni richiesta
            pass

        def _send(self, status, body, content_type):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status, payload):
            self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8")

        def do_GET(self):
            url = urlsplit(self.path)
            try:
                if url.path.startswith("/api/"):
                    self._api(url.path[len("/api/"):], parse_qs(url.query))
                else:
                    self._static(url.path)
            except Exception as e:  # l'interfaccia mostra l'errore invece di bloccarsi
                traceback.print_exc()
                self._json(500, {"error": str(e)})

        def do_POST(self):
            url = urlsplit(self.path)
            if url.path != "/api/refresh":
                return self._json(404, {"error": "endpoint sconosciuto"})
            # Header personalizzato: un sito esterno non può inviarlo senza un preflight CORS,
            # che questo server non concede. Così solo l'interfaccia può avviare uno snapshot.
            if self.headers.get("X-Coc-Tracker") != "1":
                return self._json(403, {"error": "richiesta non consentita"})
            if client_factory is None:
                return self._json(503, {"error": "Aggiornamento non disponibile: manca la chiave API."})
            try:
                with snapshot_lock:  # due click ravvicinati non fanno due snapshot in parallelo
                    conn = dbmod.connect(db_path)
                    try:
                        summary = take_snapshot(client_factory(), conn, clan_tag)
                    finally:
                        conn.close()
            except ApiError as e:
                return self._json(502, {"error": f"API di Clash of Clans: {e}"})
            except Exception as e:
                traceback.print_exc()
                return self._json(500, {"error": str(e)})
            self._json(200, {"ok": True, "members": summary["members"], "war": summary["war"],
                             "events": len(summary["events"]), "warnings": summary["warnings"]})

        def _static(self, path):
            name = "index.html" if path in ("/", "/index.html") else path.removeprefix("/static/")
            if name != os.path.basename(name) or name.startswith("."):
                return self._send(404, b"not found", "text/plain")
            full = os.path.join(STATIC_DIR, name)
            if not os.path.isfile(full):
                return self._send(404, b"not found", "text/plain")
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            with open(full, "rb") as f:
                self._send(200, f.read(), ctype)

        def _api(self, route, q):
            parts = [unquote(p) for p in route.split("/", 1)]
            name, arg = parts[0], (parts[1] if len(parts) > 1 else None)
            days = _int(q, "days", 30, 1, 365)
            tz = _int(q, "tz", 0, -14 * 60, 14 * 60)
            conn = dbmod.connect(db_path)
            try:
                if name == "overview":
                    result = queries.overview(conn, clan_tag, days, tz)
                elif name == "members":
                    result = queries.members(conn, clan_tag, days, _int(q, "wars", 10, 1, 100), tz)
                elif name == "stats":
                    result = queries.attack_stats(conn, clan_tag, days, tz)
                elif name == "member" and arg:
                    result = queries.member(conn, clan_tag, arg, days, tz)
                elif name == "wars":
                    result = queries.wars(conn, clan_tag)
                elif name == "war" and arg:
                    result = queries.war(conn, arg)
                elif name == "raids":
                    result = queries.raids(conn, clan_tag, q.get("start", [None])[0])
                elif name == "site":
                    result = {"contact": os.environ.get("COC_PRIVACY_CONTACT", ""), "keep_days": KEEP_DAYS}
                elif name == "roster":  # letto a ogni richiesta: le modifiche al file si vedono subito
                    result = official_payload(roster_path, load_excluded(excluded_path))
                elif name == "events":
                    result = queries.events(conn, clan_tag, days)
                else:
                    return self._json(404, {"error": "endpoint sconosciuto"})
            finally:
                conn.close()
            if result is None:
                msg = {"member": "Giocatore non trovato nello storico del clan.",
                       "war": "Guerra non trovata."}.get(name, "Nessun dato: esegui prima uno snapshot.")
                return self._json(404, {"error": msg})
            self._json(200, result)

    return Handler


def serve(db_path, clan_tag, host="127.0.0.1", port=8787, open_browser=False, client_factory=None,
          roster_path=None, excluded_path=None):
    httpd = ThreadingHTTPServer((host, port), make_handler(db_path, clan_tag, client_factory, roster_path, excluded_path))
    shown = "localhost" if host in ("127.0.0.1", "0.0.0.0") else host
    url = f"http://{shown}:{port}/"
    print(f"Interfaccia web su {url}  (Ctrl+C per fermare)")
    if host == "0.0.0.0":
        print("In ascolto su tutta la rete locale: dal telefono usa l'IP di questo PC.")
    if open_browser:
        import webbrowser
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("Fermato.")
    finally:
        httpd.server_close()
