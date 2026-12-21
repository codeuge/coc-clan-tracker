import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
from urllib.parse import quote

from coc_tracker import cli
from coc_tracker.roster import decode_roster, official_payload, save_official

EMPTY = {"roster": {}, "published_at": None}
NOW = datetime(2026, 12, 21, 10, 0, 0, tzinfo=timezone.utc)


class DecodeTest(unittest.TestCase):
    def test_decode_full_link(self):
        link = "https://diabolik-cwl.it/#/cwl/roster/" + quote("t:#AAA,#BBB|s:#CCC|c:#DDD", safe="")
        self.assertEqual(decode_roster(link), {"#AAA": "t", "#BBB": "t", "#CCC": "s", "#DDD": "c"})

    def test_decode_code_only_and_messy_input(self):
        self.assertEqual(decode_roster('  "t:#aaa|x:#ZZZ|c:"  '), {"#AAA": "t"})


class OfficialTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "cwl_roster.json")

    def tearDown(self):
        self.dir.cleanup()

    def test_save_and_payload(self):
        save_official(self.path, {"#AAA": "t"}, now=NOW)
        self.assertEqual(official_payload(self.path, now=NOW),
                         {"roster": {"#AAA": "t"}, "published_at": "2026-12-21T10:00:00Z"})

    def test_payload_filters_excluded(self):
        save_official(self.path, {"#AAA": "t", "#BBB": "s"}, now=NOW)
        self.assertEqual(official_payload(self.path, excluded={"#AAA"}, now=NOW)["roster"], {"#BBB": "s"})

    def test_payload_expired(self):
        save_official(self.path, {"#AAA": "t"}, now=NOW)
        self.assertEqual(official_payload(self.path, keep_days=90, now=NOW + timedelta(days=91)), EMPTY)

    def test_payload_missing_or_corrupt(self):
        self.assertEqual(official_payload(self.path, now=NOW), EMPTY)
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{non json")
        self.assertEqual(official_payload(self.path, now=NOW), EMPTY)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"roster": {"#AAA": "x", "#BBB": "c"}, "published_at": "2026-12-21T10:00:00Z"}, f)
        self.assertEqual(official_payload(self.path, now=NOW)["roster"], {"#BBB": "c"})


class CliTest(unittest.TestCase):
    def test_cli_set_and_clear(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"COC_CLAN_TAG": ""}), \
                mock.patch("coc_tracker.cli.load_dotenv"):
            p = os.path.join(d, "cwl_roster.json")
            cli.main(["roster", "set", "t:#AAA", "--file", p])
            with open(p, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["roster"], {"#AAA": "t"})
            with self.assertRaises(SystemExit) as cm:
                cli.main(["roster", "set", "|||", "--file", p])
            self.assertNotIn(cm.exception.code, (0, None))
            with open(p, encoding="utf-8") as f:
                self.assertEqual(json.load(f)["roster"], {"#AAA": "t"})
            cli.main(["roster", "clear", "--file", p])
            self.assertFalse(os.path.exists(p))
            cli.main(["roster", "clear", "--file", p])


if __name__ == "__main__":
    unittest.main()
