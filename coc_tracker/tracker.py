"""Raccolta dati: trasforma le risposte dell'API in righe dello storico."""

from datetime import datetime, timedelta, timezone

from .api import ApiError, normalize_tag

ROLE_NAMES = {
    "member": "Membro",
    "admin": "Anziano",
    "coLeader": "Co-capo",
    "leader": "Capo",
}

ACTIVE_WAR_STATES = ("preparation", "inWar", "warEnded")


def utc_now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_api_time(value):
    """'20231201T120000.000Z' -> '2023-12-01T12:00:00Z'."""
    if not value:
        return None
    dt = datetime.strptime(value, "%Y%m%dT%H%M%S.%fZ")
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def role_name(role):
    return ROLE_NAMES.get(role, role or "")


# --------------------------------------------------------------------------- clan

def record_clan(db, clan, now):
    """Salva uno snapshot del clan e dei membri; rileva entrate, uscite, cambi di ruolo e di nome."""
    clan_tag = normalize_tag(clan["tag"])
    cur = db.execute(
        """INSERT INTO clan_snapshots (taken_at, clan_tag, name, level, points, members_count,
               war_wins, war_losses, war_ties, war_win_streak, war_league, capital_league, badge_url)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            now, clan_tag, clan.get("name"), clan.get("clanLevel"), clan.get("clanPoints"),
            clan.get("members"), clan.get("warWins"), clan.get("warLosses"), clan.get("warTies"),
            clan.get("warWinStreak"),
            (clan.get("warLeague") or {}).get("name"),
            (clan.get("capitalLeague") or {}).get("name"),
            (clan.get("badgeUrls") or {}).get("medium"),
        ),
    )
    snapshot_id = cur.lastrowid
    member_list = clan.get("memberList") or []

    db.executemany(
        """INSERT INTO member_snapshots (snapshot_id, tag, name, role, exp_level, town_hall,
               trophies, builder_trophies, donations, donations_received)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        [
            (
                snapshot_id, m["tag"], m.get("name"), m.get("role"), m.get("expLevel"),
                m.get("townHallLevel"), m.get("trophies"), m.get("builderBaseTrophies"),
                m.get("donations"), m.get("donationsReceived"),
            )
            for m in member_list
        ],
    )

    known = {
        row["tag"]: row
        for row in db.execute("SELECT * FROM members WHERE clan_tag = ?", (clan_tag,))
    }
    baseline = not known  # primo snapshot in assoluto: nessun evento "entrato"
    events = []
    current_tags = set()

    for m in member_list:
        tag, name, role = m["tag"], m.get("name"), m.get("role")
        current_tags.add(tag)
        prev = known.get(tag)
        if prev is None:
            db.execute(
                """INSERT INTO members (clan_tag, tag, name, role, first_seen, last_seen, in_clan)
                   VALUES (?,?,?,?,?,?,1)""",
                (clan_tag, tag, name, role, now, now),
            )
            if not baseline:
                events.append(("join", tag, name, None))
            continue

        if not prev["in_clan"]:
            events.append(("join", tag, name, "rientrato"))
        else:
            if prev["role"] != role:
                events.append(("role_change", tag, name,
                                f"{role_name(prev['role'])} → {role_name(role)}"))
        if prev["name"] != name:
            events.append(("name_change", tag, name, f"{prev['name']} → {name}"))
        db.execute(
            """UPDATE members SET name = ?, role = ?, last_seen = ?, in_clan = 1
               WHERE clan_tag = ? AND tag = ?""",
            (name, role, now, clan_tag, tag),
        )

    for tag, prev in known.items():
        if prev["in_clan"] and tag not in current_tags:
            db.execute(
                "UPDATE members SET in_clan = 0 WHERE clan_tag = ? AND tag = ?",
                (clan_tag, tag),
            )
            events.append(("leave", tag, prev["name"], None))

    db.executemany(
        "INSERT INTO events (clan_tag, ts, type, tag, name, detail) VALUES (?,?,?,?,?,?)",
        [(clan_tag, now, t, tag, name, detail) for (t, tag, name, detail) in events],
    )
    return snapshot_id, events


# --------------------------------------------------------------------------- guerre

def _war_result(us, them):
    if us.get("stars", 0) != them.get("stars", 0):
        return "win" if us.get("stars", 0) > them.get("stars", 0) else "lose"
    ud, td = us.get("destructionPercentage", 0), them.get("destructionPercentage", 0)
    if ud != td:
        return "win" if ud > td else "lose"
    return "tie"


def record_war(db, war, clan_tag, war_type, now, war_tag=None):
    """Salva (o aggiorna) una guerra vista dal lato del nostro clan. Ritorna la war_key o None."""
    state = war.get("state")
    if state not in ACTIVE_WAR_STATES:
        return None
    our = normalize_tag(clan_tag)
    side_a, side_b = war.get("clan") or {}, war.get("opponent") or {}
    if normalize_tag(side_a.get("tag", "")) == our:
        us, them = side_a, side_b
    elif normalize_tag(side_b.get("tag", "")) == our:
        us, them = side_b, side_a
    else:
        return None

    prep = parse_api_time(war.get("preparationStartTime"))
    war_key = f"{our}|{prep}"
    attacks_per_member = war.get("attacksPerMember") or (1 if war_type == "cwl" else 2)
    result = _war_result(us, them) if state == "warEnded" else None

    # Se la stessa guerra è già nota come CWL non la declassiamo a "regular"
    existing = db.execute("SELECT war_type, war_tag FROM wars WHERE war_key = ?", (war_key,)).fetchone()
    if existing and existing["war_type"] == "cwl":
        war_type, war_tag = "cwl", war_tag or existing["war_tag"]

    db.execute(
        """INSERT OR REPLACE INTO wars (war_key, clan_tag, war_type, war_tag, state, team_size,
               attacks_per_member, preparation_start, start_time, end_time, opponent_tag,
               opponent_name, clan_stars, clan_destruction, clan_attacks, opponent_stars,
               opponent_destruction, opponent_attacks, result, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            war_key, our, war_type, war_tag, state, war.get("teamSize"), attacks_per_member,
            prep, parse_api_time(war.get("startTime")), parse_api_time(war.get("endTime")),
            them.get("tag"), them.get("name"),
            us.get("stars"), us.get("destructionPercentage"), us.get("attacks"),
            them.get("stars"), them.get("destructionPercentage"), them.get("attacks"),
            result, now,
        ),
    )

    for m in us.get("members") or []:
        attacks = m.get("attacks") or []
        db.execute(
            """INSERT OR REPLACE INTO war_members (war_key, tag, name, map_position, town_hall, attacks_used)
               VALUES (?,?,?,?,?,?)""",
            (war_key, m["tag"], m.get("name"), m.get("mapPosition"), m.get("townhallLevel"), len(attacks)),
        )
        for a in attacks:
            db.execute(
                """INSERT INTO war_attacks (war_key, attacker_tag, defender_tag, stars,
                       destruction, attack_order, duration, first_seen)
                   VALUES (?,?,?,?,?,?,?,?)
                   ON CONFLICT (war_key, attacker_tag, attack_order) DO UPDATE SET
                       defender_tag = excluded.defender_tag, stars = excluded.stars,
                       destruction = excluded.destruction, duration = excluded.duration,
                       first_seen = COALESCE(war_attacks.first_seen, excluded.first_seen)""",
                (war_key, a["attackerTag"], a.get("defenderTag"), a.get("stars"),
                 a.get("destructionPercentage"), a.get("order"), a.get("duration"), now),
            )
    for m in them.get("members") or []:
        db.execute(
            """INSERT OR REPLACE INTO war_opponents (war_key, tag, name, map_position, town_hall)
               VALUES (?,?,?,?,?)""",
            (war_key, m["tag"], m.get("name"), m.get("mapPosition"), m.get("townhallLevel")),
        )
    return war_key


def sync_war_log(db, client, clan_tag, now):
    """Completa le guerre con il registro guerre del clan, per gli snapshot saltati.

    - Chiude le guerre rimaste "in corso" ma già finite, con risultato e punteggio del registro
      (stesso avversario, fine entro un'ora: il registro può differire di qualche secondo);
      se nel registro non ci sono le chiude senza risultato.
    - Aggiunge le guerre normali mai viste dal tracker, finite dopo il primo snapshot.
    Le guerre completate così sono "partial" se non sono stati visti tutti gli attacchi:
    gli attacchi mancati dei singoli non vengono contati. Un errore dell'API passa al chiamante
    senza toccare nulla: si riprova al prossimo snapshot. Ritorna (chiuse, aggiunte).
    """
    our = normalize_tag(clan_tag)
    log = client.war_log(clan_tag).get("items") or []

    def find(opponent_tag, end_time):
        end = datetime.fromisoformat(end_time)
        for item in log:
            opp = normalize_tag((item.get("opponent") or {}).get("tag") or "")
            when = parse_api_time(item.get("endTime"))
            if opp and opp == normalize_tag(opponent_tag or "") and when \
                    and abs(datetime.fromisoformat(when) - end) <= timedelta(hours=1):
                return item
        return None

    closed = 0
    stale = db.execute(
        "SELECT war_key, end_time, opponent_tag FROM wars WHERE clan_tag = ? AND state != 'warEnded' "
        "AND end_time IS NOT NULL AND end_time < ? "
        "AND updated_at != ?",  # mai una guerra che l'API ha appena dato per in corso in questo snapshot
        (our, now, now)).fetchall()
    for war in stale:
        closed += 1
        item = find(war["opponent_tag"], war["end_time"])
        if item is None:
            db.execute("UPDATE wars SET state = 'warEnded', result = NULL, partial = 1, updated_at = ? "
                       "WHERE war_key = ?", (now, war["war_key"]))
            continue
        us, them = item.get("clan") or {}, item.get("opponent") or {}
        seen = db.execute("SELECT COALESCE(SUM(attacks_used), 0) FROM war_members WHERE war_key = ?",
                          (war["war_key"],)).fetchone()[0]
        db.execute(
            """UPDATE wars SET state = 'warEnded', result = ?, clan_stars = ?, clan_destruction = ?,
                   clan_attacks = COALESCE(?, clan_attacks), opponent_stars = ?, opponent_destruction = ?,
                   partial = ?, updated_at = ?
               WHERE war_key = ?""",
            (item.get("result"), us.get("stars"), us.get("destructionPercentage"), us.get("attacks"),
             them.get("stars"), them.get("destructionPercentage"),
             1 if (us.get("attacks") or 0) > seen else 0, now, war["war_key"]))

    first = db.execute("SELECT MIN(taken_at) FROM clan_snapshots WHERE clan_tag = ?", (our,)).fetchone()[0]
    known = db.execute("SELECT opponent_tag, end_time FROM wars WHERE clan_tag = ? AND end_time IS NOT NULL",
                       (our,)).fetchall()
    added = 0
    for item in log:
        them, us = item.get("opponent") or {}, item.get("clan") or {}
        end = parse_api_time(item.get("endTime"))
        if not them.get("tag") or not item.get("result") or not end or not first or end < first or end > now:
            continue  # voci CWL (senza avversario), guerre prima del tracciamento o voci incomplete
        opp = normalize_tag(them["tag"])
        end_dt = datetime.fromisoformat(end)
        if any(normalize_tag(k["opponent_tag"] or "") == opp
               and abs(datetime.fromisoformat(k["end_time"]) - end_dt) <= timedelta(hours=1) for k in known):
            continue
        start = (end_dt - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")  # giornata di battaglia: 24 h
        db.execute(
            """INSERT INTO wars (war_key, clan_tag, war_type, state, team_size, attacks_per_member,
                   start_time, end_time, opponent_tag, opponent_name, clan_stars, clan_destruction,
                   clan_attacks, opponent_stars, opponent_destruction, result, updated_at, partial)
               VALUES (?, ?, 'regular', 'warEnded', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)""",
            (f"{our}|registro|{end}", our, item.get("teamSize"), item.get("attacksPerMember") or 2,
             start, end, opp, them.get("name"), us.get("stars"), us.get("destructionPercentage"),
             us.get("attacks"), them.get("stars"), them.get("destructionPercentage"), item.get("result"), now))
        added += 1
    return closed, added


def record_cwl(db, client, clan_tag, now):
    """Scarica le guerre CWL del gruppo in corso che riguardano il clan. Ritorna quante ne ha salvate."""
    try:
        group = client.league_group(clan_tag)
    except ApiError as e:
        if e.status == 404:  # nessuna CWL in corso
            return 0
        raise
    if group.get("state") in (None, "notInWar"):
        return 0

    saved = 0
    for rnd in group.get("rounds") or []:
        tags = [t for t in rnd.get("warTags") or [] if t and t != "#0"]
        if not tags:
            continue
        placeholders = ",".join("?" * len(tags))
        ours = db.execute(
            f"SELECT war_tag FROM cwl_seen WHERE ours = 1 AND war_tag IN ({placeholders})", tags
        ).fetchone()
        if ours:
            row = db.execute("SELECT state FROM wars WHERE war_tag = ?", (ours["war_tag"],)).fetchone()
            if row and row["state"] == "warEnded":
                continue
            candidates = [ours["war_tag"]]
        else:
            not_ours = {
                r["war_tag"]
                for r in db.execute(
                    f"SELECT war_tag FROM cwl_seen WHERE ours = 0 AND war_tag IN ({placeholders})", tags
                )
            }
            candidates = [t for t in tags if t not in not_ours]

        for war_tag in candidates:
            war = client.cwl_war(war_tag)
            key = record_war(db, war, clan_tag, "cwl", now, war_tag=war_tag)
            db.execute(
                "INSERT OR REPLACE INTO cwl_seen (war_tag, ours) VALUES (?, ?)",
                (war_tag, 1 if key else 0),
            )
            if key:
                saved += 1
                break
    return saved


# --------------------------------------------------------------------------- raid

def record_raids(db, data, clan_tag):
    our = normalize_tag(clan_tag)
    count = 0
    for season in data.get("items") or []:
        start = parse_api_time(season.get("startTime"))
        db.execute(
            """INSERT OR REPLACE INTO raid_seasons (clan_tag, start_time, end_time, state,
                   capital_total_loot, raids_completed, total_attacks, districts_destroyed,
                   offensive_reward, defensive_reward)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                our, start, parse_api_time(season.get("endTime")), season.get("state"),
                season.get("capitalTotalLoot"), season.get("raidsCompleted"),
                season.get("totalAttacks"), season.get("enemyDistrictsDestroyed"),
                season.get("offensiveReward"), season.get("defensiveReward"),
            ),
        )
        for m in season.get("members") or []:
            db.execute(
                """INSERT OR REPLACE INTO raid_members (clan_tag, start_time, tag, name, attacks,
                       attack_limit, bonus_attack_limit, loot)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (our, start, m["tag"], m.get("name"), m.get("attacks"), m.get("attackLimit"),
                 m.get("bonusAttackLimit"), m.get("capitalResourcesLooted")),
            )
        count += 1
    return count


# --------------------------------------------------------------------------- snapshot completo

def take_snapshot(client, db, clan_tag, now=None):
    """Un giro completo di raccolta. Le parti facoltative (guerra, CWL, raid) generano avvisi
    invece di far fallire tutto lo snapshot."""
    now = now or utc_now_iso()
    summary = {"clan": None, "members": 0, "events": [], "war": None, "cwl_wars": 0,
               "raid_seasons": 0, "warnings": []}

    clan = client.clan(clan_tag)  # se fallisce questo, lo snapshot non ha senso
    with db:
        _, events = record_clan(db, clan, now)
        summary["clan"] = clan.get("name")
        summary["members"] = len(clan.get("memberList") or [])
        summary["events"] = events

        try:
            war = client.current_war(clan_tag)
            summary["war"] = war.get("state")
            record_war(db, war, clan_tag, "regular", now)
        except ApiError as e:
            if e.status == 403:
                summary["warnings"].append("Registro guerre privato: guerre non tracciate")
            else:
                summary["warnings"].append(f"Guerra corrente: {e}")

        try:
            summary["cwl_wars"] = record_cwl(db, client, clan_tag, now)
        except ApiError as e:
            summary["warnings"].append(f"CWL: {e}")

        try:
            sync_war_log(db, client, clan_tag, now)
        except ApiError as e:
            summary["warnings"].append(f"Registro guerre: {e}")

        try:
            summary["raid_seasons"] = record_raids(db, client.capital_raid_seasons(clan_tag), clan_tag)
        except ApiError as e:
            summary["warnings"].append(f"Raid capitale: {e}")

    return summary
