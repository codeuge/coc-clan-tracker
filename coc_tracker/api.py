"""Client minimale per l'API ufficiale di Clash of Clans (solo libreria standard)."""

import json
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_BASE_URL = "https://api.clashofclans.com/v1"


class ApiError(Exception):
    def __init__(self, status, reason, message):
        super().__init__(f"HTTP {status} {reason}: {message}")
        self.status = status
        self.reason = reason
        self.message = message


def normalize_tag(tag):
    """'abc123' / '#ABC123' / '#AbcI23' -> '#ABC123'. La O non esiste nei tag: è uno zero."""
    tag = tag.strip().upper().replace("O", "0")
    return tag if tag.startswith("#") else "#" + tag


def encode_tag(tag):
    return urllib.parse.quote(normalize_tag(tag), safe="")


class CocClient:
    def __init__(self, token, base_url=DEFAULT_BASE_URL, timeout=20):
        if not token:
            raise ValueError("Token API mancante (COC_API_TOKEN)")
        self.token = token
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _get(self, path, params=None):
        url = self.base_url + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(
            url,
            headers={"Authorization": f"Bearer {self.token}", "Accept": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as e:
            reason, message = "", ""
            try:
                body = json.loads(e.read().decode("utf-8"))
                reason = body.get("reason", "")
                message = body.get("message", "")
            except Exception:
                pass
            raise ApiError(e.code, reason, message) from None

    def clan(self, clan_tag):
        return self._get(f"/clans/{encode_tag(clan_tag)}")

    def current_war(self, clan_tag):
        return self._get(f"/clans/{encode_tag(clan_tag)}/currentwar")

    def league_group(self, clan_tag):
        return self._get(f"/clans/{encode_tag(clan_tag)}/currentwar/leaguegroup")

    def cwl_war(self, war_tag):
        return self._get(f"/clanwarleagues/wars/{encode_tag(war_tag)}")

    def capital_raid_seasons(self, clan_tag, limit=2):
        return self._get(f"/clans/{encode_tag(clan_tag)}/capitalraidseasons", {"limit": limit})

    def war_log(self, clan_tag, limit=20):
        return self._get(f"/clans/{encode_tag(clan_tag)}/warlog", {"limit": limit})
