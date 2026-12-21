"""Roster CWL ufficiale: un file nel repository (cwl_roster.json) che il sito mostra a tutti.

Il codice è lo stesso del link "Copia link" della pagina Roster: t:#A,#B|s:#C|c:#D.
"""
import json
import os
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote

from .api import normalize_tag
from .privacy import KEEP_DAYS

KINDS = ("t", "s", "c")
_FMT = "%Y-%m-%dT%H:%M:%SZ"


def _empty():
    return {"roster": {}, "published_at": None}


def decode_roster(text):
    """Link completo (…#/cwl/roster/<codice>) o solo il codice -> {tag: 't'|'s'|'c'}."""
    text = (text or "").strip().strip("\"'").strip()
    if "/cwl/roster/" in text:
        text = text.rsplit("/cwl/roster/", 1)[1]
    text = unquote(text)
    roster = {}
    for part in text.split("|"):
        kind, _, tags = part.partition(":")
        kind = kind.strip()
        if kind not in KINDS:
            continue
        for tag in tags.split(","):
            if tag.strip():
                roster[normalize_tag(tag)] = kind
    return roster


def save_official(path, roster, now=None):
    now = now or datetime.now(timezone.utc)
    data = {"roster": dict(sorted(roster.items())), "published_at": now.strftime(_FMT)}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return data


def official_payload(path, excluded=frozenset(), keep_days=KEEP_DAYS, now=None):
    """Il roster da mostrare: senza esclusi, vuoto se manca, è illeggibile o è più vecchio di keep_days."""
    if not path or not os.path.isfile(path):
        return _empty()
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        published = datetime.strptime(data["published_at"], _FMT).replace(tzinfo=timezone.utc)
        raw = data["roster"]
        if not isinstance(raw, dict):
            return _empty()
    except (OSError, ValueError, KeyError, TypeError):
        return _empty()
    now = now or datetime.now(timezone.utc)
    if now - published > timedelta(days=keep_days):
        return _empty()
    excluded = {normalize_tag(t) for t in excluded}
    roster = {}
    for tag, kind in raw.items():
        if isinstance(tag, str) and kind in KINDS and normalize_tag(tag) not in excluded:
            roster[normalize_tag(tag)] = kind
    return {"roster": roster, "published_at": data["published_at"]}
