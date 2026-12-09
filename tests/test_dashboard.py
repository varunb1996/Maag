"""Stage 2: the owner dashboard. Report, payslips, rate history, corrections.

The clock is fixed at Wednesday 9 Dec 2026, 19:00, so the demo shed's sample
data falls on Mon 7, Tue 8 and Wed 9 December. Metres per loom per day:

  loom  weaver   7th  8th  9th  total
   1    Ganesh    45   44   46   135
   2    Ganesh    43   46   44   133      Ganesh 268 m  ₹670
   3    Suresh    40   42   41   123
   4    Suresh    38   44   39   121      Suresh 244 m  ₹610
   5    Ramesh    47   45   48   140
   6    Ramesh    42   40   43   125      Ramesh 265 m  ₹662.50
   7    Mahesh    36   39   35   110
   8    Mahesh    41   38   40   119      Mahesh 229 m  ₹572.50
                                          total 1006 m  ₹2515
Stoppages: 8th loom 5 11:00-12:30 beam (90 min); 9th loom 7 10:00-10:40 warp
(40), loom 3 14:00-14:25 power (25). 155 minutes in all.

Median loom total is 124; a loom is "behind" below 90% of that (111.6): loom 7.
"""

import re
from datetime import datetime, timedelta

import pytest

from app import db
from app.main import create_app
from tests.sessions import Shed
from tests.test_auth import Clock, add_weaver, register, weaver_login

NOW = datetime(2026, 12, 9, 19, 0)
WEEK = {"start": "2026-12-07", "end": "2026-12-09"}
DAYS = ["2026-12-07", "2026-12-08", "2026-12-09"]


@pytest.fixture
def clock():
    return Clock(NOW)


@pytest.fixture
def app(clock):
    return create_app(db_path=":memory:", clock=clock)


@pytest.fixture
def demo(app):
    return Shed(app)


def report(owner, **params):
    r = owner.get("/api/owner/report", params={**WEEK, **params})
    assert r.status_code == 200, r.text
    return r.json()


def log(session, transcript, answer="हो"):
    got = session.post("/api/parse", json={"transcript": transcript}).json()
    if answer:
        session.post("/api/confirm", json={"entry_id": got["entry_id"], "answer": answer})
    return got["entry_id"]


def seeded_entry(app, loom, day):
    """Id of the sample output entry for a loom on a day."""
    return app.state.conn.execute(
        "SELECT id FROM entries WHERE type = 'output' AND loom = ? AND created_at LIKE ?",
        (loom, f"{day}%")).fetchone()["id"]


# --- the report -----------------------------------------------------------

def test_report_pay_per_weaver_and_day(demo):
    r = report(demo.owner())
    assert r["days"] == DAYS
    rows = {w["name"]: w for w in r["weavers"]}
    assert [w["name"] for w in r["weavers"]] == ["Ganesh", "Suresh", "Ramesh", "Mahesh"]
    assert rows["Ganesh"]["days"] == {"2026-12-07": 88, "2026-12-08": 90, "2026-12-09": 90}
    assert {n: (w["metres"], w["pay"]) for n, w in rows.items()} == {
        "Ganesh": (268, 670.0), "Suresh": (244, 610.0),
        "Ramesh": (265, 662.5), "Mahesh": (229, 572.5)}
    assert rows["Ramesh"]["pay_text"] == "662.50"
    assert r["totals"] == {"metres": 1006, "pay": 2515.0, "pay_text": "2515"}
    assert r["pending"] == 0


def test_report_looms_and_who_is_behind(demo):
    looms = {l["number"]: l for l in report(demo.owner())["looms"]}
    assert {n: l["metres"] for n, l in looms.items()} == {
        1: 135, 2: 133, 3: 123, 4: 121, 5: 140, 6: 125, 7: 110, 8: 119}
    assert [n for n, l in looms.items() if l["behind"]] == [7]
    assert looms[7]["weaver"] == "महेश"
    assert looms[1]["days"] == {"2026-12-07": 45, "2026-12-08": 44, "2026-12-09": 46}
    assert looms[5]["per_day"] == pytest.approx(140 / 3)


def test_report_stoppages_by_reason_and_loom(demo):
    s = report(demo.owner())["stoppages"]
    assert s["minutes"] == 155
    assert s["by_reason"] == [
        {"reason": "beam_change", "minutes": 90, "count": 1},
        {"reason": "warp_break", "minutes": 40, "count": 1},
        {"reason": "power_cut", "minutes": 25, "count": 1}]
    assert s["by_loom"] == [
        {"loom": 5, "minutes": 90, "count": 1},
        {"loom": 7, "minutes": 40, "count": 1},
        {"loom": 3, "minutes": 25, "count": 1}]


def test_one_day_report_matches_the_spoken_answers(demo):
    owner = demo.owner()
    today = report(owner, start="2026-12-09", end="2026-12-09")
    assert today["stoppages"]["minutes"] == 65
    spoken = owner.post("/api/ask", json={"transcript": "आज किती वेळ बंद होते?"}).json()
    assert spoken["data"]["minutes"] == 65
    lowest = min(today["looms"], key=lambda l: (l["metres"], l["number"]))
    assert (lowest["number"], lowest["metres"]) == (7, 35)


def test_open_stoppage_counts_until_now_or_the_end_of_the_range(demo, clock):
    owner, ganesh = demo.owner(), demo.weaver("Ganesh")
    clock.now = NOW.replace(hour=18, minute=30)
    log(ganesh, "एक नंबर बंद, धागा संपला")
    clock.now = NOW                                   # 30 minutes later, still stopped
    assert report(owner, start="2026-12-09", end="2026-12-09")["stoppages"]["minutes"] == 65 + 30
    # A stop on the 8th at 23:00 that never restarted counts only to midnight in a report
    # that ends on the 8th.
    clock.now = datetime(2026, 12, 8, 23, 0)
    log(ganesh, "दोन नंबर बंद")
    clock.now = NOW
    assert report(owner, start="2026-12-08", end="2026-12-08")["stoppages"]["minutes"] == 90 + 60


def test_report_ignores_pending_rejected_and_other_sheds(app, demo):
    owner, ganesh = demo.owner(), demo.weaver("Ganesh")
    log(ganesh, "एक नंबरवर 10 मीटर", answer=None)          # pending
    rejected = log(ganesh, "एक नंबरवर 20 मीटर", answer=None)
    ganesh.post("/api/confirm", json={"entry_id": rejected, "answer": "नाही"})
    ganesh.post("/api/confirm", json={"entry_id": rejected, "answer": "नाही"})
    owner_b, _ = register(app)
    w = add_weaver(owner_b, "विठ्ठल", pin="4321")
    r = report(owner)
    assert r["totals"]["metres"] == 1006 and r["pending"] == 1
    assert [x["name"] for x in report(owner_b)["weavers"]] == ["विठ्ठल"]
    assert report(owner_b)["totals"]["metres"] == 0 and w["id"]


@pytest.mark.parametrize("params", [
    {"start": "2026-12-09", "end": "2026-12-07"},     # backwards
    {"start": "2026-13-01", "end": "2026-12-07"},     # not a date
    {"start": "2025-01-01", "end": "2026-12-07"},     # more than a year
])
def test_report_rejects_bad_periods(demo, params):
    assert demo.owner().get("/api/owner/report", params=params).status_code == 422


@pytest.mark.parametrize("path", ["/api/owner/report", "/api/owner/payslip/1", "/api/owner/entries"])
def test_dashboard_is_owner_only(demo, path):
    assert demo.weaver("Ganesh").get(path, params=WEEK).status_code == 403


# --- payslips -------------------------------------------------------------

def test_payslip(demo):
    ganesh = demo.weaver_id("Ganesh")
    p = demo.owner().get(f"/api/owner/payslip/{ganesh}", params=WEEK).json()
    assert p["weaver"]["display_name"] == "गणेश" and p["shed"] == db.DEMO_SHED_NAME
    assert p["days"] == [{"date": "2026-12-07", "metres": 88, "pay": 220.0},
                         {"date": "2026-12-08", "metres": 90, "pay": 225.0},
                         {"date": "2026-12-09", "metres": 90, "pay": 225.0}]
    assert (p["metres"], p["pay"], p["pay_text"], p["rates"]) == (268, 670.0, "670", [2.5])
    assert p["text"] == "गणेश: 7 ते 9 डिसेंबर, 268 मीटर, 670 रुपये."
    assert p["speech"] == "गणेश: सात ते नऊ डिसेंबर, दोनशे अडुसष्ठ मीटर, सहाशे सत्तर रुपये."


def test_payslip_in_hindi_and_across_months(demo):
    ganesh = demo.weaver_id("Ganesh")
    owner = demo.owner()
    p = owner.get(f"/api/owner/payslip/{ganesh}", params={**WEEK, "lang": "hi"}).json()
    assert p["text"] == "गणेश: 7 से 9 दिसंबर, 268 मीटर, 670 रुपये."
    assert "दो सौ अड़सठ" in p["speech"]
    p = owner.get(f"/api/owner/payslip/{ganesh}",
                  params={"start": "2026-11-30", "end": "2026-12-06"}).json()
    assert p["text"] == "गणेश: 30 नोव्हेंबर ते 6 डिसेंबर, 0 मीटर, 0 रुपये."
    assert len(p["days"]) == 7 and all(d["metres"] == 0 for d in p["days"])


def test_payslip_for_another_sheds_weaver(app, demo):
    owner_b, _ = register(app)
    r = owner_b.get(f"/api/owner/payslip/{demo.weaver_id('Ganesh')}", params=WEEK)
    assert r.status_code == 404


def test_payslip_shows_each_rate_when_the_rate_changed(demo):
    owner, ganesh = demo.owner(), demo.weaver("Ganesh")
    owner.put("/api/owner/settings", json={"piece_rate_per_metre": 3.0})
    log(ganesh, "एक नंबरवर 10 मीटर")
    p = owner.get(f"/api/owner/payslip/{demo.weaver_id('Ganesh')}", params=WEEK).json()
    assert p["rates"] == [2.5, 3.0]
    assert (p["metres"], p["pay"]) == (278, 700.0)
    assert p["days"][-1] == {"date": "2026-12-09", "metres": 100, "pay": 255.0}


# --- entries and corrections -----------------------------------------------

def test_entries_list_and_filters(app, demo):
    owner = demo.owner()
    everything = owner.get("/api/owner/entries", params=WEEK).json()
    assert len(everything) == 24 + 6               # outputs and stop/start entries
    assert everything[0]["created_at"] >= everything[-1]["created_at"]   # newest first
    ganesh = demo.weaver_id("Ganesh")
    mine = owner.get("/api/owner/entries", params={**WEEK, "weaver_id": ganesh}).json()
    assert len(mine) == 6 and {e["weaver"] for e in mine} == {"गणेश"}
    loom7 = owner.get("/api/owner/entries", params={**WEEK, "loom": 7, "type": "output"}).json()
    assert [e["metres"] for e in loom7] == [35, 39, 36]
    assert all(e["edited"] is False for e in everything)


def test_correcting_metres_keeps_the_original(app, demo):
    owner = demo.owner()
    entry = seeded_entry(app, 1, "2026-12-09")       # Ganesh, loom 1, 46 m
    r = owner.patch(f"/api/owner/entries/{entry}", json={"metres": 50, "note": "मीटर चुकले"})
    assert r.status_code == 200, r.text
    detail = owner.get(f"/api/owner/entries/{entry}").json()
    assert detail["metres"] == 50 and detail["edited"] is True
    [change] = detail["changes"]
    assert change["before"] == {"metres": 46} and change["after"] == {"metres": 50}
    assert change["note"] == "मीटर चुकले" and change["by"] == "मालक"
    assert change["at"] == "2026-12-09T19:00:00"
    ganesh = next(w for w in report(owner)["weavers"] if w["name"] == "Ganesh")
    assert (ganesh["metres"], ganesh["pay"]) == (272, 680.0)


def test_reject_and_restore(app, demo):
    owner = demo.owner()
    entry = seeded_entry(app, 1, "2026-12-09")
    owner.patch(f"/api/owner/entries/{entry}", json={"status": "rejected"})
    assert report(owner)["totals"]["metres"] == 1006 - 46
    owner.patch(f"/api/owner/entries/{entry}", json={"status": "confirmed"})
    assert report(owner)["totals"]["metres"] == 1006
    changes = owner.get(f"/api/owner/entries/{entry}").json()["changes"]
    assert [(c["before"], c["after"]) for c in changes] == [
        ({"status": "confirmed"}, {"status": "rejected"}),
        ({"status": "rejected"}, {"status": "confirmed"})]


def test_move_entry_to_another_weaver_and_loom(app, demo):
    owner = demo.owner()
    entry = seeded_entry(app, 1, "2026-12-09")
    suresh = demo.weaver_id("Suresh")
    assert owner.patch(f"/api/owner/entries/{entry}",
                       json={"weaver_id": suresh, "loom": 3}).status_code == 200
    rows = {w["name"]: w["metres"] for w in report(owner)["weavers"]}
    assert (rows["Ganesh"], rows["Suresh"]) == (268 - 46, 244 + 46)


def test_owner_confirms_a_pending_entry(demo):
    owner = demo.owner()
    entry = log(owner, "सात नंबरवर 20 मीटर", answer=None)     # owner logged, still pending
    owner.put("/api/owner/settings", json={"piece_rate_per_metre": 3.0})
    assert owner.patch(f"/api/owner/entries/{entry}", json={"status": "confirmed"}).status_code == 200
    detail = owner.get(f"/api/owner/entries/{entry}").json()
    assert detail["weaver"] == "महेश" and detail["rate"] == 3.0    # loom 7's weaver, rate now


@pytest.mark.parametrize("body", [
    {"metres": 0}, {"metres": 151}, {"loom": 99}, {"reason": "power_cut"},  # reason on output
    {"status": "pending"}, {},                                              # nothing valid
])
def test_bad_corrections(app, demo, body):
    entry = seeded_entry(app, 1, "2026-12-09")
    assert demo.owner().patch(f"/api/owner/entries/{entry}", json=body).status_code == 422


def test_metres_cannot_be_set_on_a_stoppage(app, demo):
    stop = app.state.conn.execute("SELECT id FROM entries WHERE type = 'stop' LIMIT 1").fetchone()
    owner = demo.owner()
    assert owner.patch(f"/api/owner/entries/{stop['id']}", json={"metres": 10}).status_code == 422
    assert owner.patch(f"/api/owner/entries/{stop['id']}",
                       json={"reason": "mechanical"}).status_code == 200


def test_cannot_correct_another_sheds_entry_or_assign_its_weaver(app, demo):
    owner_b, _ = register(app)
    entry = seeded_entry(app, 1, "2026-12-09")
    assert owner_b.patch(f"/api/owner/entries/{entry}", json={"metres": 1}).status_code == 404
    assert owner_b.get(f"/api/owner/entries/{entry}").status_code == 404
    w = add_weaver(owner_b, "विठ्ठल")
    r = demo.owner().patch(f"/api/owner/entries/{entry}", json={"weaver_id": w["id"]})
    assert r.status_code == 422


# --- names the shed doesn't have -------------------------------------------

def test_weaver_asking_about_an_unknown_name_hears_only_the_privacy_rule(demo):
    got = demo.weaver("Suresh").post("/api/ask", json={"transcript": "सचिनचे किती पैसे?"}).json()
    assert got["data"] == {"error": "not_allowed"}
    assert not re.search(r"\d", got["text"])


def test_owner_asking_about_an_unknown_name(demo):
    got = demo.owner().post("/api/ask", json={"transcript": "सचिनचे किती पैसे?"}).json()
    assert got["data"] == {"error": "unknown_weaver"}
    assert got["text"] == "हा विणकर सापडला नाही."


def test_weaver_in_another_shed_asking_about_ganesh(app):
    owner_b, me = register(app)
    w = add_weaver(owner_b, "विठ्ठल", pin="4321")
    vitthal, _ = weaver_login(app, me["shed"]["code"], w["id"], "4321")
    got = vitthal.post("/api/ask", json={"transcript": "गणेशचे किती पैसे?"}).json()
    assert got["data"] == {"error": "not_allowed"}     # not his own total any more
