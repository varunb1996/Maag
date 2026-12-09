"""Answers to owner and weaver questions, computed from confirmed entries only.

"This week" is the last 7 days including today (shed-local time), so the
figure is never near-empty just because the week started yesterday.

Privacy rule: with role "weaver", a person can only hear their own weekly
totals. Shed-wide questions are for the owner. A refusal never contains
any number.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta
from decimal import Decimal
from statistics import median

from app import db
from app.messages import duration, period_text, reason_text, t

WEEK_DAYS = 7
BEHIND_SHARE = 0.9   # a loom below 90% of the shed's median loom is "behind"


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

def _money(metres: int, rate: float) -> Decimal:
    return Decimal(metres) * Decimal(str(rate))


def _output_rows(conn: sqlite3.Connection, shed_id: int, start: str, end: str,
                 weaver_id: int | None = None) -> list[sqlite3.Row]:
    """Confirmed output per weaver, loom, day and rate. An entry with no
    recorded rate (made outside the normal flow) is paid at the current rate."""
    current = db.get_settings(conn, shed_id)["piece_rate_per_metre"]
    sql = ("SELECT weaver_id, loom, substr(created_at, 1, 10) AS day, "
           "COALESCE(rate, ?) AS rate, SUM(metres) AS metres FROM entries "
           "WHERE shed_id = ? AND type = 'output' AND status = 'confirmed' "
           "AND created_at >= ? AND created_at < ?")
    params: list = [current, shed_id, start, end]
    if weaver_id is not None:
        sql += " AND weaver_id = ?"
        params.append(weaver_id)
    return conn.execute(sql + " GROUP BY weaver_id, loom, day, rate", params).fetchall()


def weaver_week(conn: sqlite3.Connection, weaver_id: int, now: datetime | None = None) -> dict:
    """Confirmed metres this week for one weaver, and pay: each entry's metres times
    the rate it was confirmed at. `rate` is the shed's current rate."""
    start, end = _this_week(now or db.now_ist())
    shed_id = db.get_weaver_by_id(conn, weaver_id)["shed_id"]
    rows = _output_rows(conn, shed_id, start, end, weaver_id)
    rate = Decimal(str(db.get_settings(conn, shed_id)["piece_rate_per_metre"]))
    return {"metres": sum(r["metres"] for r in rows),
            "pay": sum((_money(r["metres"], r["rate"]) for r in rows), Decimal(0)),
            "rate": rate}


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


def stoppage_intervals(conn: sqlite3.Connection, shed_id: int, start: str, end: str,
                       now: datetime, loom: int | None = None) -> list[dict]:
    """Stoppages that began in [start, end): each stop runs to the next start on
    that loom, or, if it never restarted, until now or the end of the period,
    whichever comes first. A second stop while already stopped does not restart
    the clock. Each interval keeps the loom and the first stop's reason."""
    sql = ("SELECT loom, type, reason, created_at FROM entries WHERE shed_id = ? "
           "AND type IN ('stop', 'start') "
           "AND status = 'confirmed' AND created_at >= ? AND created_at < ?")
    params: list = [shed_id, start, end]
    if loom is not None:
        sql += " AND loom = ?"
        params.append(loom)
    rows = conn.execute(sql + " ORDER BY loom, created_at, id", params).fetchall()

    intervals = []
    open_stop: dict[int, tuple[datetime, str]] = {}
    for r in rows:
        at = datetime.fromisoformat(r["created_at"])
        if r["type"] == "stop":
            open_stop.setdefault(r["loom"], (at, r["reason"] or "other"))
        elif r["loom"] in open_stop:
            since, reason = open_stop.pop(r["loom"])
            intervals.append({"loom": r["loom"], "reason": reason, "seconds": (at - since).total_seconds()})
    cap = min(now, datetime.fromisoformat(end))
    for number, (since, reason) in open_stop.items():
        intervals.append({"loom": number, "reason": reason,
                          "seconds": max((cap - since).total_seconds(), 0)})
    return intervals


def stoppage_minutes_today(conn: sqlite3.Connection, shed_id: int, now: datetime | None = None,
                           loom: int | None = None) -> int:
    """Minutes looms were stopped today (see stoppage_intervals)."""
    now = now or db.now_ist()
    start, end = _today(now)
    seconds = sum(i["seconds"] for i in stoppage_intervals(conn, shed_id, start, end, now, loom))
    return int(seconds // 60)


# --- any period: the owner's dashboard ---------------------------------------

def period_bounds(start: date, end: date) -> tuple[str, str]:
    """[start 00:00, the day after end 00:00) as stored timestamps."""
    first = datetime.combine(start, datetime.min.time())
    return first.isoformat(), datetime.combine(end + timedelta(days=1),
                                               datetime.min.time()).isoformat()


def _days(start: date, end: date) -> list[str]:
    return [(start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]


def _grouped(intervals: list[dict], key: str, name: str) -> list[dict]:
    totals: dict = {}
    for i in intervals:
        seconds, count = totals.get(i[key], (0, 0))
        totals[i[key]] = (seconds + i["seconds"], count + 1)
    rows = [{name: k, "minutes": int(s // 60), "count": c} for k, (s, c) in totals.items()]
    return sorted(rows, key=lambda r: (-r["minutes"], str(r[name])))


def period_report(conn: sqlite3.Connection, shed_id: int, start: date, end: date,
                  now: datetime | None = None) -> dict:
    """Everything the owner's dashboard shows for one period: pay per weaver per
    day, output per loom (and which looms are behind), and time lost to
    stoppages by reason and by loom. Confirmed entries only."""
    now = now or db.now_ist()
    lo, hi = period_bounds(start, end)
    rows = _output_rows(conn, shed_id, lo, hi)
    settings = db.get_settings(conn, shed_id)

    weavers = []
    for w in db.list_weavers(conn, shed_id):
        mine = [r for r in rows if r["weaver_id"] == w["id"]]
        days: dict[str, int] = {}
        for r in mine:
            days[r["day"]] = days.get(r["day"], 0) + r["metres"]
        pay = sum((_money(r["metres"], r["rate"]) for r in mine), Decimal(0))
        weavers.append({"id": w["id"], "name": w["name"], "display_name": w["display_name"],
                        "active": bool(w["active"]), "days": days,
                        "metres": sum(days.values()), "pay": float(pay),
                        "pay_text": format_rupees(pay)})

    names = {w["id"]: w["display_name"] for w in db.list_weavers(conn, shed_id)}
    number_of_days = (end - start).days + 1
    looms = []
    for l in db.list_looms(conn, shed_id):
        days: dict[str, int] = {}
        for r in rows:
            if r["loom"] == l["number"]:
                days[r["day"]] = days.get(r["day"], 0) + r["metres"]
        metres = sum(days.values())
        looms.append({"number": l["number"], "weaver_id": l["weaver_id"],
                      "weaver": names.get(l["weaver_id"]), "days": days, "metres": metres,
                      "per_day": metres / number_of_days})
    typical = median([l["metres"] for l in looms]) if looms else 0
    for l in looms:
        l["behind"] = bool(typical) and l["metres"] < BEHIND_SHARE * typical

    intervals = stoppage_intervals(conn, shed_id, lo, hi, now)
    total_pay = sum((_money(r["metres"], r["rate"]) for r in rows), Decimal(0))
    pending = conn.execute("SELECT COUNT(*) FROM entries WHERE shed_id = ? AND status = 'pending' "
                           "AND created_at >= ? AND created_at < ?", (shed_id, lo, hi)).fetchone()[0]
    return {
        "start": start.isoformat(), "end": end.isoformat(), "days": _days(start, end),
        "rate": settings["piece_rate_per_metre"],
        "weavers": weavers,
        "totals": {"metres": sum(r["metres"] for r in rows), "pay": float(total_pay),
                   "pay_text": format_rupees(total_pay)},
        "looms": looms,
        "stoppages": {"minutes": int(sum(i["seconds"] for i in intervals) // 60),
                      "by_reason": _grouped(intervals, "reason", "reason"),
                      "by_loom": _grouped(intervals, "loom", "loom")},
        "pending": pending,
    }


def payslip(conn: sqlite3.Connection, weaver_id: int, start: date, end: date,
            lang: str = "mr") -> dict:
    """One weaver's pay for a period: every day (zero days included), the rates
    used, and the total. `text` is the one-line spoken summary in `lang`."""
    weaver = db.get_weaver_by_id(conn, weaver_id)
    shed = db.get_shed(conn, weaver["shed_id"])
    lo, hi = period_bounds(start, end)
    rows = _output_rows(conn, shed["id"], lo, hi, weaver_id)
    days = []
    for day in _days(start, end):
        mine = [r for r in rows if r["day"] == day]
        pay = sum((_money(r["metres"], r["rate"]) for r in mine), Decimal(0))
        days.append({"date": day, "metres": sum(r["metres"] for r in mine), "pay": float(pay)})
    total = sum((_money(r["metres"], r["rate"]) for r in rows), Decimal(0))
    metres = sum(r["metres"] for r in rows)
    return {"weaver": {"id": weaver["id"], "name": weaver["name"],
                       "display_name": weaver["display_name"]},
            "shed": shed["name"], "start": start.isoformat(), "end": end.isoformat(),
            "days": days, "metres": metres, "pay": float(total), "pay_text": format_rupees(total),
            "rates": sorted({float(r["rate"]) for r in rows}),
            "text": payslip_text(weaver["display_name"], start, end, metres, total, lang)}


# --- the 8 pm summary ----------------------------------------------------------

SUMMARY_HOUR = 20     # 8 pm, shed time
CATCH_UP_DAYS = 7     # missed summaries are made for at most this many days back


def day_summary(conn: sqlite3.Connection, shed_id: int, day: date, until: datetime) -> dict:
    """What happened in a shed from midnight on `day` until `until`: metres and
    pay, metres per weaver, the lowest loom, stoppages and why, and entries still
    waiting for a yes or no. Language-free: summary_text() words it."""
    lo = datetime.combine(day, datetime.min.time()).isoformat()
    # Up to and including `until` (stored times have whole seconds).
    hi = (until.replace(microsecond=0) + timedelta(seconds=1)).isoformat()
    rows = _output_rows(conn, shed_id, lo, hi)
    per_weaver: dict[int, int] = {}
    per_loom: dict[int, int] = {}
    for r in rows:
        per_weaver[r["weaver_id"]] = per_weaver.get(r["weaver_id"], 0) + r["metres"]
        per_loom[r["loom"]] = per_loom.get(r["loom"], 0) + r["metres"]
    weavers = [{"id": w["id"], "name": w["name"], "display_name": w["display_name"],
                "metres": per_weaver[w["id"]]}
               for w in db.list_weavers(conn, shed_id) if per_weaver.get(w["id"])]
    lowest = None
    if rows:
        looms = range(1, db.get_settings(conn, shed_id)["loom_count"] + 1)
        n = min(looms, key=lambda x: (per_loom.get(x, 0), x))
        lowest = {"loom": n, "metres": per_loom.get(n, 0)}
    intervals = stoppage_intervals(conn, shed_id, lo, hi, until)
    pay = sum((_money(r["metres"], r["rate"]) for r in rows), Decimal(0))
    pending = conn.execute("SELECT COUNT(*) FROM entries WHERE shed_id = ? AND status = 'pending' "
                           "AND created_at >= ? AND created_at < ?", (shed_id, lo, hi)).fetchone()[0]
    return {"day": day.isoformat(), "until": until.replace(microsecond=0).isoformat(),
            "total_metres": sum(r["metres"] for r in rows), "total_pay": float(pay),
            "pay_text": format_rupees(pay), "weavers": weavers, "lowest": lowest,
            "stoppages": {"minutes": int(sum(i["seconds"] for i in intervals) // 60),
                          "by_reason": _grouped(intervals, "reason", "reason")},
            "pending": pending}


def summary_text(data: dict, lang: str = "mr", so_far: bool = False) -> str:
    """"9 डिसेंबरचा हिशोब. एकूण 336 मीटर, 840 रुपये. गणेश 90, ... मीटर. ..."."""
    day = date.fromisoformat(data["day"])
    parts = [t(lang, "summary_head_today") if so_far
             else t(lang, "summary_head", date=period_text(day, day, lang))]
    if data["total_metres"]:
        parts.append(t(lang, "summary_total", metres=data["total_metres"], rupees=data["pay_text"]))
        parts.append(t(lang, "summary_weavers", list=", ".join(
            f"{w['display_name']} {w['metres']}" for w in data["weavers"])))
        if data["lowest"]:
            parts.append(t(lang, "summary_lowest", **data["lowest"]))
    stops = data["stoppages"]
    if stops["minutes"]:
        reasons = ", ".join(f"{reason_text(lang, r['reason']) or t(lang, 'reason_other')} "
                            f"{duration(r['minutes'], lang)}" for r in stops["by_reason"])
        parts.append(t(lang, "summary_stops", duration=duration(stops["minutes"], lang),
                       reasons=reasons))
    elif data["total_metres"]:
        parts.append(t(lang, "summary_no_stops"))
    if data["pending"] == 1:
        parts.append(t(lang, "summary_pending_one"))
    elif data["pending"] > 1:
        parts.append(t(lang, "summary_pending_many", count=data["pending"]))
    if len(parts) == 1:
        parts.append(t(lang, "summary_empty_today" if so_far else "summary_empty"))
    return " ".join(parts)


def ensure_daily_summaries(conn: sqlite3.Connection, shed_id: int, now: datetime) -> list[dict]:
    """Store the 8 pm summary for every day whose 8 pm has passed and that has
    none yet: today once it's 8 pm, and any days missed while the server was off
    (up to CATCH_UP_DAYS back). Days before the shed existed are skipped, unless
    the shed already has entries on them. Returns the summaries just made."""
    shed = db.get_shed(conn, shed_id)
    created = datetime.fromisoformat(shed["created_at"])
    first = db.first_entry_day(conn, shed_id)
    start = min(created.date(), date.fromisoformat(first)) if first else created.date()
    start = max(start, now.date() - timedelta(days=CATCH_UP_DAYS))
    made = []
    day = start
    while day <= now.date():
        cutoff = datetime.combine(day, datetime.min.time()).replace(hour=SUMMARY_HOUR)
        had_entries = first is not None and first <= day.isoformat()
        if (now >= cutoff and (cutoff > created or had_entries)
                and not db.has_summary(conn, shed_id, day.isoformat())):
            data = day_summary(conn, shed_id, day, cutoff)
            if db.save_summary(conn, shed_id, day.isoformat(), data, now):
                made.append(data)
        day += timedelta(days=1)
    return made


def payslip_text(name: str, start: date, end: date, metres: int, pay: Decimal,
                 lang: str) -> str:
    return t(lang, "payslip", name=name, period=period_text(start, end, lang), metres=metres,
             rupees=format_rupees(pay))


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

    if intent in ("lowest_loom_today", "stoppage_time_today", "day_summary") and role != "owner":
        return _reply(intent, t(lang, "owner_only"), {"error": "owner_only"})

    if intent == "day_summary":   # "आजचा हिशोब?": today so far
        data = day_summary(conn, shed_id, now.date(), now)
        return _reply(intent, summary_text(data, lang, so_far=True), data)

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
