import os
import tempfile
import unittest

from coc_tracker import db as dbmod
from coc_tracker.api import ApiError, encode_tag, normalize_tag
from coc_tracker.report import build_report, donation_delta, render_html, write_report
from coc_tracker.tracker import parse_api_time, record_clan, record_war, take_snapshot

CLAN = "#2PP"


def member(tag, name, role="member", donations=0, received=0, trophies=3000, exp=150):
    return {"tag": tag, "name": name, "role": role, "expLevel": exp, "townHallLevel": 15,
            "trophies": trophies, "builderBaseTrophies": 2000, "donations": donations,
            "donationsReceived": received}


def clan_payload(members):
    return {"tag": CLAN, "name": "Test Clan", "clanLevel": 20, "clanPoints": 40000,
            "members": len(members), "warWins": 100, "warLosses": 20, "warTies": 3,
            "warWinStreak": 4, "warLeague": {"name": "Crystal League I"},
            "isWarLogPublic": True, "memberList": members}


def war_payload(state, our_side="clan", our_attacks=None):
    our_attacks = our_attacks or {}
    us_members = [
        {"tag": "#A", "name": "Alice", "mapPosition": 1, "townhallLevel": 15,
         "attacks": our_attacks.get("#A", [])},
        {"tag": "#B", "name": "Bob", "mapPosition": 2, "townhallLevel": 14,
         "attacks": our_attacks.get("#B", [])},
    ]
    us = {"tag": CLAN, "name": "Test Clan", "stars": 5, "destructionPercentage": 90.0,
          "attacks": sum(len(v) for v in our_attacks.values()), "members": us_members}
    them = {"tag": "#OPP", "name": "Rivali", "stars": 3, "destructionPercentage": 70.0,
            "attacks": 3, "members": []}
    sides = {"clan": us, "opponent": them} if our_side == "clan" else {"clan": them, "opponent": us}
    return {"state": state, "teamSize": 2, "attacksPerMember": 2,
            "preparationStartTime": "20261201T100000.000Z", "startTime": "20261202T100000.000Z",
            "endTime": "20261203T100000.000Z", **sides}


def attack(attacker, order, stars, destr):
    return {"attackerTag": attacker, "defenderTag": "#X", "stars": stars,
            "destructionPercentage": destr, "order": order, "duration": 120}


class FakeClient:
    def __init__(self, clan, war=None, war_error=None, group=None, cwl_wars=None, raids=None,
                 war_log=None, war_log_error=None):
        self._clan, self._war, self._war_error = clan, war, war_error
        self._group, self._cwl_wars, self._raids = group, cwl_wars or {}, raids
        self._war_log, self._war_log_error = war_log, war_log_error
        self.cwl_calls = []
        self.war_log_calls = 0

    def clan(self, tag):
        return self._clan

    def current_war(self, tag):
        if self._war_error:
            raise self._war_error
        return self._war or {"state": "notInWar"}

    def league_group(self, tag):
        if self._group is None:
            raise ApiError(404, "notFound", "")
        return self._group

    def cwl_war(self, war_tag):
        self.cwl_calls.append(war_tag)
        return self._cwl_wars[war_tag]

    def capital_raid_seasons(self, tag, limit=2):
        return self._raids or {"items": []}

    def war_log(self, tag, limit=20):
        self.war_log_calls += 1
        if self._war_log_error:
            raise self._war_log_error
        return {"items": self._war_log or []}


class HelpersTest(unittest.TestCase):
    def test_tags(self):
        self.assertEqual(normalize_tag(" 2pp "), "#2PP")
        self.assertEqual(normalize_tag("#Q0O"), "#Q00")
        self.assertEqual(encode_tag("#2PP"), "%232PP")

    def test_parse_api_time(self):
        self.assertEqual(parse_api_time("20261201T100000.000Z"), "2026-12-01T10:00:00Z")
        self.assertIsNone(parse_api_time(None))

    def test_donation_delta_handles_season_reset(self):
        # 100 -> 150 (+50), reset a 0 (+0) -> 30 (+30) -> 30 (+0)
        self.assertEqual(donation_delta([100, 150, 0, 30, 30]), 80)
        # reset non osservato a zero: 500 -> 20 conta 20
        self.assertEqual(donation_delta([400, 500, 20]), 120)
        self.assertEqual(donation_delta([None, 5, None, 9]), 4)


class MembershipTest(unittest.TestCase):
    def setUp(self):
        self.db = dbmod.connect(":memory:")

    def test_first_snapshot_is_baseline_without_events(self):
        _, events = record_clan(self.db, clan_payload([member("#A", "Alice"), member("#B", "Bob")]),
                                "2026-12-01T00:00:00Z")
        self.assertEqual(events, [])

    def test_join_leave_role_and_name_changes(self):
        record_clan(self.db, clan_payload([member("#A", "Alice"), member("#B", "Bob")]), "2026-12-01T00:00:00Z")
        _, events = record_clan(
            self.db,
            clan_payload([member("#A", "Alicia", role="admin"), member("#C", "Carl")]),
            "2026-12-01T01:00:00Z",
        )
        kinds = sorted((e[0], e[1]) for e in events)
        self.assertEqual(kinds, [("join", "#C"), ("leave", "#B"), ("name_change", "#A"), ("role_change", "#A")])
        role = next(e for e in events if e[0] == "role_change")
        self.assertEqual(role[3], "Membro → Anziano")

        # Bob rientra
        _, events = record_clan(
            self.db,
            clan_payload([member("#A", "Alicia", role="admin"), member("#B", "Bob"), member("#C", "Carl")]),
            "2026-12-01T02:00:00Z",
        )
        self.assertEqual([(e[0], e[1], e[3]) for e in events], [("join", "#B", "rientrato")])


class WarTest(unittest.TestCase):
    def setUp(self):
        self.db = dbmod.connect(":memory:")

    def test_records_war_from_either_side(self):
        for side in ("clan", "opponent"):
            db = dbmod.connect(":memory:")
            key = record_war(db, war_payload("warEnded", side, {"#A": [attack("#A", 1, 3, 100.0)]}),
                             CLAN, "regular", "now")
            row = db.execute("SELECT * FROM wars WHERE war_key = ?", (key,)).fetchone()
            self.assertEqual(row["opponent_name"], "Rivali")
            self.assertEqual(row["clan_stars"], 5)
            self.assertEqual(row["result"], "win")

    def test_ignores_not_in_war_and_foreign_wars(self):
        self.assertIsNone(record_war(self.db, {"state": "notInWar"}, CLAN, "regular", "now"))
        war = war_payload("inWar")
        war["clan"]["tag"] = "#OTHER"
        self.assertIsNone(record_war(self.db, war, CLAN, "cwl", "now"))

    def test_updates_are_idempotent(self):
        w1 = war_payload("inWar", our_attacks={"#A": [attack("#A", 1, 2, 80.0)]})
        w2 = war_payload("warEnded", our_attacks={"#A": [attack("#A", 1, 2, 80.0), attack("#A", 3, 3, 100.0)]})
        record_war(self.db, w1, CLAN, "regular", "t1")
        record_war(self.db, w2, CLAN, "regular", "t2")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM wars").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM war_attacks").fetchone()[0], 2)
        used = dict(self.db.execute("SELECT tag, attacks_used FROM war_members").fetchall())
        self.assertEqual(used, {"#A": 2, "#B": 0})


class SnapshotAndReportTest(unittest.TestCase):
    def test_full_flow(self):
        db = dbmod.connect(":memory:")
        raids = {"items": [{"state": "ended", "startTime": "20261204T070000.000Z",
                            "endTime": "20261207T070000.000Z", "capitalTotalLoot": 300000,
                            "raidsCompleted": 5, "totalAttacks": 120, "enemyDistrictsDestroyed": 40,
                            "offensiveReward": 900, "defensiveReward": 300,
                            "members": [{"tag": "#A", "name": "Alice", "attacks": 6, "attackLimit": 5,
                                         "bonusAttackLimit": 1, "capitalResourcesLooted": 25000}]}]}
        cwl_war = war_payload("warEnded", our_attacks={"#A": [attack("#A", 1, 3, 100.0)]})
        cwl_war["attacksPerMember"] = 1
        cwl_war["preparationStartTime"] = "20261208T100000.000Z"
        other_war = war_payload("warEnded")
        other_war["clan"]["tag"], other_war["opponent"]["tag"] = "#X1", "#X2"
        group = {"state": "inWar", "rounds": [{"warTags": ["#W1", "#W2"]}, {"warTags": ["#0"]}]}

        war = war_payload("warEnded", our_attacks={"#A": [attack("#A", 1, 3, 100.0), attack("#A", 2, 2, 85.0)],
                                                    "#B": [attack("#B", 1, 1, 50.0)]})
        snaps = [
            ([member("#A", "Alice", "leader", 100, 10), member("#B", "Bob", donations=5, received=50)],
             "2026-12-09T00:00:00Z"),
            ([member("#A", "Alice", "leader", 180, 10), member("#B", "Bob", donations=5, received=50)],
             "2026-12-10T00:00:00Z"),
            ([member("#A", "Alice", "leader", 200, 12), member("#C", "Carl")], "2026-12-11T00:00:00Z"),
        ]
        for i, (members, ts) in enumerate(snaps):
            client = FakeClient(clan_payload(members), war=war, group=group,
                                cwl_wars={"#W1": other_war, "#W2": cwl_war}, raids=raids)
            summary = take_snapshot(client, db, CLAN, now=ts)
            self.assertEqual(summary["warnings"], [])
            if i == 0:
                self.assertEqual(client.cwl_calls, ["#W1", "#W2"])
            else:
                # Guerra CWL già conclusa e salvata: nessuna nuova chiamata
                self.assertEqual(client.cwl_calls, [])

        data = build_report(db, CLAN, days=30, wars_n=10, now="2026-12-11T12:00:00Z")
        by_tag = {m["tag"]: m for m in data["members"]}
        self.assertEqual(set(by_tag), {"#A", "#C"})
        a = by_tag["#A"]
        self.assertEqual(a["don_window"], 100)
        self.assertEqual(a["last_activity"], "2026-12-11T00:00:00Z")
        self.assertEqual((a["wars"], a["attacks_used"], a["attacks_avail"], a["stars"]), (2, 3, 3, 8))
        self.assertEqual(a["raid_loot"], 25000)
        self.assertIsNone(by_tag["#C"]["last_activity"])
        self.assertEqual(sorted(e["type"] for e in data["events"]), ["join", "leave"])
        self.assertEqual({w["war_type"] for w in data["wars"]}, {"regular", "cwl"})

        html = render_html(data)
        self.assertIn("Test Clan", html)
        self.assertIn("Alice", html)

        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "r.html")
            write_report(db, CLAN, out)
            self.assertTrue(os.path.getsize(out) > 1000)

    def test_private_war_log_is_a_warning(self):
        db = dbmod.connect(":memory:")
        client = FakeClient(clan_payload([member("#A", "Alice")]),
                            war_error=ApiError(403, "accessDenied", "private"))
        summary = take_snapshot(client, db, CLAN, now="2026-12-11T00:00:00Z")
        self.assertEqual(len(summary["warnings"]), 1)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM clan_snapshots").fetchone()[0], 1)



class StaleWarTest(unittest.TestCase):
    """Una guerra vista "in corso" e mai più vista finire (snapshot saltati) va chiusa col registro guerre."""

    # Nel registro l'ora di fine può differire di un secondo da quella della guerra in corso.
    LOG_ITEM = {"result": "lose", "endTime": "20261203T100001.000Z", "teamSize": 2, "attacksPerMember": 2,
                "clan": {"tag": CLAN, "stars": 4, "destructionPercentage": 81.5, "attacks": 4},
                "opponent": {"tag": "#OPP", "name": "Rivali", "stars": 6, "destructionPercentage": 100.0}}

    def setUp(self):
        self.db = dbmod.connect(":memory:")
        self.clan = clan_payload([member("#A", "Alice")])
        take_snapshot(FakeClient(self.clan, war=war_payload("inWar")), self.db, CLAN, now="2026-12-02T12:00:00Z")

    def war(self):
        return self.db.execute("SELECT state, result, clan_stars, clan_destruction, clan_attacks, "
                               "opponent_stars, opponent_destruction, partial FROM wars "
                               "WHERE opponent_tag = '#OPP'").fetchone()

    def test_stale_war_closed_from_war_log(self):
        client = FakeClient(self.clan, war_log=[self.LOG_ITEM])
        take_snapshot(client, self.db, CLAN, now="2026-12-05T00:00:00Z")
        w = self.war()
        self.assertEqual((w["state"], w["result"]), ("warEnded", "lose"))
        self.assertEqual((w["clan_stars"], w["clan_destruction"], w["clan_attacks"]), (4, 81.5, 4))
        self.assertEqual((w["opponent_stars"], w["opponent_destruction"]), (6, 100.0))

    def test_log_entry_of_another_opponent_is_not_used(self):
        other = {**self.LOG_ITEM, "opponent": {**self.LOG_ITEM["opponent"], "tag": "#ALTRO"}}
        take_snapshot(FakeClient(self.clan, war_log=[other]), self.db, CLAN, now="2026-12-05T00:00:00Z")
        self.assertEqual((self.war()["state"], self.war()["result"]), ("warEnded", None))

    def test_stale_war_missing_from_log_ends_without_result(self):
        take_snapshot(FakeClient(self.clan, war_log=[]), self.db, CLAN, now="2026-12-05T00:00:00Z")
        w = self.war()
        self.assertEqual((w["state"], w["result"]), ("warEnded", None))

    def test_war_log_error_keeps_war_and_warns(self):
        client = FakeClient(self.clan, war_log_error=ApiError(500, "serverError", "boom"))
        summary = take_snapshot(client, self.db, CLAN, now="2026-12-05T00:00:00Z")
        self.assertEqual(self.war()["state"], "inWar")  # si riprova al prossimo snapshot
        self.assertTrue(any("Registro guerre" in w for w in summary["warnings"]))

    def test_war_just_reported_in_progress_is_not_closed(self):
        client = FakeClient(self.clan, war=war_payload("inWar"), war_log=[])
        take_snapshot(client, self.db, CLAN, now="2026-12-05T00:00:00Z")  # orologi sfasati
        self.assertEqual(self.war()["state"], "inWar")

    def test_closed_war_is_partial_when_log_has_more_attacks(self):
        # visti 0 attacchi, il registro ne conta 4: il dettaglio per giocatore è incompleto
        take_snapshot(FakeClient(self.clan, war_log=[self.LOG_ITEM]), self.db, CLAN, now="2026-12-05T00:00:00Z")
        self.assertEqual(self.war()["partial"], 1)

    def test_closed_war_is_complete_when_all_attacks_were_seen(self):
        item = {**self.LOG_ITEM, "clan": {**self.LOG_ITEM["clan"], "attacks": 0}}
        take_snapshot(FakeClient(self.clan, war_log=[item]), self.db, CLAN, now="2026-12-05T00:00:00Z")
        self.assertEqual(self.war()["partial"], 0)

    def test_war_missing_from_log_is_partial(self):
        take_snapshot(FakeClient(self.clan, war_log=[]), self.db, CLAN, now="2026-12-05T00:00:00Z")
        self.assertEqual(self.war()["partial"], 1)

    NEW_ITEM = {"result": "win", "endTime": "20261205T100000.000Z", "teamSize": 15, "attacksPerMember": 2,
                "clan": {"tag": CLAN, "stars": 45, "destructionPercentage": 100.0, "attacks": 28},
                "opponent": {"tag": "#NEW", "name": "Nuovi", "stars": 30, "destructionPercentage": 88.0}}

    def test_wars_missed_by_the_tracker_are_imported_from_log(self):
        take_snapshot(FakeClient(self.clan, war_log=[self.LOG_ITEM, self.NEW_ITEM]), self.db, CLAN,
                      now="2026-12-06T00:00:00Z")
        w = self.db.execute("SELECT * FROM wars WHERE opponent_tag = '#NEW'").fetchone()
        self.assertEqual((w["war_type"], w["state"], w["result"], w["partial"]), ("regular", "warEnded", "win", 1))
        self.assertEqual((w["opponent_name"], w["team_size"], w["attacks_per_member"]), ("Nuovi", 15, 2))
        self.assertEqual((w["clan_stars"], w["clan_destruction"], w["clan_attacks"]), (45, 100.0, 28))
        self.assertEqual((w["opponent_stars"], w["opponent_destruction"]), (30, 88.0))
        self.assertEqual((w["start_time"], w["end_time"]), ("2026-12-04T10:00:00Z", "2026-12-05T10:00:00Z"))
        # la guerra già nota non viene duplicata, neanche ripetendo lo snapshot
        take_snapshot(FakeClient(self.clan, war_log=[self.LOG_ITEM, self.NEW_ITEM]), self.db, CLAN,
                      now="2026-12-06T00:30:00Z")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM wars").fetchone()[0], 2)

    def test_log_wars_before_tracking_and_cwl_entries_are_not_imported(self):
        before = {**self.NEW_ITEM, "endTime": "20261125T100000.000Z", "opponent": {**self.NEW_ITEM["opponent"], "tag": "#OLD"}}
        cwl = {"endTime": "20261205T100000.000Z", "teamSize": 15, "attacksPerMember": 1,
               "clan": {"tag": CLAN, "stars": 300, "destructionPercentage": 600.0, "attacks": 100}, "opponent": {}}
        take_snapshot(FakeClient(self.clan, war_log=[self.LOG_ITEM, before, cwl]), self.db, CLAN,
                      now="2026-12-06T00:00:00Z")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM wars").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
