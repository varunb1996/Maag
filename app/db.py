"""SQLite schema, seed data and small helpers.

Times are stored as naive ISO strings in shed-local time (IST, which has
no daylight saving), so "today" and "this week" are simple string ranges.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
SAMPLE_TRANSCRIPT = "(sample data)"

SCHEMA = """
CREATE TABLE IF NOT EXISTS weavers (
    id             INTEGER PRIMARY KEY,
    name           TEXT NOT NULL UNIQUE,     -- canonical, matches parser output
    display_name   TEXT NOT NULL,            -- spoken / shown, in Devanagari
    language_group TEXT NOT NULL             -- mr, mr+hi, mr+en, hi
);
CREATE TABLE IF NOT EXISTS looms (
    id        INTEGER PRIMARY KEY,
    number    INTEGER NOT NULL UNIQUE,
    weaver_id INTEGER REFERENCES weavers(id)
);
CREATE TABLE IF NOT EXISTS entries (
    id         INTEGER PRIMARY KEY,
    type       TEXT NOT NULL CHECK (type IN ('output', 'stop', 'start')),
    loom       INTEGER,
    metres     INTEGER,
    reason     TEXT,
    weaver_id  INTEGER REFERENCES weavers(id),
    transcript TEXT NOT NULL DEFAULT '',
    language   TEXT NOT NULL DEFAULT '',
    confidence TEXT,
    status     TEXT NOT NULL DEFAULT 'pending'
               CHECK (status IN ('pending', 'confirmed', 'rejected')),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS entries_status_time ON entries (status, created_at);
CREATE TABLE IF NOT EXISTS settings (
    id                   INTEGER PRIMARY KEY CHECK (id = 1),
    piece_rate_per_metre REAL NOT NULL,
    loom_count           INTEGER NOT NULL,
    max_metres_per_entry INTEGER NOT NULL DEFAULT 150
);
"""

# Sample shed. Each weaver runs two looms.
SEED_WEAVERS = [
    ("Ganesh", "गणेश", "mr", (1, 2)),
    ("Suresh", "सुरेश", "mr+hi", (3, 4)),
    ("Ramesh", "रमेश", "mr+en", (5, 6)),
    ("Mahesh", "महेश", "hi", (7, 8)),
]
# loom -> metres on (day -2, day -1, today)
SEED_OUTPUT = {
    1: (45, 44, 46), 2: (43, 46, 44),
    3: (40, 42, 41), 4: (38, 44, 39),
    5: (47, 45, 48), 6: (42, 40, 43),
    7: (36, 39, 35), 8: (41, 38, 40),
}
# (day offset, loom, reason, stop "HH:MM", start "HH:MM")
SEED_STOPS = [
    (-1, 5, "beam_change", "11:00", "12:30"),
    (0, 7, "warp_break", "10:00", "10:40"),
    (0, 3, "power_cut", "14:00", "14:25"),
]
SEED_SETTINGS = {"piece_rate_per_metre": 2.5, "loom_count": 8, "max_metres_per_entry": 150}


def now_ist() -> datetime:
    """Current shed-local time, naive."""
    return datetime.now(IST).replace(tzinfo=None)


def _ts(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat()


def connect(path: str = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


def seed(conn: sqlite3.Connection, now: datetime | None = None,
         with_entries: bool = True) -> None:
    """Fill an empty database with the sample shed. Does nothing if already seeded."""
    if conn.execute("SELECT 1 FROM weavers LIMIT 1").fetchone():
        return
    now = now or now_ist()
    conn.execute("INSERT INTO settings (id, piece_rate_per_metre, loom_count, "
                 "max_metres_per_entry) VALUES (1, :piece_rate_per_metre, :loom_count, "
                 ":max_metres_per_entry)", SEED_SETTINGS)
    loom_weaver = {}
    for name, display, group, looms in SEED_WEAVERS:
        wid = conn.execute("INSERT INTO weavers (name, display_name, language_group) "
                           "VALUES (?, ?, ?)", (name, display, group)).lastrowid
        for number in looms:
            conn.execute("INSERT INTO looms (number, weaver_id) VALUES (?, ?)", (number, wid))
            loom_weaver[number] = wid

    if with_entries:
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        for loom, per_day in SEED_OUTPUT.items():
            for offset, metres in zip((-2, -1, 0), per_day):
                at = today + timedelta(days=offset, hours=18 if offset else 12)
                add_entry(conn, type="output", loom=loom, metres=metres,
                          weaver_id=loom_weaver[loom], status="confirmed", created_at=at,
                          transcript=SAMPLE_TRANSCRIPT, commit=False)
        for offset, loom, reason, stop, start in SEED_STOPS:
            day = today + timedelta(days=offset)
            for kind, hhmm in (("stop", stop), ("start", start)):
                h, m = map(int, hhmm.split(":"))
                add_entry(conn, type=kind, loom=loom, reason=reason if kind == "stop" else None,
                          weaver_id=loom_weaver[loom], status="confirmed",
                          created_at=day.replace(hour=h, minute=m),
                          transcript=SAMPLE_TRANSCRIPT, commit=False)
    conn.commit()


# --- settings -----------------------------------------------------------

def get_settings(conn: sqlite3.Connection) -> dict:
    row = conn.execute("SELECT piece_rate_per_metre, loom_count, max_metres_per_entry "
                       "FROM settings WHERE id = 1").fetchone()
    return dict(row) if row else dict(SEED_SETTINGS)


def update_settings(conn: sqlite3.Connection, **values) -> None:
    allowed = set(SEED_SETTINGS)
    if not values or not set(values) <= allowed:
        raise ValueError(f"settings must be among {sorted(allowed)}")
    assignments = ", ".join(f"{k} = :{k}" for k in values)  # keys checked above
    conn.execute(f"UPDATE settings SET {assignments} WHERE id = 1", values)
    conn.commit()


# --- weavers and looms --------------------------------------------------

def list_weavers(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM weavers ORDER BY id").fetchall()


def get_weaver(conn: sqlite3.Connection, name: str) -> sqlite3.Row | None:
    """Look up by canonical name (any case) or display name."""
    return conn.execute("SELECT * FROM weavers WHERE lower(name) = lower(?) "
                        "OR display_name = ?", (name, name)).fetchone()


def get_weaver_by_id(conn: sqlite3.Connection, weaver_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM weavers WHERE id = ?", (weaver_id,)).fetchone()


def weaver_for_loom(conn: sqlite3.Connection, loom: int) -> int | None:
    row = conn.execute("SELECT weaver_id FROM looms WHERE number = ?", (loom,)).fetchone()
    return row["weaver_id"] if row else None


# --- entries ------------------------------------------------------------

def add_entry(conn: sqlite3.Connection, *, type: str, loom: int | None = None,
              metres: int | None = None, reason: str | None = None,
              weaver_id: int | None = None, transcript: str = "", language: str = "",
              confidence: str | None = None, status: str = "pending",
              created_at: datetime | None = None, commit: bool = True) -> int:
    cur = conn.execute(
        "INSERT INTO entries (type, loom, metres, reason, weaver_id, transcript, language, "
        "confidence, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (type, loom, metres, reason, weaver_id, transcript, language, confidence, status,
         _ts(created_at or now_ist())))
    if commit:
        conn.commit()
    return cur.lastrowid


def get_entry(conn: sqlite3.Connection, entry_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()


def set_entry_status(conn: sqlite3.Connection, entry_id: int, status: str) -> None:
    conn.execute("UPDATE entries SET status = ? WHERE id = ?", (status, entry_id))
    conn.commit()


_EDITABLE = {"loom", "metres", "reason", "weaver_id", "status", "confidence"}


def update_entry(conn: sqlite3.Connection, entry_id: int, **fields) -> None:
    if not fields or not set(fields) <= _EDITABLE:
        raise ValueError(f"editable fields are {sorted(_EDITABLE)}")
    assignments = ", ".join(f"{k} = :{k}" for k in fields)  # keys checked above
    conn.execute(f"UPDATE entries SET {assignments} WHERE id = :id", {**fields, "id": entry_id})
    conn.commit()
