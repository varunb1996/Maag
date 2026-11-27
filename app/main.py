"""FastAPI app: the voice bookkeeping flow over HTTP, plus the static front end.

Flow for an entry:
  POST /api/parse    "सात नंबरवर आज 42 मीटर" -> pending entry, "माग 7, 42 मीटर. बरोबर?"
  POST /api/confirm  "हो"   -> confirmed
                     "नाही" -> asks only for the field in doubt ("किती मीटर?")
                     a number / correction -> updates that field and reads back again
Questions:
  POST /api/ask      "गणेशचे या आठवड्याचे किती पैसे?" -> spoken answer
  GET  /api/owner/summary -> weekly metres and wages per weaver
"""

from __future__ import annotations

import functools
import os
import threading
from pathlib import Path
from typing import Callable, Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import db
from app.numbers import find_numbers, spoken_marathi
from app.parser import parse
from app.queries import answer, format_rupees, weaver_week

STATIC = Path(__file__).parent / "static"

LOG_INTENTS = {"log_output", "log_stop", "log_start"}
QUESTION_INTENTS = {"weaver_week_pay", "weaver_week_metres", "my_week_pay", "my_week_metres",
                    "lowest_loom_today", "stoppage_time_today"}
REASON_TEXT = {
    "warp_break": "ताणा तुटला", "weft_break": "बाणा तुटला", "beam_change": "बीम बदल",
    "power_cut": "लाईट गेली", "mechanical": "मशीन बिघाड", "yarn_shortage": "धागा संपला",
    "other": None,
}
TEXT_NOT_UNDERSTOOD = "समजले नाही. पुन्हा सांगा."
TEXT_CANCELLED = "रद्द केले."


class ParseRequest(BaseModel):
    transcript: str
    alternatives: list[str] = Field(default_factory=list)
    role: Literal["weaver", "owner"] = "weaver"
    weaver_id: int | None = None
    language: str = ""


class ConfirmRequest(BaseModel):
    entry_id: int
    answer: str


class AskRequest(BaseModel):
    transcript: str
    alternatives: list[str] = Field(default_factory=list)
    role: Literal["weaver", "owner"] = "owner"
    weaver_id: int | None = None


def _entry_json(row) -> dict:
    keys = ("id", "type", "loom", "metres", "reason", "weaver_id", "status",
            "confidence", "transcript", "created_at")
    return {k: row[k] for k in keys}


def _is_complete(p: dict) -> bool:
    return (p["intent"] in LOG_INTENTS and p["confidence"] == "high" and not p["missing"]) \
        or p["intent"] in QUESTION_INTENTS


def pick_best(candidates: list[str], **parse_kwargs) -> tuple[str, dict]:
    """First alternative that gives a complete entry or a question; else the
    first one that is at least an entry; else the first one."""
    parsed = [(t, parse(t, **parse_kwargs)) for t in candidates if t and t.strip()]
    if not parsed:
        return "", parse("")
    for pred in (_is_complete, lambda p: p["intent"] in LOG_INTENTS):
        for t, p in parsed:
            if pred(p):
                return t, p
    return parsed[0]


def prompt_for(entry, settings: dict, doubt: str | None = None) -> tuple[str, str | None]:
    """Read-back text for an entry and the field we are asking for (None = yes/no)."""
    loom, metres, is_output = entry["loom"], entry["metres"], entry["type"] == "output"
    loom_ok = loom is not None and 1 <= loom <= settings["loom_count"]
    metres_ok = metres is not None and 1 <= metres <= settings["max_metres_per_entry"]

    if loom is not None and not loom_ok:
        return (f"माग {loom}? शेडमध्ये फक्त {settings['loom_count']} माग आहेत. "
                "कोणता माग?"), "loom"
    if loom is None or doubt == "loom":
        prefix = f"{metres} मीटर. " if is_output and metres_ok else ""
        return prefix + "कोणता माग?", "loom"
    if is_output and metres is not None and not metres_ok:
        return f"माग {loom}: {metres} मीटर शक्य नाही. किती मीटर?", "metres"
    if is_output and (metres is None or doubt == "metres"):
        return f"माग {loom}. किती मीटर?", "metres"

    if is_output:
        return f"माग {loom}, {metres} मीटर. बरोबर?", None
    if entry["type"] == "start":
        return f"माग {loom} चालू झाला. बरोबर?", None
    reason = REASON_TEXT.get(entry["reason"])
    return (f"माग {loom} बंद, {reason}. बरोबर?" if reason else f"माग {loom} बंद. बरोबर?"), None


def spoken(endpoint: Callable) -> Callable:
    """Add `speech` to an endpoint's reply: its `text` with numbers as Marathi
    words, so the voice says बेचाळीस and not "forty-two". `text` keeps digits
    for the screen."""
    @functools.wraps(endpoint)
    def wrapper(*args, **kwargs):
        reply = endpoint(*args, **kwargs)
        reply["speech"] = spoken_marathi(reply["text"])
        return reply
    return wrapper


def create_app(db_path: str | None = None, clock: Callable = db.now_ist) -> FastAPI:
    db_path = db_path or os.environ.get("MAAG_DB", "data/maag.db")
    if db_path != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = db.connect(db_path)
    db.init_db(conn)
    db.seed(conn, now=clock())
    lock = threading.Lock()   # one SQLite connection shared across request threads
    doubts: dict[int, str] = {}  # pending entry id -> field the weaver said was wrong

    app = FastAPI(title="Maag", description="Voice bookkeeping for powerloom sheds")
    app.state.conn = conn

    def parse_kwargs() -> dict:
        s = db.get_settings(conn)
        weavers = {}
        for w in db.list_weavers(conn):
            weavers[w["display_name"]] = w["name"]
            weavers[w["name"].lower()] = w["name"]
        return {"loom_count": s["loom_count"], "max_metres": s["max_metres_per_entry"],
                "weavers": weavers}

    def check_weaver(role: str, weaver_id: int | None) -> None:
        if role != "weaver":
            return
        if weaver_id is None:
            raise HTTPException(400, "weaver_id is required for role 'weaver'")
        if db.get_weaver_by_id(conn, weaver_id) is None:
            raise HTTPException(404, "unknown weaver")

    def entry_reply(entry_id: int, *, understood: bool = True) -> dict:
        entry = db.get_entry(conn, entry_id)
        text, field = prompt_for(entry, db.get_settings(conn), doubts.get(entry_id))
        return {"entry_id": entry_id, "entry": _entry_json(entry), "text": text,
                "ask_field": field, "done": False, "understood": understood}

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/weavers")
    def weavers():
        with lock:
            return [{"id": w["id"], "name": w["name"], "display_name": w["display_name"]}
                    for w in db.list_weavers(conn)]

    @app.post("/api/parse")
    @spoken
    def parse_entry(req: ParseRequest):
        with lock:
            check_weaver(req.role, req.weaver_id)
            transcript, p = pick_best([req.transcript, *req.alternatives], **parse_kwargs())
            base = {"transcript": transcript, "parsed": p, "entry_id": None}

            if p["intent"] in QUESTION_INTENTS:
                a = answer(conn, p, role=req.role, weaver_id=req.weaver_id, now=clock())
                return {**base, "kind": "answer", **a}
            if p["intent"] not in LOG_INTENTS:
                return {**base, "kind": "not_understood", "text": TEXT_NOT_UNDERSTOOD}

            entry_id = db.add_entry(
                conn, type=p["type"], loom=p["loom"],
                metres=p["metres"] if p["type"] == "output" else None, reason=p["reason"],
                weaver_id=req.weaver_id if req.role == "weaver" else None,
                transcript=transcript, language=req.language, confidence=p["confidence"],
                status="pending", created_at=clock())
            return {**base, "kind": "entry", **entry_reply(entry_id)}

    @app.post("/api/confirm")
    @spoken
    def confirm(req: ConfirmRequest):
        with lock:
            entry = db.get_entry(conn, req.entry_id)
            if entry is None:
                raise HTTPException(404, "unknown entry")
            if entry["status"] != "pending":
                raise HTTPException(409, f"entry is already {entry['status']}")

            settings = db.get_settings(conn)
            _, asking = prompt_for(entry, settings, doubts.get(req.entry_id))
            p = parse(req.answer, **parse_kwargs())

            # Any loom / metres value in the answer is a correction.
            changes = {}
            if p["loom"] is not None:
                changes["loom"] = p["loom"]
            if p["metres"] is not None and entry["type"] == "output":
                changes["metres"] = p["metres"]
            if not changes and asking:
                nums = find_numbers(req.answer, digit_max=100_000)
                if len(nums) == 1:   # a bare number answers the question we asked
                    changes[asking] = nums[0].value
            if changes:
                db.update_entry(conn, req.entry_id, **changes)
                doubts.pop(req.entry_id, None)
                return entry_reply(req.entry_id)

            if p["intent"] == "no":
                if asking:           # "no" to "which loom?" means: forget this entry
                    db.set_entry_status(conn, req.entry_id, "rejected")
                    doubts.pop(req.entry_id, None)
                    return {**entry_reply(req.entry_id), "text": TEXT_CANCELLED,
                            "ask_field": None, "done": True}
                # Ask only for the field in doubt: metres for output, loom for a stop.
                doubts[req.entry_id] = "metres" if entry["type"] == "output" else "loom"
                return entry_reply(req.entry_id)

            if p["intent"] == "yes" and not asking:
                weaver_id = entry["weaver_id"] or db.weaver_for_loom(conn, entry["loom"])
                db.update_entry(conn, req.entry_id, status="confirmed", weaver_id=weaver_id)
                saved = db.get_entry(conn, req.entry_id)
                text, _ = prompt_for(saved, settings)
                return {**entry_reply(req.entry_id), "ask_field": None, "done": True,
                        "text": "जतन केले: " + text.removesuffix(" बरोबर?")}

            return entry_reply(req.entry_id, understood=False)

    @app.post("/api/ask")
    @spoken
    def ask(req: AskRequest):
        with lock:
            check_weaver(req.role, req.weaver_id)
            transcript, p = pick_best([req.transcript, *req.alternatives], **parse_kwargs())
            a = answer(conn, p, role=req.role, weaver_id=req.weaver_id, now=clock())
            return {"transcript": transcript, **a}

    @app.get("/api/owner/summary")
    def owner_summary():
        with lock:
            now = clock()
            rows = []
            for w in db.list_weavers(conn):
                week = weaver_week(conn, w["id"], now)
                rows.append({"id": w["id"], "name": w["name"], "display_name": w["display_name"],
                             "metres": week["metres"], "pay": float(week["pay"]),
                             "pay_text": format_rupees(week["pay"])})
            return {"rate": db.get_settings(conn)["piece_rate_per_metre"], "week_days": 7,
                    "weavers": rows, "total_metres": sum(r["metres"] for r in rows),
                    "total_pay": sum(r["pay"] for r in rows)}

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app

# Run with: uvicorn --factory app.main:create_app (no DB file is opened on import).
