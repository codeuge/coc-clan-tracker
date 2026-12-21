"""Calcolo delle statistiche dallo storico e generazione del report HTML."""

from datetime import datetime, timedelta, timezone
from html import escape

from .api import normalize_tag
from .tracker import role_name

ROLE_ORDER = {"leader": 0, "coLeader": 1, "admin": 2, "member": 3}
EVENT_LABELS = {
    "join": "Entrato",
    "leave": "Uscito",
    "role_change": "Cambio ruolo",
    "name_change": "Cambio nome",
}
RESULT_LABELS = {"win": "Vittoria", "lose": "Sconfitta", "tie": "Pareggio"}


def _parse(ts):
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def donation_delta(values):
    """Somma degli incrementi di una serie di contatori che si azzera a ogni stagione."""
    total, prev = 0, None
    for v in values:
        if v is None:
            continue
        if prev is not None:
            total += v - prev if v >= prev else v
        prev = v
    return total


def _is_activity(prev, cur):
    """Cambiamenti che implicano che il giocatore ha giocato (euristica)."""
    def up(field):
        return (cur[field] or 0) > (prev[field] or 0)
    return (
        up("donations") or up("donations_received") or up("exp_level") or up("trophies")
        or (cur["builder_trophies"] or 0) != (prev["builder_trophies"] or 0)
    )


# --------------------------------------------------------------------------- dati

def build_report(db, clan_tag, days=30, wars_n=10, now=None):
    clan_tag = normalize_tag(clan_tag)
    now_dt = _parse(now) if now else datetime.now(timezone.utc)
    since = _iso(now_dt - timedelta(days=days))
    history_since = _iso(now_dt - timedelta(days=max(days, 90)))

    clan = db.execute(
        "SELECT * FROM clan_snapshots WHERE clan_tag = ? ORDER BY taken_at DESC LIMIT 1", (clan_tag,)
    ).fetchone()
    if clan is None:
        return None
    first = db.execute(
        "SELECT MIN(taken_at) AS t, COUNT(*) AS n FROM clan_snapshots WHERE clan_tag = ?", (clan_tag,)
    ).fetchone()

    current = db.execute(
        "SELECT * FROM member_snapshots WHERE snapshot_id = ?", (clan["id"],)
    ).fetchall()
    members = {
        m["tag"]: {
            "tag": m["tag"], "name": m["name"], "role": m["role"], "town_hall": m["town_hall"],
            "exp_level": m["exp_level"], "trophies": m["trophies"],
            "donations": m["donations"] or 0, "received": m["donations_received"] or 0,
            "don_window": 0, "rec_window": 0, "last_activity": None,
            "wars": 0, "attacks_used": 0, "attacks_avail": 0, "stars": 0, "destr_sum": 0.0,
            "raid_attacks": None, "raid_loot": None, "first_seen": None,
        }
        for m in current
    }

    for row in db.execute(
        "SELECT tag, first_seen FROM members WHERE clan_tag = ? AND in_clan = 1", (clan_tag,)
    ):
        if row["tag"] in members:
            members[row["tag"]]["first_seen"] = row["first_seen"]

    # Donazioni nel periodo e ultima attività rilevata
    series = {}
    for row in db.execute(
        """SELECT ms.*, cs.taken_at FROM member_snapshots ms
           JOIN clan_snapshots cs ON cs.id = ms.snapshot_id
           WHERE cs.clan_tag = ? AND cs.taken_at >= ?
           ORDER BY cs.taken_at""",
        (clan_tag, history_since),
    ):
        if row["tag"] in members:
            series.setdefault(row["tag"], []).append(row)
    for tag, rows in series.items():
        m = members[tag]
        in_window = [r for r in rows if r["taken_at"] >= since]
        m["don_window"] = donation_delta([r["donations"] for r in in_window])
        m["rec_window"] = donation_delta([r["donations_received"] for r in in_window])
        for prev, cur in zip(rows, rows[1:]):
            if _is_activity(prev, cur):
                m["last_activity"] = cur["taken_at"]

    # Un attacco in guerra comparso in uno snapshot è un accesso sicuro
    for row in db.execute(
        """SELECT a.attacker_tag AS tag, MAX(a.first_seen) AS seen FROM war_attacks a
           JOIN wars w ON w.war_key = a.war_key
           WHERE w.clan_tag = ? AND a.first_seen IS NOT NULL GROUP BY a.attacker_tag""",
        (clan_tag,),
    ):
        m = members.get(row["tag"])
        if m and (m["last_activity"] is None or row["seen"] > m["last_activity"]):
            m["last_activity"] = row["seen"]

    # Guerre concluse
    wars = db.execute(
        """SELECT * FROM wars WHERE clan_tag = ? AND state = 'warEnded'
           ORDER BY COALESCE(preparation_start, start_time) DESC LIMIT ?""",
        (clan_tag, wars_n),
    ).fetchall()
    war_keys = [w["war_key"] for w in wars]
    if war_keys:
        ph = ",".join("?" * len(war_keys))
        for row in db.execute(
            f"""SELECT wm.tag, COUNT(*) AS n, SUM(wm.attacks_used) AS used,
                       SUM(CASE WHEN w.partial THEN wm.attacks_used ELSE w.attacks_per_member END) AS avail
                FROM war_members wm JOIN wars w ON w.war_key = wm.war_key
                WHERE wm.war_key IN ({ph}) GROUP BY wm.tag""",
            war_keys,
        ):
            if row["tag"] in members:
                members[row["tag"]].update(wars=row["n"], attacks_used=row["used"] or 0,
                                           attacks_avail=row["avail"] or 0)
        for row in db.execute(
            f"""SELECT attacker_tag AS tag, SUM(stars) AS stars, SUM(destruction) AS d
                FROM war_attacks WHERE war_key IN ({ph}) GROUP BY attacker_tag""",
            war_keys,
        ):
            if row["tag"] in members:
                members[row["tag"]].update(stars=row["stars"] or 0, destr_sum=row["d"] or 0.0)

    # Guerra in corso
    live_war = db.execute(
        """SELECT * FROM wars WHERE clan_tag = ? AND state IN ('preparation', 'inWar')
           ORDER BY COALESCE(preparation_start, start_time) DESC LIMIT 1""",
        (clan_tag,),
    ).fetchone()
    live_missing = []
    if live_war and live_war["state"] == "inWar":
        live_missing = db.execute(
            """SELECT name, map_position, attacks_used FROM war_members
               WHERE war_key = ? AND attacks_used < ? ORDER BY map_position""",
            (live_war["war_key"], live_war["attacks_per_member"]),
        ).fetchall()

    # Ultimo weekend raid
    raid = db.execute(
        "SELECT * FROM raid_seasons WHERE clan_tag = ? ORDER BY start_time DESC LIMIT 1", (clan_tag,)
    ).fetchone()
    if raid:
        for row in db.execute(
            "SELECT * FROM raid_members WHERE clan_tag = ? AND start_time = ?",
            (clan_tag, raid["start_time"]),
        ):
            if row["tag"] in members:
                members[row["tag"]].update(
                    raid_attacks=f"{row['attacks']}/{(row['attack_limit'] or 0) + (row['bonus_attack_limit'] or 0)}",
                    raid_loot=row["loot"],
                )

    events = db.execute(
        "SELECT * FROM events WHERE clan_tag = ? AND ts >= ? ORDER BY ts DESC, id DESC",
        (clan_tag, since),
    ).fetchall()

    member_list = sorted(
        members.values(), key=lambda m: (ROLE_ORDER.get(m["role"], 9), -(m["trophies"] or 0))
    )
    return {
        "clan": clan, "first_snapshot": first["t"], "snapshots": first["n"], "days": days,
        "wars_n": wars_n, "now": _iso(now_dt), "members": member_list, "wars": wars,
        "live_war": live_war, "live_missing": live_missing, "raid": raid, "events": events,
    }


# --------------------------------------------------------------------------- HTML

def _fmt_ts(ts):
    if not ts:
        return "—"
    return _parse(ts).astimezone().strftime("%d/%m/%Y %H:%M")


def _fmt_num(n):
    if n is None:
        return "—"
    return f"{n:,}".replace(",", ".")


def _ago(ts, now):
    if not ts:
        return None
    return (_parse(now) - _parse(ts)).total_seconds() / 86400


def _cell(value, sort=None, cls=""):
    sort_attr = f' data-sort="{escape(str(sort))}"' if sort is not None else ""
    cls_attr = f' class="{cls}"' if cls else ""
    return f"<td{sort_attr}{cls_attr}>{value}</td>"


def _members_table(data):
    now = data["now"]
    rows = []
    for m in data["members"]:
        days_idle = _ago(m["last_activity"], now)
        if m["last_activity"] is None:
            idle_txt, idle_sort, idle_cls = f"nessuna dal {_fmt_ts(data['first_snapshot'])[:10]}", 99999, "bad"
        else:
            idle_txt = "oggi" if days_idle < 1 else f"{int(days_idle)} gg fa"
            idle_sort, idle_cls = days_idle, ("bad" if days_idle >= 3 else "warn" if days_idle >= 2 else "")
        missed = m["attacks_avail"] - m["attacks_used"]
        avg_destr = m["destr_sum"] / m["attacks_used"] if m["attacks_used"] else None
        ratio = m["donations"] / m["received"] if m["received"] else None
        rows.append(
            "<tr>"
            + _cell(f'<b>{escape(m["name"] or "")}</b><br><span class="tag">{escape(m["tag"])}</span>', m["name"])
            + _cell(escape(role_name(m["role"])), ROLE_ORDER.get(m["role"], 9))
            + _cell(m["town_hall"] or "—", m["town_hall"] or 0)
            + _cell(_fmt_num(m["trophies"]), m["trophies"] or 0)
            + _cell(_fmt_num(m["donations"]), m["donations"])
            + _cell(_fmt_num(m["received"]), m["received"])
            + _cell(f"{ratio:.2f}" if ratio is not None else "—", ratio if ratio is not None else -1)
            + _cell(_fmt_num(m["don_window"]), m["don_window"])
            + _cell(idle_txt, idle_sort, idle_cls)
            + _cell(m["wars"], m["wars"])
            + _cell(f'{m["attacks_used"]}/{m["attacks_avail"]}' if m["wars"] else "—", m["attacks_used"])
            + _cell(missed if m["wars"] else "—", missed, "bad" if missed > 0 else "")
            + _cell(m["stars"] if m["wars"] else "—", m["stars"])
            + _cell(f"{avg_destr:.0f}%" if avg_destr is not None else "—", avg_destr or 0)
            + _cell(m["raid_attacks"] or "—", m["raid_loot"] or 0)
            + _cell(_fmt_num(m["raid_loot"]), m["raid_loot"] or 0)
            + "</tr>"
        )
    head = [
        ("Giocatore", "text"), ("Ruolo", "num"), ("TH", "num"), ("Trofei", "num"),
        ("Donate (stag.)", "num"), ("Ricevute (stag.)", "num"), ("Rapporto", "num"),
        (f"Donate ({data['days']} gg)", "num"), ("Ultima attività", "num"),
        (f"Guerre (ult. {data['wars_n']})", "num"), ("Attacchi", "num"), ("Mancati", "num"),
        ("Stelle", "num"), ("Distr. media", "num"), ("Raid att.", "num"), ("Raid oro", "num"),
    ]
    ths = "".join(f'<th data-type="{t}">{escape(h)}</th>' for h, t in head)
    return f'<table class="sortable"><thead><tr>{ths}</tr></thead><tbody>{"".join(rows)}</tbody></table>'


def _wars_table(data):
    if not data["wars"]:
        return '<p class="muted">Nessuna guerra conclusa registrata finora.</p>'
    rows = []
    for w in data["wars"]:
        res = w["result"] or ""
        rows.append(
            "<tr>"
            + _cell(_fmt_ts(w["start_time"]), w["start_time"])
            + _cell("CWL" if w["war_type"] == "cwl" else "Normale")
            + _cell(escape(w["opponent_name"] or ""))
            + _cell(f'{w["team_size"]} vs {w["team_size"]}', w["team_size"])
            + _cell(f'{w["clan_stars"]} – {w["opponent_stars"]}', w["clan_stars"])
            + _cell(f'{w["clan_destruction"] or 0:.1f}% – {w["opponent_destruction"] or 0:.1f}%', w["clan_destruction"] or 0)
            + _cell(f'{w["clan_attacks"]}/{(w["team_size"] or 0) * (w["attacks_per_member"] or 0)}', w["clan_attacks"])
            + _cell(RESULT_LABELS.get(res, "—"), res, {"win": "good", "lose": "bad"}.get(res, ""))
            + "</tr>"
        )
    head = ["Inizio", "Tipo", "Avversario", "Formato", "Stelle", "Distruzione", "Attacchi", "Esito"]
    ths = "".join(f'<th data-type="{"text" if i in (1, 2, 7) else "num"}">{h}</th>' for i, h in enumerate(head))
    return f'<table class="sortable"><thead><tr>{ths}</tr></thead><tbody>{"".join(rows)}</tbody></table>'


def _live_war_block(data):
    w = data["live_war"]
    if not w:
        return ""
    title = "Guerra in preparazione" if w["state"] == "preparation" else "Guerra in corso"
    kind = "CWL" if w["war_type"] == "cwl" else "Guerra"
    body = (
        f'<p><b>{kind} contro {escape(w["opponent_name"] or "")}</b> · '
        f'{w["team_size"]} vs {w["team_size"]} · '
        f'stelle {w["clan_stars"]} – {w["opponent_stars"]} · '
        f'inizio {_fmt_ts(w["start_time"])} · fine {_fmt_ts(w["end_time"])}</p>'
    )
    if w["state"] == "inWar":
        if data["live_missing"]:
            items = "".join(
                f'<li>#{r["map_position"]} {escape(r["name"] or "")} '
                f'<span class="muted">({r["attacks_used"]}/{w["attacks_per_member"]})</span></li>'
                for r in data["live_missing"]
            )
            body += f"<p>Devono ancora attaccare ({len(data['live_missing'])}):</p><ul class='cols'>{items}</ul>"
        else:
            body += "<p>Tutti hanno usato i loro attacchi.</p>"
    return f'<section class="card live"><h2>{title}</h2>{body}</section>'


def _events_list(data):
    if not data["events"]:
        return '<p class="muted">Nessun movimento nel periodo.</p>'
    rows = []
    for e in data["events"]:
        cls = {"join": "good", "leave": "bad"}.get(e["type"], "")
        rows.append(
            "<tr>"
            + _cell(_fmt_ts(e["ts"]))
            + _cell(EVENT_LABELS.get(e["type"], e["type"]), cls=cls)
            + _cell(escape(e["name"] or "") + f' <span class="tag">{escape(e["tag"] or "")}</span>')
            + _cell(escape(e["detail"] or ""))
            + "</tr>"
        )
    return ("<table><thead><tr><th>Quando</th><th>Evento</th><th>Giocatore</th><th>Dettaglio</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table>")


CSS = """
:root { --bg:#f6f7f9; --card:#fff; --fg:#1d2330; --muted:#6b7385; --line:#e3e6ec;
        --accent:#c7871b; --good:#1f8a4c; --bad:#c0392b; --warn:#b26a00; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#14171d; --card:#1d222b; --fg:#e7e9ee; --muted:#9097a6; --line:#2c323d;
          --accent:#e5a53a; --good:#4cc283; --bad:#ef6b5e; --warn:#f0a442; }
}
* { box-sizing: border-box; }
body { margin:0; font:14px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; background:var(--bg); color:var(--fg); }
main { max-width:1400px; margin:0 auto; padding:24px; }
header { display:flex; gap:16px; align-items:center; margin-bottom:20px; }
header img { width:72px; height:72px; }
h1 { margin:0; font-size:26px; }
h2 { margin:0 0 12px; font-size:17px; }
.muted, .tag { color:var(--muted); }
.tag { font-size:12px; }
.stats { display:grid; grid-template-columns:repeat(auto-fit, minmax(150px, 1fr)); gap:12px; margin-bottom:20px; }
.stat { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:12px 14px; }
.stat .v { font-size:20px; font-weight:600; font-variant-numeric:tabular-nums; }
.stat .l { color:var(--muted); font-size:12px; }
.card { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:16px; margin-bottom:20px; overflow-x:auto; }
.card.live { border-left:4px solid var(--accent); }
table { border-collapse:collapse; width:100%; font-variant-numeric:tabular-nums; }
th, td { padding:7px 9px; border-bottom:1px solid var(--line); text-align:left; white-space:nowrap; }
th { font-size:12px; color:var(--muted); font-weight:600; position:sticky; top:0; background:var(--card); }
table.sortable th { cursor:pointer; user-select:none; }
table.sortable th:hover { color:var(--fg); }
th.asc::after { content:" ▲"; } th.desc::after { content:" ▼"; }
tbody tr:hover { background:color-mix(in srgb, var(--accent) 7%, transparent); }
.good { color:var(--good); font-weight:600; } .bad { color:var(--bad); font-weight:600; } .warn { color:var(--warn); }
ul.cols { columns:3 220px; margin:0; padding-left:18px; }
footer { color:var(--muted); font-size:12px; margin-top:8px; }
"""

JS = """
document.querySelectorAll('table.sortable').forEach(function (table) {
  var ths = table.querySelectorAll('th');
  ths.forEach(function (th, idx) {
    th.addEventListener('click', function () {
      var asc = !th.classList.contains('asc');
      ths.forEach(function (h) { h.classList.remove('asc', 'desc'); });
      th.classList.add(asc ? 'asc' : 'desc');
      var num = th.dataset.type === 'num';
      var body = table.tBodies[0];
      var rows = Array.prototype.slice.call(body.rows);
      rows.sort(function (a, b) {
        var ca = a.cells[idx], cb = b.cells[idx];
        var va = ca.dataset.sort !== undefined ? ca.dataset.sort : ca.textContent;
        var vb = cb.dataset.sort !== undefined ? cb.dataset.sort : cb.textContent;
        var r = num ? (parseFloat(va) || 0) - (parseFloat(vb) || 0)
                    : String(va).localeCompare(String(vb), 'it', { sensitivity: 'base' });
        return asc ? r : -r;
      });
      rows.forEach(function (r) { body.appendChild(r); });
    });
  });
});
"""


def render_html(data):
    c = data["clan"]
    played = (c["war_wins"] or 0) + (c["war_losses"] or 0) + (c["war_ties"] or 0)
    win_rate = f'{100 * (c["war_wins"] or 0) / played:.0f}%' if played else "—"
    total_don = sum(m["don_window"] for m in data["members"])
    stats = [
        (f'{c["members_count"]}/50', "Membri"),
        (c["level"], "Livello clan"),
        (_fmt_num(c["points"]), "Punti clan"),
        (f'{c["war_wins"] or 0} / {c["war_losses"] if c["war_losses"] is not None else "?"} / {c["war_ties"] if c["war_ties"] is not None else "?"}', "Guerre V / S / P"),
        (win_rate, "% vittorie"),
        (c["war_win_streak"] or 0, "Serie vittorie"),
        (escape(c["war_league"] or "—"), "Lega CWL"),
        (escape(c["capital_league"] or "—"), "Lega capitale"),
        (_fmt_num(total_don), f"Donazioni ultimi {data['days']} gg"),
    ]
    stats_html = "".join(f'<div class="stat"><div class="v">{v}</div><div class="l">{l}</div></div>' for v, l in stats)

    raid_html = ""
    r = data["raid"]
    if r:
        state = "in corso" if r["state"] == "ongoing" else "concluso"
        raid_html = (
            f'<p class="muted">Ultimo weekend raid ({state}, dal {_fmt_ts(r["start_time"])[:10]}): '
            f'{_fmt_num(r["capital_total_loot"])} oro capitale, {r["total_attacks"]} attacchi, '
            f'{r["raids_completed"]} raid completati.</p>'
        )

    badge = f'<img src="{escape(c["badge_url"])}" alt="">' if c["badge_url"] else ""
    return f"""<!DOCTYPE html>
<html lang="it">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(c["name"] or "")} · Clan tracker</title>
<style>{CSS}</style>
</head>
<body>
<main>
<header>{badge}<div><h1>{escape(c["name"] or "")}</h1>
<div class="muted">{escape(c["clan_tag"])} · aggiornato {_fmt_ts(c["taken_at"])} ·
{data["snapshots"]} snapshot dal {_fmt_ts(data["first_snapshot"])}</div></div></header>
<div class="stats">{stats_html}</div>
{_live_war_block(data)}
<section class="card"><h2>Membri</h2>{raid_html}{_members_table(data)}
<footer>"Ultima attività" è stimata dagli snapshot (donazioni, truppe ricevute, trofei in salita,
livello, trofei base del costruttore): più spesso giri lo snapshot, più è precisa.
Clicca le intestazioni per ordinare.</footer></section>
<section class="card"><h2>Movimenti ultimi {data["days"]} giorni</h2>{_events_list(data)}</section>
<section class="card"><h2>Ultime guerre</h2>{_wars_table(data)}</section>
</main>
<script>{JS}</script>
</body>
</html>
"""


def write_report(db, clan_tag, path, days=30, wars_n=10):
    data = build_report(db, clan_tag, days=days, wars_n=wars_n)
    if data is None:
        raise RuntimeError("Nessuno snapshot nel database per questo clan: esegui prima 'snapshot'.")
    with open(path, "w", encoding="utf-8") as f:
        f.write(render_html(data))
    return path
