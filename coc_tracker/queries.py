"""Interrogazioni per l'interfaccia web: restituiscono solo dict/list serializzabili in JSON."""

from datetime import datetime, timedelta, timezone

from .api import normalize_tag
from .report import _is_activity, build_report, donation_delta

# Livello di attività: finestra e soglie
ACTIVITY_HOURS = 48      # finestra di osservazione
ACTIVE_TROOPS = 100      # donate + ricevute per essere "attivo"
VERY_ACTIVE_TOP = 10     # i migliori N attivi entrano nelle fasce Top 1/3/5/10
# Peso di ogni voce nel punteggio (ogni voce è prima rapportata al migliore del clan)
SCORE_WEIGHTS = {"don": 0.50, "war": 0.20, "rec": 0.20, "loot": 0.10}
# Indice CWL: chi dovrebbe partecipare alla Lega delle guerre tra clan
CWL_WEIGHTS = {"reliability": 0.40, "efficacy": 0.30, "strength": 0.15, "activity": 0.15}


def cwl_index(members, levels):
    """Indice da 1 a 10 per ogni membro (stessa scala dell'indice di attività: 10 = il massimo).

    - reliability: attacchi usati / attacchi a disposizione (richiede guerre registrate)
    - efficacy:    percentuale di attacchi da 3 stelle (richiede almeno un attacco)
    - strength:    municipio, dal più basso (1) al più alto (10) del clan
    - activity:    punteggio di attività della stagione, rapportato al migliore
    I parametri senza dati non entrano nella media e i pesi rimanenti si riproporzionano.
    """
    ths = [m["town_hall"] for m in members if m.get("town_hall")]
    lo, hi = (min(ths), max(ths)) if ths else (0, 0)
    best_act = max((levels[m["tag"]]["score"] for m in members), default=0)
    out = {}
    for m in members:
        ratios = {
            "reliability": min(1, m["attacks"] / m["available"]) if m["available"] else None,
            "efficacy": m["s3"] / m["attacks"] if m["attacks"] else None,
            "strength": ((m["town_hall"] - lo) / (hi - lo) if hi > lo else 1) if m.get("town_hall") else None,
            "activity": levels[m["tag"]]["score"] / best_act if best_act else None,
        }
        used = [k for k, r in ratios.items() if r is not None]
        w = sum(CWL_WEIGHTS[k] for k in used)
        score = sum(CWL_WEIGHTS[k] * ratios[k] for k in used) / w if used else 0
        out[m["tag"]] = {
            "points": {k: (round(1 + 9 * r, 1) if r is not None else None) for k, r in ratios.items()},
            "total": round(1 + 9 * score, 1),
            "partial": ratios["reliability"] is None or ratios["efficacy"] is None,
            "weights": CWL_WEIGHTS,
        }
    ranked = sorted(out.values(), key=lambda v: -v["total"])
    for i, v in enumerate(ranked, 1):
        v["rank"] = i
    return out
LEVELS = ("very_active", "active", "at_risk", "inactive")


def _rows(cursor):
    return [dict(r) for r in cursor]


def _parse(ts):
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _since(days):
    return _iso(datetime.now(timezone.utc) - timedelta(days=days))


def _bucket_key(ts, hourly, tz_minutes):
    """Chiave del raggruppamento (ora o giorno) nel fuso del browser."""
    local = _parse(ts) + timedelta(minutes=tz_minutes)
    return local.strftime("%Y-%m-%dT%H:00") if hourly else local.strftime("%Y-%m-%d")


def _last_per_bucket(rows, fields, hourly, tz_minutes):
    """Serie temporale campionata: l'ultimo valore di ogni ora/giorno."""
    out = {}
    for r in rows:
        out[_bucket_key(r["taken_at"], hourly, tz_minutes)] = {
            "t": r["taken_at"], **{f: r[f] for f in fields}
        }
    return list(out.values())


def season_start(now=None):
    """Inizio della stagione di Clash in corso: ultimo lunedì del mese alle 05:00 UTC
    (è quando si azzerano i contatori delle truppe donate/ricevute)."""
    now = now or datetime.now(timezone.utc)

    def last_monday(year, month):
        nxt = datetime(year + (month == 12), month % 12 + 1, 1, 5, tzinfo=timezone.utc)
        d = nxt - timedelta(days=1)
        return d - timedelta(days=d.weekday())

    this = last_monday(now.year, now.month)
    if now >= this:
        return this
    return last_monday(now.year - (now.month == 1), (now.month - 2) % 12 + 1)


def activity_levels(db, clan_tag, tags, now_iso=None):
    """Livello di attività di ogni membro nelle ultime ACTIVITY_HOURS ore.

    - inactive: 0 truppe donate, 0 ricevute, 0 attacchi in guerra, 0 oro capitale
    - at_risk:  donate + ricevute tra 1 e ACTIVE_TROOPS-1, nessun attacco né oro
    - active:   donate + ricevute >= ACTIVE_TROOPS, oppure almeno un attacco in guerra o oro capitale
    - very_active: i VERY_ACTIVE_TOP con il punteggio di STAGIONE più alto, tra chi non è inattivo
      nelle ultime 48 ore. Punteggio: media pesata (SCORE_WEIGHTS) delle quattro voci della stagione
      (donate, ricevute, attacchi in guerra, oro capitale), ciascuna rapportata al migliore del clan.
      Le voci in cui nessuno ha fatto nulla sono escluse e i pesi rimanenti riproporzionati.
    L'oro capitale conta se il weekend raid è in corso o è finito da meno di ACTIVITY_HOURS ore.
    """
    now = _parse(now_iso) if now_iso else datetime.now(timezone.utc)
    since = _iso(now - timedelta(hours=ACTIVITY_HOURS))
    stats = {t: {"don": 0, "rec": 0, "war": 0, "loot": 0} for t in tags}

    # donazioni: serie dal primo snapshot della finestra, più l'ultimo precedente come base
    base = db.execute(
        "SELECT MAX(taken_at) FROM clan_snapshots WHERE clan_tag = ? AND taken_at < ?", (clan_tag, since)
    ).fetchone()[0] or since
    series = {}
    for r in db.execute(
        """SELECT ms.tag, ms.donations, ms.donations_received FROM member_snapshots ms
           JOIN clan_snapshots cs ON cs.id = ms.snapshot_id
           WHERE cs.clan_tag = ? AND cs.taken_at >= ? ORDER BY cs.taken_at""",
        (clan_tag, base),
    ):
        if r["tag"] in stats:
            series.setdefault(r["tag"], []).append(r)
    for tag, rows in series.items():
        stats[tag]["don"] = donation_delta([r["donations"] for r in rows])
        stats[tag]["rec"] = donation_delta([r["donations_received"] for r in rows])

    for r in db.execute(
        """SELECT a.attacker_tag AS tag, COUNT(*) AS n FROM war_attacks a
           JOIN wars w ON w.war_key = a.war_key
           WHERE w.clan_tag = ? AND a.first_seen >= ? GROUP BY a.attacker_tag""",
        (clan_tag, since),
    ):
        if r["tag"] in stats:
            stats[r["tag"]]["war"] = r["n"]

    for r in db.execute(
        """SELECT rm.tag, SUM(rm.loot) AS loot FROM raid_members rm
           JOIN raid_seasons rs ON rs.clan_tag = rm.clan_tag AND rs.start_time = rm.start_time
           WHERE rm.clan_tag = ? AND (rs.state = 'ongoing' OR rs.end_time >= ?) GROUP BY rm.tag""",
        (clan_tag, since),
    ):
        if r["tag"] in stats:
            stats[r["tag"]]["loot"] = r["loot"] or 0

    # livello nelle ultime 48 ore
    for v in stats.values():
        troops = v["don"] + v["rec"]
        if troops == 0 and v["war"] == 0 and v["loot"] == 0:
            v["level"] = "inactive"
        elif troops >= ACTIVE_TROOPS or v["war"] > 0 or v["loot"] > 0:
            v["level"] = "active"
        else:
            v["level"] = "at_risk"

    # stagione: contatori del gioco per le truppe, dati registrati per guerre e raid
    start = season_start(now)
    season = {t: {"don": 0, "rec": 0, "war": 0, "war_avail": 0, "loot": 0} for t in tags}
    latest = db.execute(
        "SELECT id FROM clan_snapshots WHERE clan_tag = ? ORDER BY taken_at DESC LIMIT 1", (clan_tag,)
    ).fetchone()
    if latest:
        for r in db.execute(
            "SELECT tag, donations, donations_received FROM member_snapshots WHERE snapshot_id = ?", (latest[0],)
        ):
            if r["tag"] in season:
                season[r["tag"]].update(don=r["donations"] or 0, rec=r["donations_received"] or 0)
    for r in db.execute(
        """SELECT a.attacker_tag AS tag, COUNT(*) AS n FROM war_attacks a
           JOIN wars w ON w.war_key = a.war_key
           WHERE w.clan_tag = ? AND COALESCE(w.start_time, w.preparation_start) >= ?
           GROUP BY a.attacker_tag""",
        (clan_tag, _iso(start)),
    ):
        if r["tag"] in season:
            season[r["tag"]]["war"] = r["n"]
    # attacchi a disposizione nella stagione (guerre in cui il membro era schierato)
    for r in db.execute(
        # guerre "partial" (prese dal registro): disponibili = attacchi visti, nessun mancato inventato
        """SELECT wm.tag, SUM(CASE WHEN w.partial THEN wm.attacks_used ELSE w.attacks_per_member END) AS n FROM war_members wm
           JOIN wars w ON w.war_key = wm.war_key
           WHERE w.clan_tag = ? AND COALESCE(w.start_time, w.preparation_start) >= ?
             AND w.state IN ('inWar', 'warEnded')
           GROUP BY wm.tag""",
        (clan_tag, _iso(start)),
    ):
        if r["tag"] in season:
            season[r["tag"]]["war_avail"] = r["n"] or 0
    for r in db.execute(
        "SELECT tag, SUM(loot) AS loot FROM raid_members WHERE clan_tag = ? AND start_time >= ? GROUP BY tag",
        (clan_tag, _iso(start)),
    ):
        if r["tag"] in season:
            season[r["tag"]]["loot"] = r["loot"] or 0

    # punteggio di stagione: media pesata, ogni voce rapportata al migliore del clan
    keys = ("don", "rec", "war", "loot")
    best = {k: max((v[k] for v in season.values()), default=0) for k in keys}
    used = [k for k in keys if best[k] > 0]
    total_w = sum(SCORE_WEIGHTS[k] for k in used)
    for tag, v in stats.items():
        sv = season[tag]
        v["season"] = sv
        v["season_start"] = _iso(start)
        v["score"] = round(sum(SCORE_WEIGHTS[k] * sv[k] / best[k] for k in used) / total_w, 4) if used else 0
        # indici da 1 a 10: 1 = niente, 10 = il migliore del clan (None se nessuno ha fatto nulla)
        v["points"] = {k: (round(1 + 9 * sv[k] / best[k], 1) if best[k] else None) for k in keys}
        v["points_total"] = round(1 + 9 * v["score"], 1)
        v["weights"] = SCORE_WEIGHTS

    ranked = sorted((v for v in stats.values() if v["level"] != "inactive" and v["score"] > 0),
                    key=lambda v: -v["score"])
    for i, v in enumerate(ranked[:VERY_ACTIVE_TOP], 1):
        v["level"] = "very_active"
        v["rank"] = i
        v["tier"] = 1 if i == 1 else 3 if i <= 3 else 5 if i <= 5 else 10
    return stats


def _activity_out(a):
    return {"activity": a, "level": a["level"],
            "inactive": a["level"] == "inactive", "at_risk": a["level"] == "at_risk"}


# --------------------------------------------------------------------------- panoramica

def overview(db, clan_tag, days=30, tz_minutes=0):
    clan_tag = normalize_tag(clan_tag)
    data = build_report(db, clan_tag, days=days, wars_n=10)
    if data is None:
        return None
    since = _since(days)
    hourly = days <= 7

    trend = _last_per_bucket(
        db.execute(
            """SELECT taken_at, members_count, points FROM clan_snapshots
               WHERE clan_tag = ? AND taken_at >= ? ORDER BY taken_at""",
            (clan_tag, since),
        ).fetchall(),
        ("members_count", "points"), hourly, tz_minutes,
    )

    # Donazioni al giorno: somma degli incrementi di tutti i membri, con gestione del reset stagionale
    daily = {}
    prev = {}
    for r in db.execute(
        """SELECT ms.tag, ms.donations, cs.taken_at FROM member_snapshots ms
           JOIN clan_snapshots cs ON cs.id = ms.snapshot_id
           WHERE cs.clan_tag = ? AND cs.taken_at >= ? ORDER BY cs.taken_at""",
        (clan_tag, since),
    ):
        v = r["donations"]
        if v is None:
            continue
        p = prev.get(r["tag"])
        if p is not None:
            delta = v - p if v >= p else v
            if delta:
                key = _bucket_key(r["taken_at"], False, tz_minutes)
                daily[key] = daily.get(key, 0) + delta
        prev[r["tag"]] = v
    # giorni senza donazioni = 0, così il grafico non salta i buchi
    # il grafico parte dal primo snapshot: prima non ci sono dati, non zero donazioni
    start = (max(_parse(since), _parse(data["first_snapshot"])) + timedelta(minutes=tz_minutes)).date()
    end = (datetime.now(timezone.utc) + timedelta(minutes=tz_minutes)).date()
    daily_series = []
    d = start
    while d <= end:
        k = d.isoformat()
        daily_series.append({"day": k, "donations": daily.get(k, 0)})
        d += timedelta(days=1)

    members = data["members"]
    levels = activity_levels(db, normalize_tag(clan_tag), [m["tag"] for m in members], data["now"])
    act = [_activity_out(levels[m["tag"]]) for m in members]
    live = dict(data["live_war"]) if data["live_war"] else None
    last_wars = [dict(w) for w in data["wars"]]
    return {
        "clan": dict(data["clan"]),
        "first_snapshot": data["first_snapshot"],
        "snapshots": data["snapshots"],
        "days": days,
        "now": data["now"],
        "totals": {
            "donations": sum(m["don_window"] for m in members),
            "season_donations": sum(m["donations"] or 0 for m in members),
            "season_donors": sum(1 for m in members if m["donations"]),
            "inactive": sum(1 for f in act if f["inactive"]),
            "at_risk": sum(1 for f in act if f["at_risk"]),
            "levels": {lv: sum(1 for f in act if f["level"] == lv) for lv in LEVELS},
            "missed_attacks": sum(m["attacks_avail"] - m["attacks_used"] for m in members),
            "recent_record": {
                r: sum(1 for w in last_wars if w["result"] == r) for r in ("win", "lose", "tie")
            },
        },
        "live_war": live,
        "live_missing": _rows(data["live_missing"]),
        "raid": dict(data["raid"]) if data["raid"] else None,
        "events": [dict(e) for e in data["events"][:12]],
        "trend": trend,
        "daily_donations": daily_series,
        "top_donors": sorted(
            ({"tag": m["tag"], "name": m["name"], "value": m["don_window"]} for m in members),
            key=lambda x: -x["value"],
        )[:5],
    }


# --------------------------------------------------------------------------- membri

def members(db, clan_tag, days=30, wars_n=10, tz_minutes=0):
    data = build_report(db, normalize_tag(clan_tag), days=days, wars_n=wars_n)
    if data is None:
        return None
    out = []
    levels = activity_levels(db, normalize_tag(clan_tag), [m["tag"] for m in data["members"]], data["now"])
    for m in data["members"]:
        out.append({**m, **_activity_out(levels[m["tag"]]),
                    "missed": m["attacks_avail"] - m["attacks_used"]})
    return {"members": out, "days": days, "wars_n": wars_n, "now": data["now"],
            "first_snapshot": data["first_snapshot"]}


def _member_activity(db, clan_tag, tag):
    tags = [r["tag"] for r in db.execute(
        "SELECT tag FROM members WHERE clan_tag = ? AND in_clan = 1", (clan_tag,))]
    if tag not in tags:
        return None
    return activity_levels(db, clan_tag, tags)[tag]


def member(db, clan_tag, tag, days=30, tz_minutes=0):
    clan_tag, tag = normalize_tag(clan_tag), normalize_tag(tag)
    info = db.execute("SELECT * FROM members WHERE clan_tag = ? AND tag = ?", (clan_tag, tag)).fetchone()
    if info is None:
        return None
    latest = db.execute(
        """SELECT ms.*, cs.taken_at FROM member_snapshots ms
           JOIN clan_snapshots cs ON cs.id = ms.snapshot_id
           WHERE cs.clan_tag = ? AND ms.tag = ? ORDER BY cs.taken_at DESC LIMIT 1""",
        (clan_tag, tag),
    ).fetchone()

    rows = db.execute(
        """SELECT ms.donations, ms.donations_received, ms.trophies, ms.builder_trophies,
                  ms.exp_level, cs.taken_at
           FROM member_snapshots ms JOIN clan_snapshots cs ON cs.id = ms.snapshot_id
           WHERE cs.clan_tag = ? AND ms.tag = ? AND cs.taken_at >= ? ORDER BY cs.taken_at""",
        (clan_tag, tag, _since(days)),
    ).fetchall()
    series = _last_per_bucket(rows, ("donations", "donations_received", "trophies"), days <= 7, tz_minutes)
    last_activity = None
    for prev, cur in zip(rows, rows[1:]):
        if _is_activity(prev, cur):
            last_activity = cur["taken_at"]

    wars = _rows(db.execute(
        """SELECT w.war_key, w.war_type, w.state, w.partial, w.opponent_name, w.start_time, w.result,
                  w.attacks_per_member, wm.map_position, wm.town_hall, wm.attacks_used
           FROM war_members wm JOIN wars w ON w.war_key = wm.war_key
           WHERE w.clan_tag = ? AND wm.tag = ? ORDER BY COALESCE(w.preparation_start, w.start_time) DESC LIMIT 40""",
        (clan_tag, tag),
    ))
    attacks = {}
    for a in db.execute(
        "SELECT * FROM war_attacks WHERE attacker_tag = ? ORDER BY attack_order", (tag,)
    ):
        attacks.setdefault(a["war_key"], []).append(dict(a))
    for w in wars:
        w["attacks"] = attacks.get(w["war_key"], [])

    raids = _rows(db.execute(
        """SELECT rm.start_time, rm.attacks, rm.attack_limit, rm.bonus_attack_limit, rm.loot, rs.state
           FROM raid_members rm JOIN raid_seasons rs
             ON rs.clan_tag = rm.clan_tag AND rs.start_time = rm.start_time
           WHERE rm.clan_tag = ? AND rm.tag = ? ORDER BY rm.start_time DESC LIMIT 20""",
        (clan_tag, tag),
    ))
    events = _rows(db.execute(
        "SELECT * FROM events WHERE clan_tag = ? AND tag = ? ORDER BY ts DESC, id DESC", (clan_tag, tag)
    ))

    ended = [w for w in wars if w["state"] == "warEnded"]
    used = sum(w["attacks_used"] for w in ended)
    stars = sum(a["stars"] or 0 for w in ended for a in w["attacks"])
    destr = [a["destruction"] or 0 for w in ended for a in w["attacks"]]
    return {
        "info": dict(info),
        "latest": dict(latest) if latest else None,
        "series": series,
        "last_activity": last_activity,
        "activity": _member_activity(db, clan_tag, tag),
        "days": days,
        "war_stats": {
            "wars": len(ended), "used": used,
            "available": sum(w["attacks_per_member"] or 0 for w in ended),
            "stars": stars, "avg_stars": stars / used if used else None,
            "avg_destruction": sum(destr) / len(destr) if destr else None,
            "three_stars": sum(1 for w in ended for a in w["attacks"] if a["stars"] == 3),
        },
        "wars": wars,
        "raids": raids,
        "events": events,
    }


# --------------------------------------------------------------------------- statistiche attacchi

def attack_stats(db, clan_tag, days=30, tz_minutes=0):
    """Per ogni membro attuale: distribuzione delle stelle e % di 3 stelle per differenza di TH,
    sugli attacchi in guerra (normali e CWL) delle guerre iniziate nel periodo."""
    clan_tag = normalize_tag(clan_tag)
    data = build_report(db, clan_tag, days=days, wars_n=10)
    if data is None:
        return None
    since = _since(days)
    levels = activity_levels(db, clan_tag, [m["tag"] for m in data["members"]], data["now"])

    def blank():
        return {"n": 0, "s3": 0, "s2": 0, "s1": 0, "s0": 0, "destr": 0.0,
                "def_th_sum": 0, "def_th_n": 0,
                "same": [0, 0], "up": [0, 0], "down": [0, 0]}   # [3 stelle, attacchi]

    stats = {}
    for r in db.execute(
        """SELECT a.attacker_tag AS tag, a.stars, a.destruction,
                  wm.town_hall AS att_th, o.town_hall AS def_th
           FROM war_attacks a
           JOIN wars w ON w.war_key = a.war_key
           LEFT JOIN war_members wm ON wm.war_key = a.war_key AND wm.tag = a.attacker_tag
           LEFT JOIN war_opponents o ON o.war_key = a.war_key AND o.tag = a.defender_tag
           WHERE w.clan_tag = ? AND w.start_time >= ?""",
        (clan_tag, since),
    ):
        st = stats.setdefault(r["tag"], blank())
        stars = r["stars"] or 0
        st["n"] += 1
        st[f"s{stars}"] += 1
        st["destr"] += r["destruction"] or 0
        if r["def_th"]:
            st["def_th_sum"] += r["def_th"]
            st["def_th_n"] += 1
            if r["att_th"]:
                bucket = {0: "same", 1: "up", -1: "down"}.get(r["def_th"] - r["att_th"])
                if bucket:
                    st[bucket][1] += 1
                    st[bucket][0] += 1 if stars == 3 else 0

    # attacchi mancati nelle guerre concluse del periodo
    missed = dict(db.execute(
        """SELECT wm.tag, SUM(w.attacks_per_member - wm.attacks_used) FROM war_members wm
           JOIN wars w ON w.war_key = wm.war_key
           WHERE w.clan_tag = ? AND w.state = 'warEnded' AND NOT w.partial AND w.start_time >= ?
           GROUP BY wm.tag""",
        (clan_tag, since),
    ).fetchall())
    # attacchi a disposizione: guerre del periodo in cui il giocatore era schierato (esclusa la preparazione)
    available = dict(db.execute(
        """SELECT wm.tag, SUM(CASE WHEN w.partial THEN wm.attacks_used ELSE w.attacks_per_member END) FROM war_members wm
           JOIN wars w ON w.war_key = wm.war_key
           WHERE w.clan_tag = ? AND w.state IN ('inWar', 'warEnded') AND w.start_time >= ?
           GROUP BY wm.tag""",
        (clan_tag, since),
    ).fetchall())
    wars_count = db.execute(
        "SELECT COUNT(*) FROM wars WHERE clan_tag = ? AND start_time >= ?", (clan_tag, since)
    ).fetchone()[0]

    out = []
    for m in data["members"]:
        st = stats.get(m["tag"], blank())
        out.append({
            "tag": m["tag"], "name": m["name"], "role": m["role"], "town_hall": m["town_hall"],
            "donations": m["donations"], "received": m["received"],
            "last_activity": m["last_activity"],
            **_activity_out(levels[m["tag"]]),
            "attacks": st["n"], "available": available.get(m["tag"], 0) or 0,
            "missed": missed.get(m["tag"], 0) or 0,
            "s3": st["s3"], "s2": st["s2"], "s1": st["s1"], "s0": st["s0"],
            "avg_destruction": st["destr"] / st["n"] if st["n"] else None,
            "avg_def_th": st["def_th_sum"] / st["def_th_n"] if st["def_th_n"] else None,
            "same": st["same"], "up": st["up"], "down": st["down"],
        })
    cwl = cwl_index(out, levels)
    for m in out:
        m["cwl"] = cwl[m["tag"]]
    return {"members": out, "days": days, "wars": wars_count, "now": data["now"],
            "first_snapshot": data["first_snapshot"]}


# --------------------------------------------------------------------------- guerre

def wars(db, clan_tag, limit=100):
    clan_tag = normalize_tag(clan_tag)
    items = _rows(db.execute(
        "SELECT * FROM wars WHERE clan_tag = ? ORDER BY COALESCE(preparation_start, start_time) DESC LIMIT ?", (clan_tag, limit)
    ))
    ended = [w for w in items if w["state"] == "warEnded"]
    return {
        "wars": items,
        "record": {r: sum(1 for w in ended if w["result"] == r) for r in ("win", "lose", "tie")},
    }


def war(db, war_key):
    w = db.execute("SELECT * FROM wars WHERE war_key = ?", (war_key,)).fetchone()
    if w is None:
        return None
    lineup = _rows(db.execute(
        "SELECT * FROM war_members WHERE war_key = ? ORDER BY map_position", (war_key,)
    ))
    attacks = {}
    for a in db.execute("SELECT * FROM war_attacks WHERE war_key = ? ORDER BY attack_order", (war_key,)):
        attacks.setdefault(a["attacker_tag"], []).append(dict(a))
    for m in lineup:
        m["attacks"] = attacks.get(m["tag"], [])
        m["stars"] = sum(a["stars"] or 0 for a in m["attacks"])
    return {"war": dict(w), "lineup": lineup}


# --------------------------------------------------------------------------- raid e movimenti

def raids(db, clan_tag, start=None):
    clan_tag = normalize_tag(clan_tag)
    seasons = _rows(db.execute(
        """SELECT rs.*, (SELECT COUNT(*) FROM raid_members rm
                         WHERE rm.clan_tag = rs.clan_tag AND rm.start_time = rs.start_time) AS tracked
           FROM raid_seasons rs WHERE clan_tag = ? ORDER BY start_time DESC LIMIT 52""",
        (clan_tag,),
    ))
    selected = start or (seasons[0]["start_time"] if seasons else None)
    raid_members = _rows(db.execute(
        "SELECT * FROM raid_members WHERE clan_tag = ? AND start_time = ? ORDER BY loot DESC",
        (clan_tag, selected),
    )) if selected else []
    raided = {m["tag"] for m in raid_members}
    not_raided = _rows(db.execute(
        "SELECT tag, name FROM members WHERE clan_tag = ? AND in_clan = 1 ORDER BY name COLLATE NOCASE",
        (clan_tag,),
    ))
    return {
        "seasons": seasons,
        "selected": selected,
        "members": raid_members,
        "not_raided": [m for m in not_raided if m["tag"] not in raided] if raid_members else [],
    }


def events(db, clan_tag, days=30):
    return {"events": _rows(db.execute(
        "SELECT * FROM events WHERE clan_tag = ? AND ts >= ? ORDER BY ts DESC, id DESC",
        (normalize_tag(clan_tag), _since(days)),
    )), "days": days}
