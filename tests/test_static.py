import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from coc_tracker import db as dbmod
from coc_tracker import queries
from coc_tracker.privacy import load_excluded, purge
from coc_tracker.static_site import export_site, rome_offset_minutes, safe_name
from coc_tracker.tracker import take_snapshot
from tests.test_tracker import CLAN, FakeClient, attack, clan_payload, member, war_payload

BADGE = "https://api-assets.clashofclans.com/badges/200/x.png"
RAIDS = {"items": [{"state": "ended", "startTime": "20261211T070000.000Z", "endTime": "20261214T070000.000Z",
                    "capitalTotalLoot": 1000, "raidsCompleted": 1, "totalAttacks": 3,
                    "members": [{"tag": "#A", "name": "Alice", "attacks": 3, "attackLimit": 5,
                                 "bonusAttackLimit": 1, "capitalResourcesLooted": 1000},
                                {"tag": "#B", "name": "Bob", "attacks": 2, "attackLimit": 5,
                                 "bonusAttackLimit": 1, "capitalResourcesLooted": 500}]}]}


def ts(hours_ago):
    return (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_db(hours=(24, 1)):
    conn = dbmod.connect(":memory:")
    war = war_payload("warEnded", our_attacks={"#A": [attack("#A", 1, 3, 100.0)], "#B": [attack("#B", 2, 2, 80.0)]})
    for i, h in enumerate(hours):
        payload = clan_payload([member("#A", "Alice", "leader", 10 + 20 * i), member("#B", "Bob", donations=5 * i)])
        payload["badgeUrls"] = {"medium": BADGE, "large": BADGE, "small": BADGE}
        take_snapshot(FakeClient(payload, war=war, raids=RAIDS), conn, CLAN, now=ts(h))
    return conn


class HelpersTest(unittest.TestCase):
    def test_safe_name(self):
        self.assertEqual(safe_name("#2PP|2026-12-10T20:21:15Z"), "_2PP_2026-12-10T20_21_15Z")

    def test_rome_offset(self):
        self.assertEqual(rome_offset_minutes(datetime(2026, 1, 15, tzinfo=timezone.utc)), 60)
        self.assertEqual(rome_offset_minutes(datetime(2026, 7, 15, tzinfo=timezone.utc)), 120)
        # ora legale 2026: dal 29 marzo 01:00 UTC al 25 ottobre 01:00 UTC
        self.assertEqual(rome_offset_minutes(datetime(2026, 3, 29, 0, 59, tzinfo=timezone.utc)), 60)
        self.assertEqual(rome_offset_minutes(datetime(2026, 3, 29, 1, 0, tzinfo=timezone.utc)), 120)
        self.assertEqual(rome_offset_minutes(datetime(2026, 10, 25, 1, 0, tzinfo=timezone.utc)), 60)

    def test_load_excluded(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "excluded.txt")
            with open(p, "w", encoding="utf-8") as f:
                f.write("# commento\n#a  \n\nq0o # altro\n")
            self.assertEqual(load_excluded(p), {"#A", "#Q00"})
            self.assertEqual(load_excluded(os.path.join(d, "manca.txt")), set())


class ExportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = build_db()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = cls.tmp.name
        cls.result = export_site(cls.conn, CLAN, cls.out, fetch=lambda url: b"PNG", contact="admin@example.org")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def read(self, *parts):
        with open(os.path.join(self.out, *parts), encoding="utf-8") as f:
            return f.read()

    def data(self, *parts):
        return json.loads(self.read("data", *parts))

    def test_index_is_static_and_not_indexed(self):
        html = self.read("index.html")
        self.assertIn("data-static", html)
        self.assertIn('name="robots" content="noindex', html)
        self.assertNotIn('"/static/', html)   # percorsi relativi: il sito vive in una sottocartella
        self.assertTrue(os.path.isfile(os.path.join(self.out, "static", "app.js")))
        self.assertIn("Disallow: /", self.read("robots.txt"))
        self.assertTrue(os.path.isfile(os.path.join(self.out, ".nojekyll")))

    def test_json_matches_queries(self):
        tz = self.result["tz"]
        for days in (7, 30, 90):
            got = self.data(f"members-{days}.json")
            want = json.loads(json.dumps(queries.members(self.conn, CLAN, days, 10, tz), ensure_ascii=False))
            got.pop("now"), want.pop("now")   # "adesso" può scattare di un secondo tra le due letture
            self.assertEqual(got, want)
            self.assertIn("members", self.data(f"stats-{days}.json"))
            self.assertIn("events", self.data(f"events-{days}.json"))
            self.assertEqual(self.data("member", f"_A-{days}.json")["info"]["tag"], "#A")
        wars = self.data("wars.json")["wars"]
        self.assertEqual(len(wars), 1)
        self.assertEqual(len(self.data("war", safe_name(wars[0]["war_key"]) + ".json")["lineup"]), 2)
        raids = self.data("raids.json")
        self.assertEqual(raids["selected"], "2026-12-11T07:00:00Z")
        self.assertEqual(self.data("raids", safe_name("2026-12-11T07:00:00Z") + ".json")["selected"],
                         "2026-12-11T07:00:00Z")

    def test_site_info(self):
        site = self.data("site.json")
        self.assertEqual(site["contact"], "admin@example.org")
        self.assertEqual(site["keep_days"], 90)
        self.assertIn("generated_at", site)

    def test_font_is_local(self):
        with open(os.path.join(self.out, "static", "inter.woff2"), "rb") as f:
            self.assertEqual(f.read(4), b"wOF2")
        self.assertIn("SIL OPEN FONT LICENSE", self.read("static", "inter-LICENSE.txt").upper())

    def test_roster_written(self):
        self.assertEqual(self.data("roster.json"), {"roster": {}, "published_at": None})
        official = {"roster": {"#AAA": "t"}, "published_at": "2026-12-21T10:00:00Z"}
        with tempfile.TemporaryDirectory() as out:
            export_site(self.conn, CLAN, out, fetch=lambda url: b"PNG", official=official)
            with open(os.path.join(out, "data", "roster.json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f), official)

    def test_badge_is_local_and_no_third_party_urls(self):
        with open(os.path.join(self.out, "static", "badge.png"), "rb") as f:
            self.assertEqual(f.read(), b"PNG")
        self.assertEqual(self.data("overview-30.json")["clan"]["badge_url"], "static/badge.png")
        # favicon = stemma del clan, copia locale
        self.assertIn('<link rel="icon" type="image/png" href="static/badge.png">', self.read("index.html"))
        for root, _, files in os.walk(os.path.join(self.out, "data")):
            for name in files:
                with open(os.path.join(root, name), encoding="utf-8") as f:
                    self.assertNotIn("clashofclans.com", f.read(), name)

    def test_badge_download_failure_drops_badge(self):
        def boom(url):
            raise OSError("offline")
        with tempfile.TemporaryDirectory() as d:
            export_site(self.conn, CLAN, d, fetch=boom)
            with open(os.path.join(d, "data", "overview-30.json"), encoding="utf-8") as f:
                self.assertIsNone(json.load(f)["clan"]["badge_url"])
            self.assertFalse(os.path.exists(os.path.join(d, "static", "badge.png")))
            with open(os.path.join(d, "index.html"), encoding="utf-8") as f:
                self.assertNotIn('rel="icon"', f.read())

    def test_reexport_removes_stale_files(self):
        with tempfile.TemporaryDirectory() as d:
            stale = os.path.join(d, "data", "member", "_OLD-30.json")
            os.makedirs(os.path.dirname(stale))
            open(stale, "w").close()
            export_site(self.conn, CLAN, d, fetch=lambda url: b"PNG")
            self.assertFalse(os.path.exists(stale))


class PurgeTest(unittest.TestCase):
    def count(self, conn, sql, *args):
        return conn.execute(sql, args).fetchone()[0]

    def test_removes_old_data(self):
        # date fisse dei dati di prova: guerra finita il 3/12/2026, raid finito il 14/12/2026
        now = datetime.now(timezone.utc)
        war_age = (now - datetime(2026, 12, 3, 10, tzinfo=timezone.utc)).days
        raid_age = (now - datetime(2026, 12, 14, 7, tzinfo=timezone.utc)).days
        conn = build_db(hours=(24 * (war_age + 120), 24, 1))
        purge(conn, CLAN, keep_days=war_age + 90)
        self.assertEqual(self.count(conn, "SELECT COUNT(*) FROM clan_snapshots"), 2)
        self.assertEqual(self.count(conn, "SELECT COUNT(*) FROM member_snapshots WHERE snapshot_id NOT IN "
                                          "(SELECT id FROM clan_snapshots)"), 0)
        self.assertEqual(self.count(conn, "SELECT COUNT(*) FROM wars"), 1)
        purge(conn, CLAN, keep_days=war_age - 1)                              # ora la guerra è troppo vecchia
        self.assertEqual(self.count(conn, "SELECT COUNT(*) FROM wars"), 0)
        self.assertEqual(self.count(conn, "SELECT COUNT(*) FROM war_members"), 0)
        self.assertEqual(self.count(conn, "SELECT COUNT(*) FROM war_attacks"), 0)
        self.assertEqual(self.count(conn, "SELECT COUNT(*) FROM raid_seasons"), 1)  # il raid è più recente
        purge(conn, CLAN, keep_days=raid_age - 1)
        self.assertEqual(self.count(conn, "SELECT COUNT(*) FROM raid_seasons"), 0)
        self.assertEqual(self.count(conn, "SELECT COUNT(*) FROM raid_members"), 0)
        self.assertEqual(self.count(conn, "SELECT COUNT(*) FROM members"), 2)  # visti ieri: restano

    def test_removes_former_members_not_seen_recently(self):
        conn = build_db(hours=(24 * 120,))
        take_snapshot(FakeClient(clan_payload([member("#A", "Alice", "leader")])), conn, CLAN, now=ts(1))
        purge(conn, CLAN, keep_days=90)
        self.assertEqual([r[0] for r in conn.execute("SELECT tag FROM members")], ["#A"])
        self.assertEqual(self.count(conn, "SELECT COUNT(*) FROM events WHERE tag = '#B'"), 0)

    def test_excluded_player_is_erased(self):
        conn = build_db()
        purge(conn, CLAN, keep_days=90, excluded={"#B"})
        for table, col in (("members", "tag"), ("member_snapshots", "tag"), ("war_members", "tag"),
                           ("war_attacks", "attacker_tag"), ("raid_members", "tag"), ("events", "tag")):
            self.assertEqual(self.count(conn, f"SELECT COUNT(*) FROM {table} WHERE {col} = '#B'"), 0, table)
        self.assertEqual(self.count(conn, "SELECT COUNT(*) FROM members WHERE tag = '#A'"), 1)
        self.assertNotIn("#B", {m["tag"] for m in queries.members(conn, CLAN)["members"]})


if __name__ == "__main__":
    unittest.main()
