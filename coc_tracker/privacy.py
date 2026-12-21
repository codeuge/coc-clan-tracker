"""Conservazione limitata ed esclusione dei giocatori (GDPR: minimizzazione e diritto di opposizione)."""

import os
from datetime import datetime, timedelta, timezone

from .api import normalize_tag

KEEP_DAYS = 90


def load_excluded(path):
    """Tag da escludere, uno per riga. I tag iniziano con '#', quindi un commento è '#' seguito
    da uno spazio (riga intera) oppure ' #' dopo il tag."""
    if not path or not os.path.isfile(path):
        return set()
    tags = set()
    with open(path, encoding="utf-8") as f:
        for line in f:
            value = line.split(" #", 1)[0].strip()
            if value and value != "#" and not value.startswith("# "):
                tags.add(normalize_tag(value))
    return tags


def purge(db, clan_tag, keep_days=KEEP_DAYS, excluded=()):
    """Cancella i dati più vecchi di keep_days e ogni traccia dei giocatori esclusi."""
    clan_tag = normalize_tag(clan_tag)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=keep_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    x = db.execute
    with db:
        # snapshot
        x("""DELETE FROM member_snapshots WHERE snapshot_id IN
             (SELECT id FROM clan_snapshots WHERE clan_tag = ? AND taken_at < ?)""", (clan_tag, cutoff))
        x("DELETE FROM clan_snapshots WHERE clan_tag = ? AND taken_at < ?", (clan_tag, cutoff))
        # movimenti
        x("DELETE FROM events WHERE clan_tag = ? AND ts < ?", (clan_tag, cutoff))
        # guerre: si guarda la fine (o l'inizio, se manca)
        old_wars = "SELECT war_key FROM wars WHERE clan_tag = ? AND COALESCE(end_time, start_time, preparation_start) < ?"
        for table in ("war_attacks", "war_members", "war_opponents"):
            x(f"DELETE FROM {table} WHERE war_key IN ({old_wars})", (clan_tag, cutoff))
        x("DELETE FROM wars WHERE clan_tag = ? AND COALESCE(end_time, start_time, preparation_start) < ?",
          (clan_tag, cutoff))
        # raid
        old_raids = "clan_tag = ? AND COALESCE(end_time, start_time) < ?"
        x(f"""DELETE FROM raid_members WHERE clan_tag = ? AND start_time IN
              (SELECT start_time FROM raid_seasons WHERE {old_raids})""", (clan_tag, clan_tag, cutoff))
        x(f"DELETE FROM raid_seasons WHERE {old_raids}", (clan_tag, cutoff))
        # ex membri non più visti nel periodo
        gone = [r[0] for r in x("SELECT tag FROM members WHERE clan_tag = ? AND in_clan = 0 AND last_seen < ?",
                                (clan_tag, cutoff))]
        # giocatori esclusi
        for tag in set(gone) | {normalize_tag(t) for t in excluded}:
            _erase_player(db, clan_tag, tag)


def _erase_player(db, clan_tag, tag):
    x = db.execute
    x("DELETE FROM members WHERE clan_tag = ? AND tag = ?", (clan_tag, tag))
    x("""DELETE FROM member_snapshots WHERE tag = ? AND snapshot_id IN
         (SELECT id FROM clan_snapshots WHERE clan_tag = ?)""", (tag, clan_tag))
    x("DELETE FROM events WHERE clan_tag = ? AND tag = ?", (clan_tag, tag))
    ours = "SELECT war_key FROM wars WHERE clan_tag = ?"
    x(f"DELETE FROM war_members WHERE tag = ? AND war_key IN ({ours})", (tag, clan_tag))
    x(f"DELETE FROM war_attacks WHERE attacker_tag = ? AND war_key IN ({ours})", (tag, clan_tag))
    x(f"UPDATE war_attacks SET defender_tag = NULL WHERE defender_tag = ? AND war_key IN ({ours})", (tag, clan_tag))
    x("DELETE FROM raid_members WHERE clan_tag = ? AND tag = ?", (clan_tag, tag))
