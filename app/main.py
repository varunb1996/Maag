"""FastAPI app: sign-in, the voice bookkeeping flow, owner management, and the page.

Sign-in (identity always comes from the session cookie, never the request body):
  POST /api/auth/register   new shed + owner          POST /api/auth/owner   phone + password
  POST /api/auth/weaver     shed code + name + PIN    POST /api/auth/demo    try the demo shed
  POST /api/auth/logout     GET /api/me               GET /api/sheds/{code}/weavers

Flow for an entry:
  POST /api/parse    "सात नंबरवर आज 42 मीटर" -> pending entry, "माग 7, 42 मीटर. बरोबर?"
  POST /api/confirm  "हो"   -> confirmed
                     "नाही" -> asks only for the field in doubt ("किती मीटर?")
                     a number / correction -> updates that field and reads back again
Questions:
  POST /api/ask      "गणेशचे या आठवड्याचे किती पैसे?" -> spoken answer
Owner:
  GET  /api/owner/summary       weekly metres and wages per weaver
  GET/PUT /api/owner/settings   rate, looms, limit, shed name and code
  GET/POST /api/owner/weavers, PATCH /api/owner/weavers/{id}, PUT /api/owner/looms/{n}

Languages: every reply has `text` in `lang` (what the screen shows) and
`speech` in `speech_lang` (the language of the voice that will read it,
numbers spelled out). A Hindi voice therefore always gets a Hindi
sentence, never a Marathi one.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import auth, db
from app.messages import reason_text, t
from app.numbers import find_numbers, spoken_text
from app.parser import parse
from app.queries import (answer, day_summary, ensure_daily_summaries, format_rupees, payslip,
                         period_bounds, period_report, summary_text, weaver_week)

STATIC = Path(__file__).parent / "static"

LOG_INTENTS = {"log_output", "log_stop", "log_start"}
QUESTION_INTENTS = {"weaver_week_pay", "weaver_week_metres", "my_week_pay", "my_week_metres",
                    "lowest_loom_today", "stoppage_time_today", "day_summary"}
SUMMARY_TIMER_SECONDS = 60   # how often the server checks whether it's time for the 8 pm summary

Lang = Literal["mr", "hi"]
Pin = Field(pattern=r"^\d{4}$")


# --- request bodies -----------------------------------------------------

class Voiced(BaseModel):
    lang: Lang = "mr"                 # screen text
    speech_lang: Lang | None = None   # voice; defaults to `lang`


class ParseRequest(Voiced):
    transcript: str
    alternatives: list[str] = Field(default_factory=list)
    language: str = ""                # recogniser language, stored with the entry


class ConfirmRequest(Voiced):
    entry_id: int
    answer: str


class AskRequest(Voiced):
    transcript: str
    alternatives: list[str] = Field(default_factory=list)


class RegisterRequest(BaseModel):
    shed_name: str = Field(min_length=1, max_length=80)
    owner_name: str = Field(min_length=1, max_length=80)
    phone: str = Field(pattern=r"^\d{10}$")
    password: str = Field(min_length=6, max_length=128)
    loom_count: int = Field(ge=1, le=500)
    piece_rate_per_metre: float = Field(gt=0, le=1000)
    max_metres_per_entry: int = Field(default=150, ge=1, le=10_000)


class OwnerLogin(BaseModel):
    phone: str
    password: str


class WeaverLogin(BaseModel):
    shed_code: str
    weaver_id: int
    pin: str


class DemoLogin(BaseModel):
    role: Literal["owner", "weaver"]
    weaver: str | None = None


class SettingsUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    piece_rate_per_metre: float | None = Field(default=None, gt=0, le=1000)
    loom_count: int | None = Field(default=None, ge=1, le=500)
    max_metres_per_entry: int | None = Field(default=None, ge=1, le=10_000)


class NewWeaver(BaseModel):
    display_name: str = Field(min_length=1, max_length=60)
    name: str | None = Field(default=None, min_length=1, max_length=60)
    language_group: Literal["mr", "mr+hi", "mr+en", "hi"] = "mr"
    pin: str = Pin


class WeaverUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=60)
    language_group: Literal["mr", "mr+hi", "mr+en", "hi"] | None = None
    pin: str | None = Field(default=None, pattern=r"^\d{4}$")
    active: bool | None = None


class LoomAssign(BaseModel):
    weaver_id: int | None = None


Reason = Literal["warp_break", "weft_break", "beam_change", "power_cut", "mechanical",
                 "yarn_shortage", "other"]


class EntryCorrection(BaseModel):
    loom: int | None = None
    metres: int | None = None
    weaver_id: int | None = None
    reason: Reason | None = None
    status: Literal["confirmed", "rejected"] | None = None
    note: str = Field(default="", max_length=200)


MAX_PERIOD_DAYS = 366


def period(start: str = Query(...), end: str = Query(...)) -> tuple[date, date]:
    """A dashboard period: two ISO dates, start <= end, at most a year."""
    try:
        first, last = date.fromisoformat(start), date.fromisoformat(end)
    except ValueError:
        raise HTTPException(422, "dates must look like 2026-12-09")
    if first > last or (last - first).days >= MAX_PERIOD_DAYS:
        raise HTTPException(422, "the period must run forwards and be at most a year")
    return first, last


@dataclass(frozen=True)
class Session:
    token_hash: str
    shed_id: int
    role: str          # "owner" or "weaver"
    user_id: int

    @property
    def weaver_id(self) -> int | None:
        return self.user_id if self.role == "weaver" else None


# --- read-back text -----------------------------------------------------

def voiced(reply: dict, text_in: Callable[[str], str], req: Voiced) -> dict:
    """Add `text` (screen language) and `speech` (voice language, numbers as words)."""
    speech_lang = req.speech_lang or req.lang
    reply["text"] = text_in(req.lang)
    reply["speech"] = spoken_text(text_in(speech_lang), speech_lang)
    return reply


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


def statement(entry, lang: str = "mr") -> str:
    """What the entry says: "माग 7, 42 मीटर." / "मशीन 7 बंद, ताना टूटा."."""
    loom = entry["loom"]
    if entry["type"] == "output":
        return t(lang, "confirm_output", loom=loom, metres=entry["metres"])
    if entry["type"] == "start":
        return t(lang, "confirm_start", loom=loom)
    reason = reason_text(lang, entry["reason"])
    return (t(lang, "confirm_stop_reason", loom=loom, reason=reason) if reason
            else t(lang, "confirm_stop", loom=loom))


def prompt_for(entry, settings: dict, doubt: str | None = None,
               lang: str = "mr") -> tuple[str, str | None]:
    """Read-back text for an entry and the field we are asking for (None = yes/no)."""
    loom, metres, is_output = entry["loom"], entry["metres"], entry["type"] == "output"
    loom_ok = loom is not None and 1 <= loom <= settings["loom_count"]
    metres_ok = metres is not None and 1 <= metres <= settings["max_metres_per_entry"]

    if loom is not None and not loom_ok:
        return t(lang, "loom_out_of_range", loom=loom, count=settings["loom_count"]), "loom"
    if loom is None or doubt == "loom":
        prefix = t(lang, "metres_prefix", metres=metres) + " " if is_output and metres_ok else ""
        return prefix + t(lang, "ask_loom"), "loom"
    if is_output and metres is not None and not metres_ok:
        return t(lang, "metres_impossible", loom=loom, metres=metres), "metres"
    if is_output and (metres is None or doubt == "metres"):
        return t(lang, "ask_metres", loom=loom), "metres"
    return f"{statement(entry, lang)} {t(lang, 'is_it_right')}", None


# --- the app ------------------------------------------------------------

def create_app(db_path: str | None = None, clock: Callable[[], datetime] = db.now_ist) -> FastAPI:
    db_path = db_path or os.environ.get("MAAG_DB", "data/maag.db")
    if db_path != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = db.connect(db_path)
    db.init_db(conn, now=clock())
    db.seed(conn, now=clock())
    lock = threading.RLock()     # one SQLite connection shared across request threads
    doubts: dict[int, str] = {}  # pending entry id -> field the weaver said was wrong

    def run_daily_summaries() -> list[dict]:
        """Make any 8 pm summaries that are due, for every shed. Safe to call often."""
        with lock:
            now = clock()
            return [s for shed in db.list_sheds(conn)
                    for s in ensure_daily_summaries(conn, shed["id"], now)]

    @asynccontextmanager
    async def lifespan(_app):
        # While the server runs, check every minute whether it's 8 pm somewhere.
        # Opening the app also makes any summary that's due, so a server that was
        # asleep at 8 pm still catches up.
        stop = threading.Event()

        def timer():
            while True:
                try:
                    run_daily_summaries()
                except Exception:   # never let the timer die; the next tick retries
                    logging.exception("daily summary timer")
                if stop.wait(SUMMARY_TIMER_SECONDS):
                    return
        thread = threading.Thread(target=timer, name="daily-summaries", daemon=True)
        thread.start()
        yield
        stop.set()

    app = FastAPI(title="Maag", description="Voice bookkeeping for powerloom sheds",
                  lifespan=lifespan)
    app.state.conn = conn
    app.state.run_daily_summaries = run_daily_summaries

    @app.middleware("http")
    async def always_revalidate(request, call_next):
        # The page and its JS/CSS must never be served stale from the browser
        # cache after an update; "no-cache" still allows cheap 304 replies.
        response = await call_next(request)
        path = request.url.path
        if path == "/" or path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    # --- sessions ---------------------------------------------------------

    def current(request: Request) -> Session:
        token = request.cookies.get(auth.COOKIE)
        with lock:
            row = db.get_session(conn, auth.token_hash(token)) if token else None
            if row is None or datetime.fromisoformat(row["expires_at"]) <= clock():
                raise HTTPException(401, "not signed in")
            return Session(row["token_hash"], row["shed_id"], row["role"], row["user_id"])

    def owner_only(session: Session = Depends(current)) -> Session:
        if session.role != "owner":
            raise HTTPException(403, "owners only")
        return session

    def start_session(request: Request, response: Response, *, shed_id: int, role: str,
                      user_id: int) -> dict:
        token = auth.new_token()
        now = clock()
        length = auth.SESSION_LENGTH[role]
        db.create_session(conn, token_hash=auth.token_hash(token), shed_id=shed_id, role=role,
                          user_id=user_id, created_at=now, expires_at=now + length)
        response.set_cookie(auth.COOKIE, token, max_age=int(length.total_seconds()),
                            httponly=True, samesite="lax", path="/",
                            secure=request.url.scheme == "https")
        return me_payload(Session("", shed_id, role, user_id))

    def me_payload(session: Session) -> dict:
        shed = db.get_shed(conn, session.shed_id)
        if session.role == "owner":
            owner = db.get_owner(conn, session.user_id)
            user = {"id": owner["id"], "name": owner["name"], "display_name": owner["name"]}
        else:
            w = db.get_weaver_by_id(conn, session.user_id)
            user = {"id": w["id"], "name": w["name"], "display_name": w["display_name"]}
        return {"role": session.role, "user": user, "shed": {
            "id": shed["id"], "name": shed["name"], "code": shed["code"],
            "is_demo": bool(shed["is_demo"]), **db.get_settings(conn, shed["id"])}}

    def check_secret(table: str, row: sqlite3.Row, secret: str, verified: str | None) -> None:
        """Raise 429 while locked, 401 on a wrong secret (counting it); reset on success."""
        now = clock()
        failed = row["failed_logins"]
        if row["locked_until"]:
            if now < datetime.fromisoformat(row["locked_until"]):
                raise HTTPException(429, "too many attempts, try again in a few minutes")
            failed = 0   # the lock has run out: start counting again
        if auth.verify_secret(secret, verified):
            db.set_login_state(conn, table, row["id"], failed_logins=0, locked_until=None)
            return
        failed += 1
        locked = db.ts(now + auth.LOCK_FOR) if failed >= auth.MAX_FAILURES else None
        db.set_login_state(conn, table, row["id"], failed_logins=failed, locked_until=locked)
        raise HTTPException(401, "wrong phone number or password" if table == "owners"
                            else "wrong PIN")

    # --- sign-in endpoints --------------------------------------------------

    @app.post("/api/auth/register")
    def register(body: RegisterRequest, request: Request, response: Response):
        with lock:
            if db.get_owner_by_phone(conn, body.phone):
                raise HTTPException(409, "this phone number already has a shed")
            shed_id = db.create_shed(conn, name=body.shed_name, loom_count=body.loom_count,
                                     piece_rate_per_metre=body.piece_rate_per_metre,
                                     max_metres_per_entry=body.max_metres_per_entry,
                                     now=clock())
            owner_id = db.create_owner(conn, shed_id=shed_id, name=body.owner_name,
                                       phone=body.phone,
                                       password_hash=auth.hash_secret(body.password), now=clock())
            conn.commit()
            return start_session(request, response, shed_id=shed_id, role="owner",
                                 user_id=owner_id)

    @app.post("/api/auth/owner")
    def owner_login(body: OwnerLogin, request: Request, response: Response):
        with lock:
            owner = db.get_owner_by_phone(conn, body.phone)
            if owner is None:
                auth.verify_secret(body.password, auth.demo_pin_hash("timing"))  # same delay
                raise HTTPException(401, "wrong phone number or password")
            check_secret("owners", owner, body.password, owner["password_hash"])
            return start_session(request, response, shed_id=owner["shed_id"], role="owner",
                                 user_id=owner["id"])

    @app.post("/api/auth/weaver")
    def weaver_login(body: WeaverLogin, request: Request, response: Response):
        with lock:
            shed = db.get_shed_by_code(conn, body.shed_code)
            weaver = db.get_weaver_by_id(conn, body.weaver_id)
            if (shed is None or weaver is None or weaver["shed_id"] != shed["id"]
                    or not weaver["active"]):
                raise HTTPException(401, "wrong PIN")
            check_secret("weavers", weaver, body.pin, weaver["pin_hash"])
            return start_session(request, response, shed_id=shed["id"], role="weaver",
                                 user_id=weaver["id"])

    @app.post("/api/auth/demo")
    def demo_login(body: DemoLogin, request: Request, response: Response):
        with lock:
            shed_id = db.demo_shed_id(conn)
            if shed_id is None:
                raise HTTPException(404, "no demo shed")
            if body.role == "owner":
                user_id = db.demo_owner(conn, shed_id)["id"]
            else:
                weaver = db.get_weaver(conn, shed_id, body.weaver or "")
                if weaver is None or not weaver["active"]:
                    raise HTTPException(404, "no such weaver in the demo shed")
                user_id = weaver["id"]
            return start_session(request, response, shed_id=shed_id, role=body.role,
                                 user_id=user_id)

    @app.post("/api/auth/logout")
    def logout(request: Request, response: Response):
        token = request.cookies.get(auth.COOKIE)
        with lock:
            if token:
                db.delete_session(conn, auth.token_hash(token))
        response.delete_cookie(auth.COOKIE, path="/")
        return {"ok": True}

    @app.get("/api/me")
    def me(session: Session = Depends(current)):
        with lock:
            return me_payload(session)

    @app.get("/api/sheds/{code}/weavers")
    def shed_weavers(code: str):
        """Names for the weaver sign-in screen. Only active weavers, only names."""
        with lock:
            shed = db.get_shed_by_code(conn, code)
            if shed is None:
                raise HTTPException(404, "no shed with this code")
            return [{"id": w["id"], "display_name": w["display_name"]}
                    for w in db.list_weavers(conn, shed["id"], active_only=True)]

    # --- the voice flow -----------------------------------------------------

    def parse_kwargs(shed_id: int) -> dict:
        s = db.get_settings(conn, shed_id)
        weavers = {}
        for w in db.list_weavers(conn, shed_id):
            weavers[w["display_name"]] = w["name"]
            weavers[w["name"].lower()] = w["name"]
        return {"loom_count": s["loom_count"], "max_metres": s["max_metres_per_entry"],
                "weavers": weavers}

    def entry_reply(entry_id: int, req: Voiced, *, understood: bool = True,
                    done: bool = False, text_in: Callable[[str], str] | None = None) -> dict:
        """Reply about one entry. By default the text is its read-back /
        question; `text_in` replaces it (e.g. "saved", "cancelled")."""
        entry = db.get_entry(conn, entry_id)
        settings, doubt = db.get_settings(conn, entry["shed_id"]), doubts.get(entry_id)
        _, field = prompt_for(entry, settings, doubt)
        text_in = text_in or (lambda lang: prompt_for(entry, settings, doubt, lang)[0])
        reply = {"entry_id": entry_id, "entry": _entry_json(entry),
                 "ask_field": None if done else field, "done": done, "understood": understood}
        return voiced(reply, text_in, req)

    def answer_reply(base: dict, p: dict, req: Voiced, session: Session) -> dict:
        now = clock()

        def ask(lang):
            return answer(conn, p, shed_id=session.shed_id, role=session.role,
                          weaver_id=session.weaver_id, now=now, lang=lang)
        reply = {**base, **ask(req.lang)}
        return voiced(reply, lambda lang: ask(lang)["text"], req)

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC / "index.html")

    @app.post("/api/parse")
    def parse_entry(req: ParseRequest, session: Session = Depends(current)):
        with lock:
            transcript, p = pick_best([req.transcript, *req.alternatives],
                                      **parse_kwargs(session.shed_id))
            base = {"transcript": transcript, "parsed": p, "entry_id": None}

            if p["intent"] in QUESTION_INTENTS:
                return answer_reply({**base, "kind": "answer"}, p, req, session)
            if p["intent"] not in LOG_INTENTS:
                return voiced({**base, "kind": "not_understood"},
                              lambda lang: t(lang, "not_understood"), req)

            entry_id = db.add_entry(
                conn, shed_id=session.shed_id, type=p["type"], loom=p["loom"],
                metres=p["metres"] if p["type"] == "output" else None, reason=p["reason"],
                weaver_id=session.weaver_id, transcript=transcript, language=req.language,
                confidence=p["confidence"], status="pending", created_at=clock())
            return {**base, "kind": "entry", **entry_reply(entry_id, req)}

    @app.post("/api/confirm")
    def confirm(req: ConfirmRequest, session: Session = Depends(current)):
        with lock:
            entry = db.get_entry(conn, req.entry_id)
            # Another shed's entry, or (for a weaver) someone else's: as if it didn't exist.
            if (entry is None or entry["shed_id"] != session.shed_id
                    or (session.role == "weaver" and entry["weaver_id"] != session.user_id)):
                raise HTTPException(404, "unknown entry")
            if entry["status"] != "pending":
                raise HTTPException(409, f"entry is already {entry['status']}")

            settings = db.get_settings(conn, session.shed_id)
            _, asking = prompt_for(entry, settings, doubts.get(req.entry_id))
            p = parse(req.answer, **parse_kwargs(session.shed_id))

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
                return entry_reply(req.entry_id, req)

            if p["intent"] == "no":
                if asking:           # "no" to "which loom?" means: forget this entry
                    db.set_entry_status(conn, req.entry_id, "rejected")
                    doubts.pop(req.entry_id, None)
                    return entry_reply(req.entry_id, req, done=True,
                                       text_in=lambda lang: t(lang, "cancelled"))
                # Ask only for the field in doubt: metres for output, loom for a stop.
                doubts[req.entry_id] = "metres" if entry["type"] == "output" else "loom"
                return entry_reply(req.entry_id, req)

            if p["intent"] == "yes" and not asking:
                weaver_id = (entry["weaver_id"]
                             or db.weaver_for_loom(conn, session.shed_id, entry["loom"]))
                db.confirm_entry(conn, req.entry_id, weaver_id)   # also records today's rate
                saved = db.get_entry(conn, req.entry_id)
                return entry_reply(req.entry_id, req, done=True,
                                   text_in=lambda lang: f"{t(lang, 'saved')} {statement(saved, lang)}")

            return entry_reply(req.entry_id, req, understood=False)

    @app.post("/api/ask")
    def ask(req: AskRequest, session: Session = Depends(current)):
        with lock:
            transcript, p = pick_best([req.transcript, *req.alternatives],
                                      **parse_kwargs(session.shed_id))
            return answer_reply({"transcript": transcript}, p, req, session)

    # --- owner pages --------------------------------------------------------

    def owned_weaver(session: Session, weaver_id: int) -> sqlite3.Row:
        weaver = db.get_weaver_by_id(conn, weaver_id)
        if weaver is None or weaver["shed_id"] != session.shed_id:
            raise HTTPException(404, "no such weaver in this shed")
        return weaver

    def weaver_json(conn_, w: sqlite3.Row, looms: list[sqlite3.Row]) -> dict:
        return {"id": w["id"], "name": w["name"], "display_name": w["display_name"],
                "language_group": w["language_group"], "active": bool(w["active"]),
                "looms": [l["number"] for l in looms if l["weaver_id"] == w["id"]]}

    @app.get("/api/owner/summary")
    def owner_summary(session: Session = Depends(owner_only)):
        with lock:
            now = clock()
            rows = []
            for w in db.list_weavers(conn, session.shed_id):
                week = weaver_week(conn, w["id"], now)
                rows.append({"id": w["id"], "name": w["name"], "display_name": w["display_name"],
                             "metres": week["metres"], "pay": float(week["pay"]),
                             "pay_text": format_rupees(week["pay"])})
            return {"rate": db.get_settings(conn, session.shed_id)["piece_rate_per_metre"],
                    "week_days": 7, "weavers": rows,
                    "total_metres": sum(r["metres"] for r in rows),
                    "total_pay": sum(r["pay"] for r in rows)}

    @app.get("/api/owner/settings")
    def get_settings(session: Session = Depends(owner_only)):
        with lock:
            shed = db.get_shed(conn, session.shed_id)
            return {"name": shed["name"], "code": shed["code"], "is_demo": bool(shed["is_demo"]),
                    **db.get_settings(conn, session.shed_id),
                    "looms": [dict(l) for l in db.list_looms(conn, session.shed_id)]}

    @app.put("/api/owner/settings")
    def put_settings(body: SettingsUpdate, session: Session = Depends(owner_only)):
        with lock:
            values = body.model_dump(exclude_none=True)
            if values:
                db.update_settings(conn, session.shed_id, **values)
            return get_settings(session)

    @app.get("/api/owner/weavers")
    def get_weavers(session: Session = Depends(owner_only)):
        with lock:
            looms = db.list_looms(conn, session.shed_id)
            return [weaver_json(conn, w, looms) for w in db.list_weavers(conn, session.shed_id)]

    @app.post("/api/owner/weavers", status_code=201)
    def post_weaver(body: NewWeaver, session: Session = Depends(owner_only)):
        with lock:
            name = (body.name or body.display_name).strip()
            if db.get_weaver(conn, session.shed_id, name):
                raise HTTPException(409, "a weaver with this name already exists")
            weaver_id = db.add_weaver(conn, shed_id=session.shed_id, name=name,
                                      display_name=body.display_name.strip(),
                                      language_group=body.language_group,
                                      pin_hash=auth.hash_secret(body.pin))
            return weaver_json(conn, db.get_weaver_by_id(conn, weaver_id),
                               db.list_looms(conn, session.shed_id))

    @app.patch("/api/owner/weavers/{weaver_id}")
    def patch_weaver(weaver_id: int, body: WeaverUpdate, session: Session = Depends(owner_only)):
        with lock:
            owned_weaver(session, weaver_id)
            fields = body.model_dump(exclude_none=True)
            if "pin" in fields:
                fields["pin_hash"] = auth.hash_secret(fields.pop("pin"))
                fields.update(failed_logins=0, locked_until=None)
            if "active" in fields:
                fields["active"] = int(fields["active"])
            if fields:
                db.update_weaver(conn, weaver_id, **fields)
            if body.pin is not None or body.active is False:
                db.delete_sessions_for(conn, "weaver", weaver_id)  # sign them out everywhere
            return weaver_json(conn, db.get_weaver_by_id(conn, weaver_id),
                               db.list_looms(conn, session.shed_id))

    @app.put("/api/owner/looms/{number}")
    def put_loom(number: int, body: LoomAssign, session: Session = Depends(owner_only)):
        with lock:
            if not 1 <= number <= db.get_settings(conn, session.shed_id)["loom_count"]:
                raise HTTPException(404, "no such loom in this shed")
            if body.weaver_id is not None:
                owned_weaver(session, body.weaver_id)
            db.assign_loom(conn, session.shed_id, number, body.weaver_id)
            return {"number": number, "weaver_id": body.weaver_id}

    # --- owner dashboard ---------------------------------------------------

    @app.get("/api/owner/report")
    def owner_report(when: tuple[date, date] = Depends(period),
                     session: Session = Depends(owner_only)):
        with lock:
            return period_report(conn, session.shed_id, *when, now=clock())

    def summary_reply(data: dict, req: Voiced, so_far: bool = False) -> dict:
        reply = {"day": data["day"], "data": data}
        return voiced(reply, lambda l: summary_text(data, l, so_far=so_far), req)

    @app.get("/api/owner/summaries")
    def owner_summaries(limit: int = Query(14, ge=1, le=60), lang: Lang = "mr",
                        speech_lang: Lang | None = None, session: Session = Depends(owner_only)):
        """Stored 8 pm summaries, newest first. Makes any that are due first."""
        with lock:
            ensure_daily_summaries(conn, session.shed_id, clock())
            req = Voiced(lang=lang, speech_lang=speech_lang)
            return [{**summary_reply(s["data"], req), "created_at": s["created_at"]}
                    for s in db.list_summaries(conn, session.shed_id, limit)]

    @app.get("/api/owner/summaries/today")
    def owner_summary_today(lang: Lang = "mr", speech_lang: Lang | None = None,
                            session: Session = Depends(owner_only)):
        """Today so far, at any time (not stored)."""
        with lock:
            now = clock()
            return summary_reply(day_summary(conn, session.shed_id, now.date(), now),
                                 Voiced(lang=lang, speech_lang=speech_lang), so_far=True)

    @app.get("/api/owner/payslip/{weaver_id}")
    def owner_payslip(weaver_id: int, when: tuple[date, date] = Depends(period),
                      lang: Lang = "mr", speech_lang: Lang | None = None,
                      session: Session = Depends(owner_only)):
        with lock:
            owned_weaver(session, weaver_id)
            slip = payslip(conn, weaver_id, *when, lang=lang)
            return voiced(slip, lambda l: payslip(conn, weaver_id, *when, lang=l)["text"],
                          Voiced(lang=lang, speech_lang=speech_lang))

    def owner_entry(session: Session, entry_id: int) -> sqlite3.Row:
        entry = db.get_entry(conn, entry_id)
        if entry is None or entry["shed_id"] != session.shed_id:
            raise HTTPException(404, "no such entry in this shed")
        return entry

    def entry_detail(entry_id: int) -> dict:
        e = db.get_entry(conn, entry_id)
        weaver = db.get_weaver_by_id(conn, e["weaver_id"]) if e["weaver_id"] else None
        changes = db.entry_changes(conn, entry_id)
        for c in changes:
            who = db.get_owner(conn, c["by_id"]) if c["by_role"] == "owner" else None
            c["by"] = who["name"] if who else c["by_role"]
        return {**_entry_json(e), "rate": e["rate"],
                "weaver": weaver["display_name"] if weaver else None,
                "edited": bool(changes), "changes": changes}

    @app.get("/api/owner/entries")
    def owner_entries(when: tuple[date, date] = Depends(period), weaver_id: int | None = None,
                      loom: int | None = None,
                      type: Literal["output", "stop", "start"] | None = None,
                      status: Literal["pending", "confirmed", "rejected"] | None = None,
                      session: Session = Depends(owner_only)):
        with lock:
            lo, hi = period_bounds(*when)
            rows = db.list_entries(conn, session.shed_id, lo, hi, weaver_id=weaver_id,
                                   loom=loom, type=type, status=status)
            return [{**_entry_json(r), "rate": r["rate"], "weaver": r["weaver"],
                     "edited": bool(r["edited"])} for r in rows]

    @app.get("/api/owner/entries/{entry_id}")
    def owner_entry_detail(entry_id: int, session: Session = Depends(owner_only)):
        with lock:
            owner_entry(session, entry_id)
            return entry_detail(entry_id)

    @app.patch("/api/owner/entries/{entry_id}")
    def correct_entry(entry_id: int, body: EntryCorrection,
                      session: Session = Depends(owner_only)):
        """Fix or reject an entry. The change is recorded (before, after, who,
        when, note); pay is always worked out from the corrected entry."""
        with lock:
            entry = owner_entry(session, entry_id)
            asked = body.model_dump(exclude_none=True, exclude={"note"})
            if not asked:
                raise HTTPException(422, "nothing to change")
            settings = db.get_settings(conn, session.shed_id)
            if "loom" in asked and not 1 <= asked["loom"] <= settings["loom_count"]:
                raise HTTPException(422, "no such loom in this shed")
            if "metres" in asked:
                if entry["type"] != "output":
                    raise HTTPException(422, "only output entries have metres")
                if not 1 <= asked["metres"] <= settings["max_metres_per_entry"]:
                    raise HTTPException(422, "metres out of range")
            if "reason" in asked and entry["type"] != "stop":
                raise HTTPException(422, "only stoppages have a reason")
            if "weaver_id" in asked:
                weaver = db.get_weaver_by_id(conn, asked["weaver_id"])
                if weaver is None or weaver["shed_id"] != session.shed_id:
                    raise HTTPException(422, "no such weaver in this shed")

            after = {k: v for k, v in asked.items() if entry[k] != v}
            if after.get("status") == "confirmed":
                if entry["weaver_id"] is None and "weaver_id" not in after:
                    after["weaver_id"] = db.weaver_for_loom(conn, session.shed_id,
                                                            after.get("loom", entry["loom"]))
                if entry["type"] == "output" and entry["rate"] is None:
                    after["rate"] = settings["piece_rate_per_metre"]
            if after:
                before = {k: entry[k] for k in after}
                db.update_entry(conn, entry_id, commit=False, **after)
                db.record_change(conn, entry_id=entry_id, by_role="owner", by_id=session.user_id,
                                 before=before, after=after, note=body.note.strip(), at=clock())
                conn.commit()
                doubts.pop(entry_id, None)
            return entry_detail(entry_id)

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app

# Run with: uvicorn --factory app.main:create_app (no DB file is opened on import).
