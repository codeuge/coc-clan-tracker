"""Esporta l'interfaccia come sito statico (per GitHub Pages): HTML/JS/CSS + un file JSON per ogni vista.

Lo stemma del clan viene copiato nel sito, così il browser di chi visita non contatta server di terzi.
"""

import json
import os
import re
import shutil
import urllib.request
from datetime import datetime, timedelta, timezone

from . import queries
from .api import normalize_tag
from .privacy import KEEP_DAYS

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
DAYS = (7, 30, 90)
BADGE_PATH = "static/badge.png"


def safe_name(value):
    """Nome di file sicuro: stessa regola di safeName() in app.js."""
    return re.sub(r"[^A-Za-z0-9_-]", "_", value)


def _last_sunday(year, month):
    d = datetime(year, month + 1, 1, tzinfo=timezone.utc) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() + 1) % 7)


def rome_offset_minutes(now=None):
    """Fuso di Roma in minuti (+60, +120 con l'ora legale UE: ultima domenica di marzo e ottobre, 01:00 UTC).
    Calcolato a mano: su Windows zoneinfo non ha i dati dei fusi senza pacchetti esterni."""
    now = now or datetime.now(timezone.utc)
    start = _last_sunday(now.year, 3).replace(hour=1)
    end = _last_sunday(now.year, 10).replace(hour=1)
    return 120 if start <= now < end else 60


def _fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "coc-clan-tracker"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def export_site(db, clan_tag, out_dir, fetch=_fetch, contact="", keep_days=KEEP_DAYS, official=None):
    """Scrive il sito in out_dir (le cartelle data/ e static/ vengono ricreate). Restituisce {'files', 'tz'}."""
    clan_tag = normalize_tag(clan_tag)
    tz = rome_offset_minutes()
    for sub in ("data", "static"):
        shutil.rmtree(os.path.join(out_dir, sub), ignore_errors=True)
    os.makedirs(os.path.join(out_dir, "static"))
    written = []

    def write(rel, payload):
        path = os.path.join(out_dir, "data", *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
        written.append(rel)

    # interfaccia
    for name in os.listdir(STATIC_DIR):
        if name == "index.html":
            continue
        shutil.copyfile(os.path.join(STATIC_DIR, name), os.path.join(out_dir, "static", name))
    with open(os.path.join(STATIC_DIR, "index.html"), encoding="utf-8") as f:
        html = f.read().replace('<html lang="it">', '<html lang="it" data-static>', 1)
    with open(os.path.join(out_dir, "robots.txt"), "w", encoding="utf-8") as f:
        f.write("User-agent: *\nDisallow: /\n")
    open(os.path.join(out_dir, ".nojekyll"), "w").close()

    # stemma: copia locale o niente
    badge = None
    last = db.execute("SELECT badge_url FROM clan_snapshots WHERE clan_tag = ? ORDER BY taken_at DESC LIMIT 1",
                      (clan_tag,)).fetchone()
    if last and last["badge_url"]:
        try:
            data = fetch(last["badge_url"])
            with open(os.path.join(out_dir, BADGE_PATH), "wb") as f:
                f.write(data)
            badge = BADGE_PATH
        except Exception:
            badge = None
    if badge:  # favicon = stemma del clan (copia locale, nessuna richiesta esterna)
        html = html.replace("</title>", f'</title>\n<link rel="icon" type="image/png" href="{badge}">', 1)
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(html)

    # dati
    for days in DAYS:
        o = queries.overview(db, clan_tag, days, tz)
        if o is None:
            continue
        o["clan"]["badge_url"] = badge
        write(f"overview-{days}.json", o)
        write(f"members-{days}.json", queries.members(db, clan_tag, days, 10, tz))
        write(f"stats-{days}.json", queries.attack_stats(db, clan_tag, days, tz))
        write(f"events-{days}.json", queries.events(db, clan_tag, days))
        for (tag,) in db.execute("SELECT tag FROM members WHERE clan_tag = ?", (clan_tag,)).fetchall():
            m = queries.member(db, clan_tag, tag, days, tz)
            if m is not None:
                write(f"member/{safe_name(tag)}-{days}.json", m)
    wars = queries.wars(db, clan_tag)
    write("wars.json", wars)
    for w in wars["wars"]:
        write(f"war/{safe_name(w['war_key'])}.json", queries.war(db, w["war_key"]))
    raids = queries.raids(db, clan_tag)
    write("raids.json", raids)
    for s in raids["seasons"]:
        write(f"raids/{safe_name(s['start_time'])}.json", queries.raids(db, clan_tag, s["start_time"]))
    write("roster.json", official or {"roster": {}, "published_at": None})
    write("site.json", {"contact": contact, "keep_days": keep_days, "tz": tz,
                        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")})
    return {"files": len(written), "tz": tz}
