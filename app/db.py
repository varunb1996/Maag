"""SQLite schema, the demo shed, migrations and small helpers.

Every shed's data is separate: weavers, looms and entries all carry a
shed_id, and every lookup that could cross sheds takes one.

Times are stored as naive ISO strings in shed-local time (IST, which has
no daylight saving), so "today" and "this week" are simple string ranges.

Schema versions (PRAGMA user_version):
  0  the hackathon prototype: one shed, a single settings row
  1  sheds, owners, weavers with PINs, sessions; everything scoped by shed
  2  each confirmed output keeps the rate it was confirmed at (so a later rate
     change never rewrites pay already earned), and corrections are recorded
     in entry_changes
  3  daily_summaries: the 8 pm summary, stored once per shed per day
"""

from __future__ import annotations

import json
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from app.auth import UNUSABLE, demo_pin_hash

IST = timezone(timedelta(hours=5, minutes=30))
SAMPLE_TRANSCRIPT = "(sample data)"
SCHEMA_VERSION = 3

DEMO_SHED_CODE = "100001"
DEMO_SHED_NAME = "नमुना शेड · Sample shed"
DEMO_PIN = "1234"

SCHEMA = """
CREATE TABLE IF NOT EXISTS sheds (
    id                   INTEGER PRIMARY KEY,
    name                 TEXT NOT NULL,
    code                 TEXT NOT NULL UNIQUE,      -- 6 digits, typed on the number pad
    piece_rate_per_metre REAL NOT NULL,
    loom_count           INTEGER NOT NULL,
    max_metres_per_entry INTEGER NOT NULL DEFAULT 150,
    is_demo              INTEGER NOT NULL DEFAULT 0,
    created_at           TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS owners (
    id            INTEGER PRIMARY KEY,
    shed_id       INTEGER NOT NULL REFERENCES sheds(id),
    name          TEXT NOT NULL,
    phone         TEXT UNIQUE,                       -- NULL for the demo owner
    password_hash TEXT NOT NULL,
    failed_logins INTEGER NOT NULL DEFAULT 0,
    locked_until  TEXT,
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS weavers (
    id             INTEGER PRIMARY KEY,
    shed_id        INTEGER NOT NULL REFERENCES sheds(id),
    name           TEXT NOT NULL,                    -- canonical, matches parser output
    display_name   TEXT NOT NULL,                    -- spoken / shown, in Devanagari
    language_group TEXT NOT NULL DEFAULT 'mr',       -- mr, mr+hi, mr+en, hi
    pin_hash       TEXT NOT NULL,
    active         INTEGER NOT NULL DEFAULT 1,
    failed_logins  INTEGER NOT NULL DEFAULT 0,
    locked_until   TEXT,
    UNIQUE (shed_id, name)
);
CREATE TABLE IF NOT EXISTS looms (
    id        INTEGER PRIMARY KEY,
    shed_id   INTEGER NOT NULL REFERENCES sheds(id),
    number    INTEGER NOT NULL,
    weaver_id INTEGER REFERENCES weavers(id),
    UNIQUE (shed_id, number)
);
CREATE TABLE IF NOT EXISTS entries (
    id         INTEGER PRIMARY KEY,
    shed_id    INTEGER NOT NULL REFERENCES sheds(id),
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
    created_at TEXT NOT NULL,
    rate       REAL                                  -- ₹/metre when confirmed (outputs)
);
CREATE INDEX IF NOT EXISTS entries_shed_status_time ON entries (shed_id, status, created_at);
CREATE TABLE IF NOT EXISTS entry_changes (
    id         INTEGER PRIMARY KEY,
    entry_id   INTEGER NOT NULL REFERENCES entries(id),
    changed_at TEXT NOT NULL,
    by_role    TEXT NOT NULL,
    by_id      INTEGER NOT NULL,
    before     TEXT NOT NULL,                        -- JSON of the changed fields, old values
    after      TEXT NOT NULL,                        -- JSON of the changed fields, new values
    note       TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS entry_changes_entry ON entry_changes (entry_id);
CREATE TABLE IF NOT EXISTS daily_summaries (
    id         INTEGER PRIMARY KEY,
    shed_id    INTEGER NOT NULL REFERENCES sheds(id),
    day        TEXT NOT NULL,                        -- YYYY-MM-DD
    created_at TEXT NOT NULL,
    data       TEXT NOT NULL,                        -- JSON; the text is made per language on read
    UNIQUE (shed_id, day)                            -- once per shed per day, never twice
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,                     -- sha256 of the cookie value
    shed_id    INTEGER NOT NULL REFERENCES sheds(id),
    role       TEXT NOT NULL CHECK (role IN ('owner', 'weaver')),
    user_id    INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
"""

# The demo shed. Each weaver runs two looms.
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
SETTING_KEYS = ("piece_rate_per_metre", "loom_count", "max_metres_per_entry")


def now_ist() -> datetime:
    """Current shed-local time, naive."""
    return datetime.now(IST).replace(tzinfo=None)


def ts(dt: datetime) -> str:
    return dt.replace(microsecond=0).isoformat()


def connect(path: str = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# --- schema and migrations ----------------------------------------------

def _tables(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def init_db(conn: sqlite3.Connection, now: datetime | None = None) -> None:
    """Create the schema, or upgrade an older database in place."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version == 0 and "settings" in _tables(conn):
        _upgrade_from_prototype(conn, now or now_ist())
    elif version == 1:
        conn.execute("ALTER TABLE entries ADD COLUMN rate REAL")
        conn.executescript(SCHEMA)          # adds entry_changes
    else:
        conn.executescript(SCHEMA)
    if version < 2:
        _backfill_rates(conn)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    conn.commit()


def _backfill_rates(conn: sqlite3.Connection) -> None:
    """Version 1 -> 2: confirmed outputs from before rates were recorded get
    their shed's rate as it is at upgrade time."""
    conn.execute("UPDATE entries SET rate = (SELECT piece_rate_per_metre FROM sheds "
                 "WHERE sheds.id = entries.shed_id) "
                 "WHERE type = 'output' AND status = 'confirmed' AND rate IS NULL")


def _upgrade_from_prototype(conn: sqlite3.Connection, now: datetime) -> None:
    """Version 0 -> 1: the prototype's single shed becomes the demo shed,
    keeping every weaver, loom and entry (and their ids)."""
    conn.execute("PRAGMA foreign_keys = OFF")
    settings = dict(conn.execute("SELECT piece_rate_per_metre, loom_count, "
                                 "max_metres_per_entry FROM settings WHERE id = 1").fetchone()
                    or SEED_SETTINGS)
    conn.executescript("""
        ALTER TABLE weavers RENAME TO weavers_v0;
        ALTER TABLE looms RENAME TO looms_v0;
        ALTER TABLE entries RENAME TO entries_v0;
        DROP INDEX IF EXISTS entries_status_time;
    """ + SCHEMA)
    shed_id = _insert_demo_shed(conn, settings, now, with_looms=False)  # old looms kept below
    pin = demo_pin_hash(DEMO_PIN)
    conn.execute("INSERT INTO weavers (id, shed_id, name, display_name, language_group, pin_hash) "
                 "SELECT id, ?, name, display_name, language_group, ? FROM weavers_v0",
                 (shed_id, pin))
    conn.execute("INSERT INTO looms (id, shed_id, number, weaver_id) "
                 "SELECT id, ?, number, weaver_id FROM looms_v0", (shed_id,))
    conn.execute("INSERT INTO entries (id, shed_id, type, loom, metres, reason, weaver_id, "
                 "transcript, language, confidence, status, created_at) "
                 "SELECT id, ?, type, loom, metres, reason, weaver_id, transcript, language, "
                 "confidence, status, created_at FROM entries_v0", (shed_id,))
    ensure_looms(conn, shed_id, settings["loom_count"])
    conn.executescript("DROP TABLE entries_v0; DROP TABLE looms_v0; DROP TABLE weavers_v0; "
                       "DROP TABLE settings;")
    conn.execute("PRAGMA foreign_keys = ON")


# --- sheds --------------------------------------------------------------

def _new_code(conn: sqlite3.Connection) -> str:
    while True:
        code = f"{secrets.randbelow(900_000) + 100_000}"
        if code != DEMO_SHED_CODE and not get_shed_by_code(conn, code):
            return code


def create_shed(conn: sqlite3.Connection, *, name: str, loom_count: int,
                piece_rate_per_metre: float, max_metres_per_entry: int = 150,
                now: datetime | None = None, is_demo: bool = False,
                code: str | None = None, with_looms: bool = True) -> int:
    shed_id = conn.execute(
        "INSERT INTO sheds (name, code, piece_rate_per_metre, loom_count, max_metres_per_entry, "
        "is_demo, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (name, code or _new_code(conn), piece_rate_per_metre, loom_count, max_metres_per_entry,
         int(is_demo), ts(now or now_ist()))).lastrowid
    if with_looms:
        ensure_looms(conn, shed_id, loom_count)
    return shed_id


def _insert_demo_shed(conn: sqlite3.Connection, settings: dict, now: datetime,
                      with_looms: bool = True) -> int:
    shed_id = create_shed(conn, name=DEMO_SHED_NAME, now=now, is_demo=True, code=DEMO_SHED_CODE,
                          with_looms=with_looms, **{k: settings[k] for k in SETTING_KEYS})
    create_owner(conn, shed_id=shed_id, name="मालक", phone=None, password_hash=UNUSABLE, now=now)
    return shed_id


def get_shed(conn: sqlite3.Connection, shed_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM sheds WHERE id = ?", (shed_id,)).fetchone()


def get_shed_by_code(conn: sqlite3.Connection, code: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM sheds WHERE code = ?", (code,)).fetchone()


def demo_shed_id(conn: sqlite3.Connection) -> int | None:
    row = conn.execute("SELECT id FROM sheds WHERE is_demo = 1 ORDER BY id LIMIT 1").fetchone()
    return row["id"] if row else None


def get_settings(conn: sqlite3.Connection, shed_id: int) -> dict:
    row = conn.execute(f"SELECT {', '.join(SETTING_KEYS)} FROM sheds WHERE id = ?",
                       (shed_id,)).fetchone()
    return dict(row) if row else dict(SEED_SETTINGS)


def update_settings(conn: sqlite3.Connection, shed_id: int, **values) -> None:
    allowed = set(SETTING_KEYS) | {"name"}
    if not values or not set(values) <= allowed:
        raise ValueError(f"settings must be among {sorted(allowed)}")
    assignments = ", ".join(f"{k} = :{k}" for k in values)  # keys checked above
    conn.execute(f"UPDATE sheds SET {assignments} WHERE id = :shed_id",
                 {**values, "shed_id": shed_id})
    if "loom_count" in values:
        ensure_looms(conn, shed_id, values["loom_count"])
    conn.commit()


# --- the demo shed --------------------------------------------------------

def seed(conn: sqlite3.Connection, now: datetime | None = None,
         with_entries: bool = True) -> int | None:
    """Create the demo shed in an empty database. Does nothing if any shed exists."""
    if conn.execute("SELECT 1 FROM sheds LIMIT 1").fetchone():
        return demo_shed_id(conn)
    now = now or now_ist()
    shed_id = _insert_demo_shed(conn, SEED_SETTINGS, now)
    pin = demo_pin_hash(DEMO_PIN)
    loom_weaver = {}
    for name, display, group, looms in SEED_WEAVERS:
        wid = add_weaver(conn, shed_id=shed_id, name=name, display_name=display,
                         language_group=group, pin_hash=pin, commit=False)
        for number in looms:
            assign_loom(conn, shed_id, number, wid, commit=False)
            loom_weaver[number] = wid

    if with_entries:
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        for loom, per_day in SEED_OUTPUT.items():
            for offset, metres in zip((-2, -1, 0), per_day):
                at = today + timedelta(days=offset, hours=18 if offset else 12)
                add_entry(conn, shed_id=shed_id, type="output", loom=loom, metres=metres,
                          weaver_id=loom_weaver[loom], status="confirmed", created_at=at,
                          rate=SEED_SETTINGS["piece_rate_per_metre"],
                          transcript=SAMPLE_TRANSCRIPT, commit=False)
        for offset, loom, reason, stop, start in SEED_STOPS:
            day = today + timedelta(days=offset)
            for kind, hhmm in (("stop", stop), ("start", start)):
                h, m = map(int, hhmm.split(":"))
                add_entry(conn, shed_id=shed_id, type=kind, loom=loom,
                          reason=reason if kind == "stop" else None,
                          weaver_id=loom_weaver[loom], status="confirmed",
                          created_at=day.replace(hour=h, minute=m),
                          transcript=SAMPLE_TRANSCRIPT, commit=False)
    conn.commit()
    return shed_id


# --- owners -------------------------------------------------------------

def create_owner(conn: sqlite3.Connection, *, shed_id: int, name: str, phone: str | None,
                 password_hash: str, now: datetime | None = None) -> int:
    return conn.execute(
        "INSERT INTO owners (shed_id, name, phone, password_hash, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (shed_id, name, phone, password_hash, ts(now or now_ist()))).lastrowid


def get_owner(conn: sqlite3.Connection, owner_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM owners WHERE id = ?", (owner_id,)).fetchone()


def get_owner_by_phone(conn: sqlite3.Connection, phone: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM owners WHERE phone = ?", (phone,)).fetchone()


def demo_owner(conn: sqlite3.Connection, shed_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM owners WHERE shed_id = ? ORDER BY id LIMIT 1",
                        (shed_id,)).fetchone()


# --- weavers and looms --------------------------------------------------

def list_weavers(conn: sqlite3.Connection, shed_id: int,
                 active_only: bool = False) -> list[sqlite3.Row]:
    sql = "SELECT * FROM weavers WHERE shed_id = ?" + (" AND active = 1" if active_only else "")
    return conn.execute(sql + " ORDER BY id", (shed_id,)).fetchall()


def get_weaver(conn: sqlite3.Connection, shed_id: int, name: str) -> sqlite3.Row | None:
    """Look up by canonical name (any case) or display name, within one shed."""
    return conn.execute("SELECT * FROM weavers WHERE shed_id = ? AND "
                        "(lower(name) = lower(?) OR display_name = ?) ORDER BY id LIMIT 1",
                        (shed_id, name, name)).fetchone()


def get_weaver_by_id(conn: sqlite3.Connection, weaver_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM weavers WHERE id = ?", (weaver_id,)).fetchone()


def add_weaver(conn: sqlite3.Connection, *, shed_id: int, name: str, display_name: str,
               pin_hash: str, language_group: str = "mr", commit: bool = True) -> int:
    weaver_id = conn.execute(
        "INSERT INTO weavers (shed_id, name, display_name, language_group, pin_hash) "
        "VALUES (?, ?, ?, ?, ?)", (shed_id, name, display_name, language_group, pin_hash)
    ).lastrowid
    if commit:
        conn.commit()
    return weaver_id


_WEAVER_FIELDS = {"display_name", "language_group", "pin_hash", "active",
                  "failed_logins", "locked_until"}


def update_weaver(conn: sqlite3.Connection, weaver_id: int, **fields) -> None:
    if not fields or not set(fields) <= _WEAVER_FIELDS:
        raise ValueError(f"editable fields are {sorted(_WEAVER_FIELDS)}")
    assignments = ", ".join(f"{k} = :{k}" for k in fields)  # keys checked above
    conn.execute(f"UPDATE weavers SET {assignments} WHERE id = :id", {**fields, "id": weaver_id})
    conn.commit()


def set_login_state(conn: sqlite3.Connection, table: str, user_id: int, *,
                    failed_logins: int, locked_until: str | None) -> None:
    if table not in ("owners", "weavers"):
        raise ValueError(table)
    conn.execute(f"UPDATE {table} SET failed_logins = ?, locked_until = ? WHERE id = ?",
                 (failed_logins, locked_until, user_id))
    conn.commit()


def ensure_looms(conn: sqlite3.Connection, shed_id: int, count: int) -> None:
    """Make sure looms 1..count exist (never removes looms, which have history)."""
    conn.executemany("INSERT OR IGNORE INTO looms (shed_id, number) VALUES (?, ?)",
                     [(shed_id, n) for n in range(1, count + 1)])


def list_looms(conn: sqlite3.Connection, shed_id: int) -> list[sqlite3.Row]:
    count = get_settings(conn, shed_id)["loom_count"]
    return conn.execute("SELECT number, weaver_id FROM looms WHERE shed_id = ? AND number <= ? "
                        "ORDER BY number", (shed_id, count)).fetchall()


def assign_loom(conn: sqlite3.Connection, shed_id: int, number: int, weaver_id: int | None,
                commit: bool = True) -> None:
    conn.execute("UPDATE looms SET weaver_id = ? WHERE shed_id = ? AND number = ?",
                 (weaver_id, shed_id, number))
    if commit:
        conn.commit()


def weaver_for_loom(conn: sqlite3.Connection, shed_id: int, loom: int) -> int | None:
    row = conn.execute("SELECT weaver_id FROM looms WHERE shed_id = ? AND number = ?",
                       (shed_id, loom)).fetchone()
    return row["weaver_id"] if row else None


# --- entries ------------------------------------------------------------

def add_entry(conn: sqlite3.Connection, *, shed_id: int, type: str, loom: int | None = None,
              metres: int | None = None, reason: str | None = None,
              weaver_id: int | None = None, transcript: str = "", language: str = "",
              confidence: str | None = None, status: str = "pending",
              created_at: datetime | None = None, rate: float | None = None,
              commit: bool = True) -> int:
    if rate is None and type == "output" and status == "confirmed":
        rate = get_settings(conn, shed_id)["piece_rate_per_metre"]
    cur = conn.execute(
        "INSERT INTO entries (shed_id, type, loom, metres, reason, weaver_id, transcript, "
        "language, confidence, status, created_at, rate) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (shed_id, type, loom, metres, reason, weaver_id, transcript, language, confidence,
         status, ts(created_at or now_ist()), rate))
    if commit:
        conn.commit()
    return cur.lastrowid


def list_entries(conn: sqlite3.Connection, shed_id: int, start: str, end: str, *,
                 weaver_id: int | None = None, loom: int | None = None,
                 type: str | None = None, status: str | None = None,
                 limit: int = 500) -> list[sqlite3.Row]:
    """Entries in [start, end), newest first, with the weaver's name and whether
    the owner has ever corrected them."""
    sql = ("SELECT e.*, w.display_name AS weaver, "
           "EXISTS (SELECT 1 FROM entry_changes c WHERE c.entry_id = e.id) AS edited "
           "FROM entries e LEFT JOIN weavers w ON w.id = e.weaver_id "
           "WHERE e.shed_id = ? AND e.created_at >= ? AND e.created_at < ?")
    params: list = [shed_id, start, end]
    for column, value in (("weaver_id", weaver_id), ("loom", loom), ("type", type),
                          ("status", status)):
        if value is not None:
            sql += f" AND e.{column} = ?"   # column names are fixed above
            params.append(value)
    return conn.execute(sql + " ORDER BY e.created_at DESC, e.id DESC LIMIT ?",
                        [*params, limit]).fetchall()


def get_entry(conn: sqlite3.Connection, entry_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM entries WHERE id = ?", (entry_id,)).fetchone()


def set_entry_status(conn: sqlite3.Connection, entry_id: int, status: str) -> None:
    conn.execute("UPDATE entries SET status = ? WHERE id = ?", (status, entry_id))
    conn.commit()


_EDITABLE = {"loom", "metres", "reason", "weaver_id", "status", "confidence", "rate"}


def update_entry(conn: sqlite3.Connection, entry_id: int, commit: bool = True, **fields) -> None:
    if not fields or not set(fields) <= _EDITABLE:
        raise ValueError(f"editable fields are {sorted(_EDITABLE)}")
    assignments = ", ".join(f"{k} = :{k}" for k in fields)  # keys checked above
    conn.execute(f"UPDATE entries SET {assignments} WHERE id = :id", {**fields, "id": entry_id})
    if commit:
        conn.commit()


def confirm_entry(conn: sqlite3.Connection, entry_id: int, weaver_id: int | None) -> None:
    """Mark confirmed; an output takes its shed's current rate if it has none yet."""
    entry = get_entry(conn, entry_id)
    fields = {"status": "confirmed", "weaver_id": weaver_id}
    if entry["type"] == "output" and entry["rate"] is None:
        fields["rate"] = get_settings(conn, entry["shed_id"])["piece_rate_per_metre"]
    update_entry(conn, entry_id, **fields)


def record_change(conn: sqlite3.Connection, *, entry_id: int, by_role: str, by_id: int,
                  before: dict, after: dict, note: str, at: datetime) -> None:
    conn.execute("INSERT INTO entry_changes (entry_id, changed_at, by_role, by_id, before, "
                 "after, note) VALUES (?, ?, ?, ?, ?, ?, ?)",
                 (entry_id, ts(at), by_role, by_id, json.dumps(before, ensure_ascii=False),
                  json.dumps(after, ensure_ascii=False), note))


def entry_changes(conn: sqlite3.Connection, entry_id: int) -> list[dict]:
    rows = conn.execute("SELECT * FROM entry_changes WHERE entry_id = ? ORDER BY id",
                        (entry_id,)).fetchall()
    return [{"at": r["changed_at"], "by_role": r["by_role"], "by_id": r["by_id"],
             "before": json.loads(r["before"]), "after": json.loads(r["after"]),
             "note": r["note"]} for r in rows]


# --- daily summaries ------------------------------------------------------

def list_sheds(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM sheds ORDER BY id").fetchall()


def first_entry_day(conn: sqlite3.Connection, shed_id: int) -> str | None:
    row = conn.execute("SELECT MIN(substr(created_at, 1, 10)) AS d FROM entries WHERE shed_id = ?",
                       (shed_id,)).fetchone()
    return row["d"] if row else None


def has_summary(conn: sqlite3.Connection, shed_id: int, day: str) -> bool:
    return conn.execute("SELECT 1 FROM daily_summaries WHERE shed_id = ? AND day = ?",
                        (shed_id, day)).fetchone() is not None


def save_summary(conn: sqlite3.Connection, shed_id: int, day: str, data: dict,
                 created_at: datetime) -> bool:
    """Store a day's summary. False if that day already had one (it is never replaced)."""
    cur = conn.execute("INSERT OR IGNORE INTO daily_summaries (shed_id, day, created_at, data) "
                       "VALUES (?, ?, ?, ?)",
                       (shed_id, day, ts(created_at), json.dumps(data, ensure_ascii=False)))
    conn.commit()
    return cur.rowcount == 1


def list_summaries(conn: sqlite3.Connection, shed_id: int, limit: int = 14) -> list[dict]:
    rows = conn.execute("SELECT day, created_at, data FROM daily_summaries WHERE shed_id = ? "
                        "ORDER BY day DESC LIMIT ?", (shed_id, limit)).fetchall()
    return [{"day": r["day"], "created_at": r["created_at"], "data": json.loads(r["data"])}
            for r in rows]


# --- sessions -----------------------------------------------------------

def create_session(conn: sqlite3.Connection, *, token_hash: str, shed_id: int, role: str,
                   user_id: int, created_at: datetime, expires_at: datetime) -> None:
    conn.execute("INSERT INTO sessions (token_hash, shed_id, role, user_id, created_at, "
                 "expires_at) VALUES (?, ?, ?, ?, ?, ?)",
                 (token_hash, shed_id, role, user_id, ts(created_at), ts(expires_at)))
    conn.commit()


def get_session(conn: sqlite3.Connection, token_hash: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM sessions WHERE token_hash = ?", (token_hash,)).fetchone()


def delete_session(conn: sqlite3.Connection, token_hash: str) -> None:
    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
    conn.commit()


def delete_sessions_for(conn: sqlite3.Connection, role: str, user_id: int) -> None:
    conn.execute("DELETE FROM sessions WHERE role = ? AND user_id = ?", (role, user_id))
    conn.commit()
