"""Answers to owner and weaver questions, computed from confirmed entries only.

"This week" is the last 7 days including today (shed-local time), so the
figure is never near-empty just because the week started yesterday.

Privacy rule: with role "weaver", a person can only hear their own weekly
totals. Shed-wide questions are for the owner. A refusal never contains
any number.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from decimal import Decimal

from app import db
from app.messages import duration, t

WEEK_DAYS = 7


def _day_start(now: datetime) -> datetime:
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def _range(start: datetime, end: datetime) -> tuple[str, str]:
    return start.isoformat(), end.isoformat()


def _today(now: datetime) -> tuple[str, str]:
    start = _day_start(now)
    return _range(start, start + timedelta(days=1))


def _this_week(now: datetime) -> tuple[str, str]:
    tomorrow = _day_start(now) + timedelta(days=1)
    return _range(tomorrow - timedelta(days=WEEK_DAYS), tomorrow)


# --- computations -------------------------------------------------------

def weaver_week(conn: sqlite3.Connection, weaver_id: int, now: datetime | None = None) -> dict:
    """Confirmed metres this week for one weaver, and pay = metres x their shed's rate."""
    start, end = _this_week(now or db.now_ist())
    shed_id = db.get_weaver_by_id(conn, weaver_id)["shed_id"]
    metres = conn.execute(
        "SELECT COALESCE(SUM(metres), 0) FROM entries WHERE shed_id = ? AND type = 'output' "
        "AND status = 'confirmed' AND weaver_id = ? AND created_at >= ? AND created_at < ?",
        (shed_id, weaver_id, start, end)).fetchone()[0]
    rate = Decimal(str(db.get_settings(conn, shed_id)["piece_rate_per_metre"]))
    return {"metres": metres, "pay": Decimal(metres) * rate, "rate": rate}


def lowest_loom_today(conn: sqlite3.Connection, shed_id: int,
                      now: datetime | None = None) -> dict | None:
    """Loom with the fewest confirmed metres today. Looms with no entry count as 0.

    None if nothing has been confirmed today at all. Ties go to the lower number.
    """
    start, end = _today(now or db.now_ist())
    rows = conn.execute(
        "SELECT loom, SUM(metres) AS m FROM entries WHERE shed_id = ? AND type = 'output' "
        "AND status = 'confirmed' AND created_at >= ? AND created_at < ? GROUP BY loom",
        (shed_id, start, end)).fetchall()
    if not rows:
        return None
    today = {r["loom"]: r["m"] for r in rows}
    looms = range(1, db.get_settings(conn, shed_id)["loom_count"] + 1)
    loom = min(looms, key=lambda n: (today.get(n, 0), n))
    return {"loom": loom, "metres": today.get(loom, 0)}


def stoppage_minutes_today(conn: sqlite3.Connection, shed_id: int, now: datetime | None = None,
                           loom: int | None = None) -> int:
    """Minutes looms were stopped today: each stop runs to the next start on
    that loom, or until now if it has not restarted. A second stop while
    already stopped does not restart the clock."""
    now = now or db.now_ist()
    start, end = _today(now)
    sql = ("SELECT loom, type, created_at FROM entries WHERE shed_id = ? "
           "AND type IN ('stop', 'start') "
           "AND status = 'confirmed' AND created_at >= ? AND created_at < ?")
    params: list = [shed_id, start, end]
    if loom is not None:
        sql += " AND loom = ?"
        params.append(loom)
    rows = conn.execute(sql + " ORDER BY loom, created_at, id", params).fetchall()

    total = timedelta()
    stopped_since: dict[int, datetime] = {}
    for r in rows:
        at = datetime.fromisoformat(r["created_at"])
        if r["type"] == "stop":
            stopped_since.setdefault(r["loom"], at)
        elif r["loom"] in stopped_since:
            total += at - stopped_since.pop(r["loom"])
    for since in stopped_since.values():
        total += max(now - since, timedelta())
    return int(total.total_seconds() // 60)


# --- spoken formatting --------------------------------------------------

def format_rupees(amount: Decimal) -> str:
    return str(int(amount)) if amount == amount.to_integral_value() else f"{amount:.2f}"


def format_minutes(minutes: int, lang: str = "mr") -> str:
    return duration(minutes, lang)


# --- answering a parsed question ----------------------------------------

def _reply(intent: str, text: str, data: dict) -> dict:
    return {"intent": intent, "text": text, "data": data}


def _week_reply(intent: str, key: str, weaver, week: dict, lang: str) -> dict:
    text = t(lang, key, name=weaver["display_name"], metres=week["metres"],
             rupees=format_rupees(week["pay"]))
    return _reply(intent, text, {"weaver": weaver["name"], "metres": week["metres"],
                                 "pay": float(week["pay"]), "rate": float(week["rate"])})


def answer(conn: sqlite3.Connection, parsed: dict, *, shed_id: int, role: str,
           weaver_id: int | None = None, now: datetime | None = None,
           lang: str = "mr") -> dict:
    """Spoken answer for a parsed question about one shed, with text in `lang`
    ("mr" or "hi"). `role` is "owner" or "weaver"; a weaver must pass their own
    weaver_id. `data` is the same in every language."""
    if role not in ("owner", "weaver"):
        raise ValueError(f"unknown role {role!r}")
    now = now or db.now_ist()
    intent = parsed.get("intent")
    if weaver_id is not None:
        me = db.get_weaver_by_id(conn, weaver_id)
        if me is None or me["shed_id"] != shed_id:
            weaver_id = None   # not a weaver of this shed: treated as nobody

    if intent in ("weaver_week_pay", "weaver_week_metres"):
        weaver = db.get_weaver(conn, shed_id, parsed.get("weaver_name") or "")
        # Check permission before revealing even whether the name exists.
        if role == "weaver" and (weaver_id is None or weaver is None
                                 or weaver["id"] != weaver_id):
            return _reply(intent, t(lang, "not_allowed"), {"error": "not_allowed"})
        if weaver is None:
            return _reply(intent, t(lang, "unknown_weaver"), {"error": "unknown_weaver"})
        key = "week_pay" if intent == "weaver_week_pay" else "week_metres"
        return _week_reply(intent, key, weaver, weaver_week(conn, weaver["id"], now), lang)

    if intent in ("my_week_pay", "my_week_metres"):
        # "My" total: only a weaver has one, and only their own is ever read.
        if role == "owner":
            return _reply(intent, t(lang, "need_weaver"), {"error": "need_weaver"})
        weaver = db.get_weaver_by_id(conn, weaver_id) if weaver_id is not None else None
        if weaver is None:
            return _reply(intent, t(lang, "not_allowed"), {"error": "not_allowed"})
        return _week_reply(intent, intent, weaver, weaver_week(conn, weaver["id"], now), lang)

    if intent in ("lowest_loom_today", "stoppage_time_today") and role != "owner":
        return _reply(intent, t(lang, "owner_only"), {"error": "owner_only"})

    if intent == "lowest_loom_today":
        lowest = lowest_loom_today(conn, shed_id, now)
        if lowest is None:
            return _reply(intent, t(lang, "no_entries_today"), {"loom": None, "metres": None})
        return _reply(intent, t(lang, "lowest_loom", **lowest), lowest)

    if intent == "stoppage_time_today":
        loom = parsed.get("loom")
        minutes = stoppage_minutes_today(conn, shed_id, now, loom)
        data = {"loom": loom, "minutes": minutes}
        took = format_minutes(minutes, lang)
        if loom is not None:
            text = (t(lang, "loom_stopped_for", loom=loom, duration=took) if minutes
                    else t(lang, "loom_not_stopped", loom=loom))
        else:
            text = (t(lang, "shed_stopped_for", duration=took) if minutes
                    else t(lang, "no_stoppage"))
        return _reply(intent, text, data)

    return _reply(intent or "unknown", t(lang, "question_not_understood"),
                  {"error": "not_understood"})
