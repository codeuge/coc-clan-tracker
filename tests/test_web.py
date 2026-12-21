import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer

from coc_tracker import db as dbmod
from coc_tracker.tracker import take_snapshot
from coc_tracker.web import make_handler
from tests.test_tracker import CLAN, FakeClient, attack, clan_payload, member, war_payload


class WebApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db_path = os.path.join(cls.tmp.name, "t.db")
        conn = dbmod.connect(cls.db_path)
        war = war_payload("inWar", our_attacks={"#A": [attack("#A", 1, 3, 100.0)]})
        raids = {"items": [{"state": "ongoing", "startTime": "20261211T070000.000Z",
                            "endTime": "20261214T070000.000Z", "capitalTotalLoot": 1000,
                            "raidsCompleted": 0, "totalAttacks": 3,
                            "members": [{"tag": "#A", "name": "Alice", "attacks": 3, "attackLimit": 5,
                                         "bonusAttackLimit": 1, "capitalResourcesLooted": 1000}]}]}
        from coc_tracker.tracker import utc_now_iso
        from datetime import datetime, timedelta, timezone
        now = datetime.now(timezone.utc)
        for i, hours in enumerate((200, 24, 1)):  # storico di ~8 giorni
            ts = (now - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
            ms = [member("#A", "Alice <b>", "leader", 10 + 20 * i), member("#B", "Bob")]
            take_snapshot(FakeClient(clan_payload(ms), war=war, raids=raids), conn, CLAN, now=ts)
        conn.close()
        cls.refresh_calls = 0

        def factory():
            cls.refresh_calls += 1
            ms = [member("#A", "Alice <b>", "leader", 99), member("#B", "Bob"), member("#C", "Carla")]
            return FakeClient(clan_payload(ms), war=war, raids=raids)

        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(cls.db_path, CLAN, factory))
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.tmp.cleanup()

    def get(self, path):
        with urllib.request.urlopen(self.base + path) as r:
            return r.status, r.headers.get("Content-Type"), r.read()

    def api(self, path):
        status, _, body = self.get(path)
        self.assertEqual(status, 200)
        return json.loads(body)

    def test_static_files(self):
        for path, ctype in (("/", "text/html"), ("/static/app.js", "javascript"), ("/static/style.css", "text/css")):
            status, ct, body = self.get(path)
            self.assertEqual(status, 200)
            self.assertIn(ctype, ct)
            self.assertTrue(body)

    def test_static_rejects_traversal(self):
        for path in ("/static/..%2f..%2fdb.py", "/static/../db.py", "/static/nope.js"):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                self.get(path)
            self.assertEqual(ctx.exception.code, 404)

    def test_overview(self):
        o = self.api("/api/overview?days=30&tz=60")
        self.assertEqual(o["clan"]["name"], "Test Clan")
        self.assertEqual(o["totals"]["donations"], 40)
        self.assertEqual(sum(d["donations"] for d in o["daily_donations"]), 40)
        self.assertEqual(o["live_war"]["state"], "inWar")
        self.assertEqual(len(o["live_missing"]), 2)  # Alice 1/2, Bob 0/2
        self.assertEqual(o["top_donors"][0]["tag"], "#A")

    def test_members_and_member(self):
        m = self.api("/api/members?days=30")
        self.assertEqual({x["tag"] for x in m["members"]}, {"#A", "#B"})
        bob = next(x for x in m["members"] if x["tag"] == "#B")
        alice = next(x for x in m["members"] if x["tag"] == "#A")
        self.assertTrue(bob["inactive"])      # mai attivo in 8 giorni di storico
        self.assertFalse(alice["inactive"])   # ha donato nell'ultimo giorno

        a = self.api("/api/member/" + urllib.parse.quote("#A", safe="") + "?days=30")
        self.assertEqual(a["info"]["name"], "Alice <b>")
        self.assertEqual(len(a["series"]), 3)
        self.assertEqual(a["wars"][0]["attacks"][0]["stars"], 3)
        self.assertEqual(a["raids"][0]["loot"], 1000)

    def test_wars_and_war(self):
        w = self.api("/api/wars")
        self.assertEqual(len(w["wars"]), 1)
        key = w["wars"][0]["war_key"]
        d = self.api("/api/war/" + urllib.parse.quote(key, safe=""))
        self.assertEqual([m["tag"] for m in d["lineup"]], ["#A", "#B"])
        self.assertEqual(d["lineup"][0]["stars"], 3)

    def test_raids_and_events(self):
        r = self.api("/api/raids")
        self.assertEqual(r["members"][0]["tag"], "#A")
        self.assertEqual([m["tag"] for m in r["not_raided"]], ["#B"])
        e = self.api("/api/events?days=30")
        self.assertEqual(e["events"], [])

    def test_font_served_as_woff2(self):
        status, ctype, body = self.get("/static/inter.woff2")
        self.assertEqual(status, 200)
        self.assertEqual(ctype, "font/woff2")
        self.assertEqual(body[:4], b"wOF2")

    def test_roster_route_without_file(self):
        self.assertEqual(self.api("/api/roster"), {"roster": {}, "published_at": None})

    def test_roster_route(self):
        from coc_tracker.roster import save_official
        roster_path = os.path.join(self.tmp.name, "cwl_roster.json")
        excluded_path = os.path.join(self.tmp.name, "excluded.txt")
        save_official(roster_path, {"#AAA": "t", "#BBB": "s"})
        with open(excluded_path, "w", encoding="utf-8") as f:
            f.write("#BBB\n")
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(
            self.db_path, CLAN, roster_path=roster_path, excluded_path=excluded_path))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            url = f"http://127.0.0.1:{httpd.server_address[1]}/api/roster"
            with urllib.request.urlopen(url) as r:
                body = json.loads(r.read())
        finally:
            httpd.shutdown()
            httpd.server_close()
        self.assertEqual(body["roster"], {"#AAA": "t"})
        self.assertIsNotNone(body["published_at"])

    def test_site_info(self):
        site = self.api("/api/site")
        self.assertEqual(site["keep_days"], 90)
        self.assertIn("contact", site)

    def test_unknown_member_is_404(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.get("/api/member/%23NOPE")
        self.assertEqual(ctx.exception.code, 404)


if __name__ == "__main__":
    unittest.main()


class RefreshTest(WebApiTest):
    """Il pulsante Aggiorna fa una nuova chiamata all'API e salva uno snapshot."""

    def post(self, headers):
        req = urllib.request.Request(self.base + "/api/refresh", method="POST", headers=headers, data=b"")
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_refresh_takes_a_snapshot(self):
        before = self.api("/api/overview")["snapshots"]
        calls = type(self).refresh_calls
        status, body = self.post({"X-Coc-Tracker": "1"})
        self.assertEqual((status, body["ok"], body["members"]), (200, True, 3))
        self.assertEqual(type(self).refresh_calls, calls + 1)
        self.assertEqual(self.api("/api/overview")["snapshots"], before + 1)
        names = {m["name"] for m in self.api("/api/members")["members"]}
        self.assertIn("Carla", names)

    def test_refresh_needs_the_interface_header(self):
        calls = type(self).refresh_calls
        status, _ = self.post({})
        self.assertEqual(status, 403)
        self.assertEqual(type(self).refresh_calls, calls)
