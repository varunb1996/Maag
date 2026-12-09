"""Stage 1: sign-in, multiple sheds, owner management, and the prototype upgrade.

The rules these tests pin down:
- the server decides who you are (from the session cookie), never the request body;
- a shed never sees another shed's data;
- PINs and passwords lock after repeated failures;
- an old single-shed database upgrades itself into the demo shed.
"""

import re
import sqlite3
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import create_app
from tests.sessions import DEMO_PIN, Shed

DEMO_CODE = "100001"
GANESH_PAY_Q = "गणेशचे या आठवड्याचे किती पैसे?"


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock(datetime(2026, 12, 9, 15, 0))


@pytest.fixture
def app(clock):
    return create_app(db_path=":memory:", clock=clock)


@pytest.fixture
def demo(app):
    return Shed(app)


def register(app, *, phone="9876543210", password="secret123", shed="शिंदे शेड",
             owner="Shinde", looms=4, rate=3.0):
    c = TestClient(app)
    r = c.post("/api/auth/register", json={
        "shed_name": shed, "owner_name": owner, "phone": phone, "password": password,
        "loom_count": looms, "piece_rate_per_metre": rate})
    assert r.status_code == 200, r.text
    return c, r.json()


def add_weaver(owner, display_name, pin="4321", name=None, expect=201):
    body = {"display_name": display_name, "pin": pin}
    if name:
        body["name"] = name
    r = owner.post("/api/owner/weavers", json=body)
    assert r.status_code == expect, r.text
    return r.json()


def weaver_login(app, code, weaver_id, pin):
    c = TestClient(app)
    return c, c.post("/api/auth/weaver", json={"shed_code": code, "weaver_id": weaver_id, "pin": pin})


def owner_login(app, phone, password):
    c = TestClient(app)
    return c, c.post("/api/auth/owner", json={"phone": phone, "password": password})


# --- sessions -----------------------------------------------------------

def test_signed_out_has_no_identity(app):
    assert TestClient(app).get("/api/me").status_code == 401


def test_demo_sign_in(demo):
    me = demo.owner().get("/api/me").json()
    assert me["role"] == "owner"
    assert me["shed"]["code"] == DEMO_CODE and me["shed"]["is_demo"] is True
    me = demo.weaver("Ganesh").get("/api/me").json()
    assert me["role"] == "weaver" and me["user"]["display_name"] == "गणेश"


def test_demo_sign_in_unknown_weaver(app):
    r = TestClient(app).post("/api/auth/demo", json={"role": "weaver", "weaver": "Nobody"})
    assert r.status_code == 404


def test_session_cookie_is_httponly(app):
    r = TestClient(app).post("/api/auth/demo", json={"role": "owner"})
    cookie = r.headers["set-cookie"]
    assert "maag_session=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie


def test_logout_revokes_the_session(app):
    c = TestClient(app)
    c.post("/api/auth/demo", json={"role": "owner"})
    token = c.cookies.get("maag_session")
    assert c.post("/api/auth/logout").status_code == 200
    assert c.get("/api/me").status_code == 401
    replay = TestClient(app)
    replay.cookies.set("maag_session", token)
    assert replay.get("/api/me").status_code == 401   # the old token is dead, not just forgotten


def test_sessions_expire(app, clock):
    weaver, _ = weaver_login(app, DEMO_CODE, Shed(app).weaver_id("Ganesh"), DEMO_PIN)
    owner, _ = owner_login(app, *register_owner(app))
    clock.now += timedelta(hours=13)
    assert weaver.get("/api/me").status_code == 401           # weavers: 12 hours
    assert owner.get("/api/me").status_code == 200
    clock.now += timedelta(days=30)
    assert owner.get("/api/me").status_code == 401            # owners: 30 days


def register_owner(app, phone="9123456780", password="secret123"):
    register(app, phone=phone, password=password)
    return phone, password


# --- registering a shed and owner sign-in -------------------------------

def test_register_creates_a_signed_in_shed(app):
    c, me = register(app, looms=4, rate=3.0)
    assert me["role"] == "owner" and me["shed"]["is_demo"] is False
    assert re.fullmatch(r"\d{6}", me["shed"]["code"]) and me["shed"]["code"] != DEMO_CODE
    s = c.get("/api/owner/settings").json()
    assert s["piece_rate_per_metre"] == 3.0 and s["loom_count"] == 4
    assert [l["number"] for l in s["looms"]] == [1, 2, 3, 4]
    assert c.get("/api/owner/summary").json()["weavers"] == []


@pytest.mark.parametrize("change,status", [
    ({"phone": "12345"}, 422),          # not a 10-digit mobile number
    ({"password": "abc"}, 422),         # too short
    ({"loom_count": 0}, 422),
    ({"piece_rate_per_metre": 0}, 422),
])
def test_register_validation(app, change, status):
    body = {"shed_name": "A", "owner_name": "B", "phone": "9876543210", "password": "secret123",
            "loom_count": 4, "piece_rate_per_metre": 2.5, **change}
    assert TestClient(app).post("/api/auth/register", json=body).status_code == status


def test_phone_can_register_only_once(app):
    register(app, phone="9876543210")
    r = TestClient(app).post("/api/auth/register", json={
        "shed_name": "X", "owner_name": "Y", "phone": "9876543210", "password": "secret123",
        "loom_count": 2, "piece_rate_per_metre": 2})
    assert r.status_code == 409


def test_owner_login_and_lockout(app, clock):
    phone, password = register_owner(app)
    assert owner_login(app, phone, password)[1].status_code == 200
    for _ in range(5):
        assert owner_login(app, phone, "wrong-pass")[1].status_code == 401
    assert owner_login(app, phone, password)[1].status_code == 429    # locked, even if right
    clock.now += timedelta(minutes=5, seconds=1)
    assert owner_login(app, phone, password)[1].status_code == 200


def test_unknown_phone_looks_like_a_wrong_password(app):
    assert owner_login(app, "9999999999", "secret123")[1].status_code == 401


# --- weavers: adding, PIN sign-in, lockout -------------------------------

def test_weaver_pin_sign_in(app):
    owner, me = register(app)
    vitthal = add_weaver(owner, "विठ्ठल", pin="4321", name="Vitthal")
    names = TestClient(app).get(f"/api/sheds/{me['shed']['code']}/weavers").json()
    assert names == [{"id": vitthal["id"], "display_name": "विठ्ठल"}]

    c, r = weaver_login(app, me["shed"]["code"], vitthal["id"], "4321")
    assert r.status_code == 200 and r.json()["user"]["display_name"] == "विठ्ठल"
    assert weaver_login(app, me["shed"]["code"], vitthal["id"], "1111")[1].status_code == 401


def test_weaver_pin_lockout(app, clock):
    owner, me = register(app)
    w = add_weaver(owner, "विठ्ठल", pin="4321")
    for _ in range(5):
        weaver_login(app, me["shed"]["code"], w["id"], "0000")
    assert weaver_login(app, me["shed"]["code"], w["id"], "4321")[1].status_code == 429
    clock.now += timedelta(minutes=5, seconds=1)
    assert weaver_login(app, me["shed"]["code"], w["id"], "4321")[1].status_code == 200


@pytest.mark.parametrize("pin", ["12", "12345", "abcd", ""])
def test_pin_must_be_four_digits(app, pin):
    owner, _ = register(app)
    add_weaver(owner, "विठ्ठल", pin=pin, expect=422)


def test_unknown_shed_code(app):
    assert TestClient(app).get("/api/sheds/999999/weavers").status_code == 404
    assert weaver_login(app, "999999", 1, "1234")[1].status_code == 401


def test_weaver_from_another_shed_cannot_sign_in_with_this_code(app):
    _, me = register(app)
    ganesh = Shed(app).weaver_id("Ganesh")   # a demo-shed weaver
    assert weaver_login(app, me["shed"]["code"], ganesh, DEMO_PIN)[1].status_code == 401


def test_change_pin_and_deactivate(app):
    owner, me = register(app)
    code = me["shed"]["code"]
    w = add_weaver(owner, "विठ्ठल", pin="4321")
    session, _ = weaver_login(app, code, w["id"], "4321")

    assert owner.patch(f"/api/owner/weavers/{w['id']}", json={"pin": "8765"}).status_code == 200
    assert weaver_login(app, code, w["id"], "4321")[1].status_code == 401
    assert weaver_login(app, code, w["id"], "8765")[1].status_code == 200

    assert owner.patch(f"/api/owner/weavers/{w['id']}", json={"active": False}).status_code == 200
    assert weaver_login(app, code, w["id"], "8765")[1].status_code == 401
    assert TestClient(app).get(f"/api/sheds/{code}/weavers").json() == []
    assert session.get("/api/me").status_code == 401          # signed out everywhere


# --- separate sheds -----------------------------------------------------

def test_sheds_never_see_each_other(app, demo):
    owner_b, me_b = register(app)
    vitthal = add_weaver(owner_b, "विठ्ठल", pin="4321", name="Vitthal")
    # Same name as a demo weaver is fine: names are unique per shed, not globally.
    ganesh_b = add_weaver(owner_b, "गणेश", pin="5555", name="Ganesh")

    names_b = {w["name"] for w in owner_b.get("/api/owner/summary").json()["weavers"]}
    assert names_b == {"Vitthal", "Ganesh"}

    # "Ganesh" in shed B is B's Ganesh: no metres yet, not the demo's 268.
    pay = owner_b.post("/api/ask", json={"transcript": GANESH_PAY_Q}).json()
    assert pay["data"]["metres"] == 0

    # B's weaver logs an entry; the demo shed is untouched.
    v, _ = weaver_login(app, me_b["shed"]["code"], vitthal["id"], "4321")
    entry = v.post("/api/parse", json={"transcript": "सात नंबरवर आज 42 मीटर"}).json()
    demo_owner = demo.owner()
    before = demo_owner.get("/api/owner/summary").json()
    assert demo_owner.post("/api/confirm", json={"entry_id": entry["entry_id"],
                                                 "answer": "हो"}).status_code == 404
    v.post("/api/confirm", json={"entry_id": entry["entry_id"], "answer": "हो"})
    assert demo_owner.get("/api/owner/summary").json() == before
    assert ganesh_b["id"] != demo.weaver_id("Ganesh")


def test_owner_cannot_manage_another_sheds_weaver(app, demo):
    owner_b, _ = register(app)
    ganesh = demo.weaver_id("Ganesh")
    assert owner_b.patch(f"/api/owner/weavers/{ganesh}", json={"pin": "0000"}).status_code == 404
    assert owner_b.put("/api/owner/looms/1", json={"weaver_id": ganesh}).status_code == 404


# --- identity comes from the session, never the request -------------------

def test_weaver_cannot_pretend_to_be_owner_or_someone_else(demo):
    suresh = demo.weaver("Suresh")
    got = suresh.post("/api/ask", json={"transcript": GANESH_PAY_Q, "role": "owner",
                                        "weaver_id": demo.weaver_id("Ganesh")}).json()
    assert got["data"] == {"error": "not_allowed"}
    assert not re.search(r"\d", got["text"])


def test_entry_is_always_logged_as_the_signed_in_weaver(demo):
    suresh = demo.weaver("Suresh")
    got = suresh.post("/api/parse", json={"transcript": "सात नंबरवर आज 42 मीटर",
                                          "weaver_id": demo.weaver_id("Ganesh")}).json()
    assert got["entry"]["weaver_id"] == demo.weaver_id("Suresh")


def test_weaver_cannot_confirm_someone_elses_entry(demo):
    entry = demo.weaver("Ganesh").post("/api/parse",
                                       json={"transcript": "सात नंबरवर आज 42 मीटर"}).json()
    r = demo.weaver("Suresh").post("/api/confirm", json={"entry_id": entry["entry_id"],
                                                         "answer": "हो"})
    assert r.status_code == 404


@pytest.mark.parametrize("method,path", [
    ("get", "/api/owner/summary"), ("get", "/api/owner/settings"),
    ("put", "/api/owner/settings"), ("get", "/api/owner/weavers"),
    ("post", "/api/owner/weavers"), ("put", "/api/owner/looms/1"),
])
def test_owner_pages_are_owner_only(demo, method, path):
    weaver = demo.weaver("Ganesh")
    r = getattr(weaver, method)(path, **({} if method == "get" else {"json": {}}))
    assert r.status_code == 403


# --- owner settings -----------------------------------------------------

def test_rate_change_applies_to_new_entries_only(demo):
    # Pay already earned keeps the rate it was earned at; new entries get the new rate.
    owner = demo.owner()
    assert owner.put("/api/owner/settings", json={"piece_rate_per_metre": 3.0}).status_code == 200
    assert owner.post("/api/ask", json={"transcript": GANESH_PAY_Q}).json()["data"]["pay"] == \
        pytest.approx(268 * 2.5)
    ganesh = demo.weaver("Ganesh")
    entry = ganesh.post("/api/parse", json={"transcript": "एक नंबरवर 10 मीटर"}).json()
    ganesh.post("/api/confirm", json={"entry_id": entry["entry_id"], "answer": "हो"})
    assert owner.post("/api/ask", json={"transcript": GANESH_PAY_Q}).json()["data"]["pay"] == \
        pytest.approx(268 * 2.5 + 10 * 3.0)


def test_more_looms(demo):
    owner = demo.owner()
    owner.put("/api/owner/settings", json={"loom_count": 10})
    assert [l["number"] for l in owner.get("/api/owner/settings").json()["looms"]] == \
        list(range(1, 11))
    got = demo.weaver("Ganesh").post("/api/parse", json={"transcript": "दहा नंबरवर 40 मीटर"})
    assert got.json()["ask_field"] is None                 # loom 10 is no longer out of range


def test_assign_loom(app):
    owner, _ = register(app, looms=4)
    w = add_weaver(owner, "विठ्ठल")
    assert owner.put("/api/owner/looms/2", json={"weaver_id": w["id"]}).status_code == 200
    looms = {l["number"]: l["weaver_id"] for l in owner.get("/api/owner/settings").json()["looms"]}
    assert looms[2] == w["id"] and looms[1] is None
    assert owner.put("/api/owner/looms/9", json={"weaver_id": w["id"]}).status_code == 404


def test_new_weaver_name_is_understood(app):
    owner, _ = register(app)
    add_weaver(owner, "विठ्ठल", name="Vitthal")
    got = owner.post("/api/ask", json={"transcript": "विठ्ठलचे किती पैसे?"}).json()
    assert got["intent"] == "weaver_week_pay" and got["data"]["weaver"] == "Vitthal"


# --- upgrading a prototype database ---------------------------------------

PROTOTYPE_SCHEMA = """
CREATE TABLE weavers (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL, language_group TEXT NOT NULL);
CREATE TABLE looms (id INTEGER PRIMARY KEY, number INTEGER NOT NULL UNIQUE,
    weaver_id INTEGER REFERENCES weavers(id));
CREATE TABLE entries (id INTEGER PRIMARY KEY,
    type TEXT NOT NULL CHECK (type IN ('output', 'stop', 'start')), loom INTEGER,
    metres INTEGER, reason TEXT, weaver_id INTEGER REFERENCES weavers(id),
    transcript TEXT NOT NULL DEFAULT '', language TEXT NOT NULL DEFAULT '', confidence TEXT,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'confirmed', 'rejected')),
    created_at TEXT NOT NULL);
CREATE TABLE settings (id INTEGER PRIMARY KEY CHECK (id = 1),
    piece_rate_per_metre REAL NOT NULL, loom_count INTEGER NOT NULL,
    max_metres_per_entry INTEGER NOT NULL DEFAULT 150);
"""


def test_prototype_database_upgrades_itself(tmp_path, clock):
    path = tmp_path / "maag.db"
    old = sqlite3.connect(path)
    old.executescript(PROTOTYPE_SCHEMA)
    old.execute("INSERT INTO settings VALUES (1, 2.0, 6, 150)")
    old.execute("INSERT INTO weavers VALUES (1, 'Ganesh', 'गणेश', 'mr')")
    old.execute("INSERT INTO looms VALUES (1, 1, 1)")
    today = clock.now.replace(hour=12, minute=0).isoformat()
    for metres, status in ((40, "confirmed"), (35, "confirmed"), (99, "pending")):
        old.execute("INSERT INTO entries (type, loom, metres, weaver_id, status, created_at) "
                    "VALUES ('output', 1, ?, 1, ?, ?)", (metres, status, today))
    old.commit()
    old.close()

    for _ in range(2):   # a second start must not upgrade or seed again
        app = create_app(db_path=str(path), clock=clock)
        owner = Shed(app).owner()
        summary = owner.get("/api/owner/summary").json()
        assert [(w["name"], w["metres"]) for w in summary["weavers"]] == [("Ganesh", 75)]
        assert summary["rate"] == 2.0
        settings = owner.get("/api/owner/settings").json()
        assert settings["loom_count"] == 6 and settings["code"] == DEMO_CODE
        assert app.state.conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0] == 3
        app.state.conn.close()
    assert sqlite3.connect(path).execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
