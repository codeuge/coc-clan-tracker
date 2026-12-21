import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone

from coc_tracker import db as dbmod
from coc_tracker.queries import attack_stats
from coc_tracker.tracker import record_clan, record_war
from tests.test_tracker import CLAN, attack, clan_payload, member, war_payload


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def api_time(dt):
    return dt.strftime("%Y%m%dT%H%M%S.000Z")


class AttackStatsTest(unittest.TestCase):
    def test_star_distribution_and_th_buckets(self):
        db = dbmod.connect(":memory:")
        now = datetime.now(timezone.utc)
        record_clan(db, clan_payload([member("#A", "Alice"), member("#B", "Bob")]), iso(now - timedelta(days=3)))

        # Alice TH15 attacca: TH15 (3★), TH16 (2★), TH14 (3★), TH15 (1★)
        def defender(tag, th, pos):
            return {"tag": tag, "name": tag, "mapPosition": pos, "townhallLevel": th}

        for i, attacks in enumerate((
            [("#D15", 3), ("#D16", 2)],
            [("#D14", 3), ("#D15", 1)],
        )):
            start = now - timedelta(days=2 - i)
            war = war_payload("warEnded", our_attacks={"#A": [
                {**attack("#A", k + 1, stars, 90.0), "defenderTag": d} for k, (d, stars) in enumerate(attacks)
            ]})
            war["preparationStartTime"] = api_time(start - timedelta(days=1))
            war["startTime"] = api_time(start)
            war["opponent"]["members"] = [defender("#D16", 16, 1), defender("#D15", 15, 2), defender("#D14", 14, 3)]
            record_war(db, war, CLAN, "regular", iso(start + timedelta(hours=1)))

        data = attack_stats(db, CLAN, days=30)
        self.assertEqual(data["wars"], 2)
        a = next(m for m in data["members"] if m["tag"] == "#A")
        self.assertEqual((a["attacks"], a["s3"], a["s2"], a["s1"], a["s0"]), (4, 2, 1, 1, 0))
        self.assertEqual(a["available"], 4)
        self.assertAlmostEqual(a["avg_def_th"], (15 + 16 + 14 + 15) / 4)
        self.assertEqual(a["same"], [1, 2])   # TH15: un 3★ su due
        self.assertEqual(a["up"], [0, 1])     # TH16: 2★
        self.assertEqual(a["down"], [1, 1])   # TH14: 3★
        # l'attacco in guerra conta come ultima attività
        self.assertEqual(a["last_activity"], iso(now - timedelta(days=1) + timedelta(hours=1)))

        b = next(m for m in data["members"] if m["tag"] == "#B")
        self.assertEqual((b["attacks"], b["available"], b["missed"]), (0, 4, 4))
        self.assertIsNone(b["avg_def_th"])

    def test_partial_wars_do_not_count_missed_attacks(self):
        # guerra chiusa col registro: chi non risulta aver attaccato potrebbe averlo fatto dopo l'ultimo snapshot
        db = dbmod.connect(":memory:")
        now = datetime.now(timezone.utc)
        record_clan(db, clan_payload([member("#A", "Alice"), member("#B", "Bob")]), iso(now - timedelta(days=3)))
        war = war_payload("inWar", our_attacks={"#A": [attack("#A", 1, 3, 100.0)]})
        war["preparationStartTime"] = api_time(now - timedelta(days=2))
        war["startTime"] = api_time(now - timedelta(days=1, hours=1))
        key = record_war(db, war, CLAN, "regular", iso(now - timedelta(days=1)))
        db.execute("UPDATE wars SET state = 'warEnded', partial = 1 WHERE war_key = ?", (key,))

        data = attack_stats(db, CLAN, days=30)
        a = next(m for m in data["members"] if m["tag"] == "#A")
        b = next(m for m in data["members"] if m["tag"] == "#B")
        self.assertEqual((a["attacks"], a["available"], a["missed"]), (1, 1, 0))
        self.assertEqual((b["attacks"], b["available"], b["missed"]), (0, 0, 0))
        from coc_tracker.report import build_report
        rep = {m["tag"]: m for m in build_report(db, CLAN, days=30, wars_n=10)["members"]}
        self.assertEqual((rep["#A"]["attacks_used"], rep["#A"]["attacks_avail"]), (1, 1))
        self.assertEqual((rep["#B"]["attacks_used"], rep["#B"]["attacks_avail"]), (0, 0))

    def test_attack_first_seen_is_kept_on_update(self):
        db = dbmod.connect(":memory:")
        w = war_payload("inWar", our_attacks={"#A": [attack("#A", 1, 2, 80.0)]})
        record_war(db, w, CLAN, "regular", "2026-12-01T10:00:00Z")
        record_war(db, w, CLAN, "regular", "2026-12-01T10:15:00Z")
        seen = db.execute("SELECT first_seen FROM war_attacks").fetchone()[0]
        self.assertEqual(seen, "2026-12-01T10:00:00Z")


if __name__ == "__main__":
    unittest.main()


class ActivityLevelTest(unittest.TestCase):
    def test_levels(self):
        from coc_tracker.db import connect
        from coc_tracker.queries import activity_levels
        db = connect(":memory:")
        tag = "#CLAN"
        snaps = ["2026-12-10T10:00:00Z", "2026-12-12T10:00:00Z"]
        # (donate, ricevute) al primo e al secondo snapshot
        data = {"#A": [(0, 0), (500, 300)], "#B": [(10, 0), (150, 0)], "#C": [(0, 0), (30, 20)],
                "#D": [(5, 5), (5, 5)], "#E": [(0, 0), (0, 0)], "#F": [(0, 0), (0, 0)]}
        for i, ts in enumerate(snaps, 1):
            db.execute("INSERT INTO clan_snapshots (id, clan_tag, taken_at) VALUES (?,?,?)", (i, tag, ts))
            for t_, v in data.items():
                db.execute("INSERT INTO member_snapshots (snapshot_id, tag, name, donations, donations_received)"
                           " VALUES (?,?,?,?,?)", (i, t_, t_, *v[i - 1]))
        db.execute("INSERT INTO wars (war_key, clan_tag, war_type, start_time) VALUES ('w', ?, 'regular', '2026-12-11T00:00:00Z')", (tag,))
        db.execute("INSERT INTO war_attacks (war_key, attacker_tag, attack_order, first_seen)"
                   " VALUES ('w', '#E', 1, '2026-12-12T09:00:00Z')")
        with patch("coc_tracker.queries.VERY_ACTIVE_TOP", 0):   # solo i livelli delle 48 ore
            lv = activity_levels(db, tag, list(data), "2026-12-12T12:00:00Z")
        with patch("coc_tracker.queries.VERY_ACTIVE_TOP", 1):
            lv1 = activity_levels(db, tag, list(data), "2026-12-12T12:00:00Z")
        self.assertEqual(lv["#C"]["level"], "at_risk")      # 50 truppe in 48 h
        self.assertEqual(lv["#D"]["level"], "inactive")     # nessun movimento
        self.assertEqual(lv["#F"]["level"], "inactive")
        self.assertEqual(lv["#E"]["level"], "active")       # solo un attacco in guerra
        self.assertEqual(lv1["#A"]["level"], "very_active")
        self.assertEqual(lv1["#B"]["level"], "active")
        self.assertEqual((lv["#A"]["don"], lv["#A"]["rec"]), (500, 300))
        # punteggio di stagione (contatori dell'ultimo snapshot), media pesata: #A è il migliore in donate e ricevute, 0 attacchi (peso 0.20 su 0.90 usati)
        self.assertAlmostEqual(lv["#A"]["score"], (0.50 + 0.20) / 0.90, places=3)
        self.assertEqual(lv["#A"]["points"]["don"], 10.0)
        self.assertEqual(lv["#A"]["points"]["war"], 1.0)
        self.assertEqual(lv["#C"]["points"]["don"], round(1 + 9 * 30 / 500, 1))
        # #E ha solo l'attacco: 0.20 / 0.90
        self.assertAlmostEqual(lv["#E"]["score"], 0.20 / 0.90, places=3)


class SeasonStartTest(unittest.TestCase):
    def test_last_monday_0500_utc(self):
        from datetime import datetime, timezone
        from coc_tracker.queries import season_start
        utc = timezone.utc
        self.assertEqual(season_start(datetime(2026, 12, 12, tzinfo=utc)), datetime(2026, 11, 30, 5, tzinfo=utc))
        self.assertEqual(season_start(datetime(2026, 11, 30, 4, tzinfo=utc)), datetime(2026, 10, 26, 5, tzinfo=utc))
        self.assertEqual(season_start(datetime(2027, 1, 5, tzinfo=utc)), datetime(2026, 12, 28, 5, tzinfo=utc))


class CwlIndexTest(unittest.TestCase):
    def test_index(self):
        from coc_tracker.queries import cwl_index
        mk = lambda tag, th, att, av, s3: {"tag": tag, "town_hall": th, "attacks": att, "available": av, "s3": s3}
        members = [mk("#A", 17, 2, 2, 2), mk("#B", 15, 1, 2, 0), mk("#C", 16, 0, 0, 0)]
        levels = {"#A": {"score": 0.8}, "#B": {"score": 0.4}, "#C": {"score": 0.0}}
        out = cwl_index(members, levels)
        self.assertEqual(out["#A"]["total"], 10.0)                      # massimo in tutto
        self.assertEqual(out["#A"]["rank"], 1)
        self.assertEqual(out["#B"]["points"]["reliability"], 5.5)       # 1 su 2
        self.assertEqual(out["#B"]["points"]["strength"], 1.0)          # TH più basso
        self.assertTrue(out["#C"]["partial"])                           # nessuna guerra
        self.assertIsNone(out["#C"]["points"]["efficacy"])
        self.assertEqual(out["#C"]["points"]["strength"], 5.5)
