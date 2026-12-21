"""Schema SQLite dello storico."""

import os
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS clan_snapshots (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    taken_at        TEXT NOT NULL,
    clan_tag        TEXT NOT NULL,
    name            TEXT,
    level           INTEGER,
    points          INTEGER,
    members_count   INTEGER,
    war_wins        INTEGER,
    war_losses      INTEGER,
    war_ties        INTEGER,
    war_win_streak  INTEGER,
    war_league      TEXT,
    capital_league  TEXT,
    badge_url       TEXT
);
CREATE INDEX IF NOT EXISTS idx_clan_snapshots ON clan_snapshots(clan_tag, taken_at);

CREATE TABLE IF NOT EXISTS member_snapshots (
    snapshot_id         INTEGER NOT NULL REFERENCES clan_snapshots(id),
    tag                 TEXT NOT NULL,
    name                TEXT,
    role                TEXT,
    exp_level           INTEGER,
    town_hall           INTEGER,
    trophies            INTEGER,
    builder_trophies    INTEGER,
    donations           INTEGER,
    donations_received  INTEGER,
    PRIMARY KEY (snapshot_id, tag)
);
CREATE INDEX IF NOT EXISTS idx_member_snapshots_tag ON member_snapshots(tag);

CREATE TABLE IF NOT EXISTS members (
    clan_tag    TEXT NOT NULL,
    tag         TEXT NOT NULL,
    name        TEXT,
    role        TEXT,
    first_seen  TEXT,
    last_seen   TEXT,
    in_clan     INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (clan_tag, tag)
);

CREATE TABLE IF NOT EXISTS events (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    clan_tag  TEXT NOT NULL,
    ts        TEXT NOT NULL,
    type      TEXT NOT NULL,
    tag       TEXT,
    name      TEXT,
    detail    TEXT
);
CREATE INDEX IF NOT EXISTS idx_events ON events(clan_tag, ts);

CREATE TABLE IF NOT EXISTS wars (
    war_key               TEXT PRIMARY KEY,
    clan_tag              TEXT NOT NULL,
    war_type              TEXT NOT NULL,      -- 'regular' | 'cwl'
    war_tag               TEXT,               -- solo CWL
    state                 TEXT,
    team_size             INTEGER,
    attacks_per_member    INTEGER,
    preparation_start     TEXT,
    start_time            TEXT,
    end_time              TEXT,
    opponent_tag          TEXT,
    opponent_name         TEXT,
    clan_stars            INTEGER,
    clan_destruction      REAL,
    clan_attacks          INTEGER,
    opponent_stars        INTEGER,
    opponent_destruction  REAL,
    opponent_attacks      INTEGER,
    result                TEXT,               -- 'win' | 'lose' | 'tie' | NULL
    updated_at            TEXT,
    partial               INTEGER NOT NULL DEFAULT 0  -- 1 = attacchi dei singoli incompleti (guerra presa dal registro)
);

CREATE TABLE IF NOT EXISTS war_members (
    war_key       TEXT NOT NULL,
    tag           TEXT NOT NULL,
    name          TEXT,
    map_position  INTEGER,
    town_hall     INTEGER,
    attacks_used  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (war_key, tag)
);

CREATE TABLE IF NOT EXISTS war_attacks (
    war_key        TEXT NOT NULL,
    attacker_tag   TEXT NOT NULL,
    defender_tag   TEXT,
    stars          INTEGER,
    destruction    REAL,
    attack_order   INTEGER NOT NULL,
    duration       INTEGER,
    first_seen     TEXT,               -- primo snapshot in cui compare: indica quando ha giocato
    PRIMARY KEY (war_key, attacker_tag, attack_order)
);

-- Schieramento avversario: serve per il TH dei bersagli
CREATE TABLE IF NOT EXISTS war_opponents (
    war_key       TEXT NOT NULL,
    tag           TEXT NOT NULL,
    name          TEXT,
    map_position  INTEGER,
    town_hall     INTEGER,
    PRIMARY KEY (war_key, tag)
);

-- War tag CWL già visti: evita di riscaricare le guerre degli altri clan del gruppo
CREATE TABLE IF NOT EXISTS cwl_seen (
    war_tag  TEXT PRIMARY KEY,
    ours     INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS raid_seasons (
    clan_tag             TEXT NOT NULL,
    start_time           TEXT NOT NULL,
    end_time             TEXT,
    state                TEXT,
    capital_total_loot   INTEGER,
    raids_completed      INTEGER,
    total_attacks        INTEGER,
    districts_destroyed  INTEGER,
    offensive_reward     INTEGER,
    defensive_reward     INTEGER,
    PRIMARY KEY (clan_tag, start_time)
);

CREATE TABLE IF NOT EXISTS raid_members (
    clan_tag            TEXT NOT NULL,
    start_time          TEXT NOT NULL,
    tag                 TEXT NOT NULL,
    name                TEXT,
    attacks             INTEGER,
    attack_limit        INTEGER,
    bonus_attack_limit  INTEGER,
    loot                INTEGER,
    PRIMARY KEY (clan_tag, start_time, tag)
);
"""


def connect(path):
    if path != ":memory:":
        folder = os.path.dirname(os.path.abspath(path))
        os.makedirs(folder, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    if path != ":memory:":
        # WAL: l'interfaccia web può leggere mentre lo snapshot scrive
        conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


def _migrate(conn):
    """Aggiunge le colonne nate dopo la creazione di un database esistente."""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(war_attacks)")}
    if "first_seen" not in cols:
        conn.execute("ALTER TABLE war_attacks ADD COLUMN first_seen TEXT")
        conn.commit()
    if "partial" not in {r["name"] for r in conn.execute("PRAGMA table_info(wars)")}:
        conn.execute("ALTER TABLE wars ADD COLUMN partial INTEGER NOT NULL DEFAULT 0")
        conn.commit()
