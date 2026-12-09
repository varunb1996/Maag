"""Stage 3: the 8 pm summary.

Every day at 8 pm (shed time) Maag stores a summary of the day so far:
metres and pay, metres per weaver, the lowest loom, time lost to stoppages
and why, and entries still waiting for a yes or no. It is made once per shed
per day, the first time the app is used after 8 pm (or by the server's timer),
and missed days are caught up. "आजचा हिशोब?" gives the day so far at any time.

The demo shed's sample data, with the clock on Wednesday 9 December 2026:
  9th, by 12:00:  Ganesh 46+44=90, Suresh 41+39=80, Ramesh 48+43=91, Mahesh 35+40=75
                  -> 336 m, ₹840. Lowest loom 7 (35 m).
                  Stoppages: loom 7 warp 40 min, loom 3 power 25 min -> 65 min.
  8th:            Ganesh 90, Suresh 86, Ramesh 85, Mahesh 77 -> 338 m, ₹845.
                  Lowest loom 8 (38 m). Loom 5 beam change 90 min.
  7th:            Ganesh 88, Suresh 78, Ramesh 89, Mahesh 77 -> 332 m, ₹830.
"""

import re
from datetime import datetime, timedelta

import pytest

from app.main import create_app
from tests.sessions import Shed
from tests.test_auth import Clock, register

DAY = datetime(2026, 12, 9)
TODAY_MR = ("9 डिसेंबरचा हिशोब. एकूण 336 मीटर, 840 रुपये. "
            "गणेश 90, सुरेश 80, रमेश 91, महेश 75 मीटर. सगळ्यात कमी माग 7: 35 मीटर. "
            "माग एकूण 1 तास 5 मिनिटे बंद: ताणा तुटला 40 मिनिटे, लाईट गेली 25 मिनिटे.")


@pytest.fixture
def clock():
    return Clock(DAY.replace(hour=19, minute=59))


@pytest.fixture
def app(clock):
    return create_app(db_path=":memory:", clock=clock)


@pytest.fixture
def demo(app):
    return Shed(app)


def summaries(session, **params):
    r = session.get("/api/owner/summaries", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def log(session, transcript, answer="हो"):
    got = session.post("/api/parse", json={"transcript": transcript}).json()
    if answer:
        session.post("/api/confirm", json={"entry_id": got["entry_id"], "answer": answer})
    return got["entry_id"]


def stored(app):
    return app.state.conn.execute("SELECT COUNT(*) FROM daily_summaries").fetchone()[0]


# --- when it is made ----------------------------------------------------------

def test_not_before_8_pm(demo):
    days = [s["day"] for s in summaries(demo.owner())]
    assert "2026-12-09" not in days
    assert days == ["2026-12-08", "2026-12-07"]     # earlier days are caught up


def test_made_at_8_pm(demo, clock):
    clock.now = DAY.replace(hour=20, minute=0)
    latest = summaries(demo.owner())[0]
    assert latest["day"] == "2026-12-09"
    assert latest["text"] == TODAY_MR


def test_made_only_once(app, demo, clock):
    owner = demo.owner()
    clock.now = DAY.replace(hour=20, minute=0)
    summaries(owner)
    count = stored(app)
    clock.now = DAY.replace(hour=22, minute=30)
    summaries(owner)
    summaries(owner)
    assert stored(app) == count == 3


def test_the_server_timer_makes_it_without_anyone_asking(app, clock):
    clock.now = DAY.replace(hour=20, minute=1)
    made = app.state.run_daily_summaries()
    assert ("2026-12-09" in [m["day"] for m in made])
    assert app.state.run_daily_summaries() == []      # nothing new the second time


def test_a_missed_day_is_caught_up(app, demo, clock):
    owner = demo.owner()
    clock.now = DAY.replace(hour=20, minute=0)
    summaries(owner)
    clock.now = DAY + timedelta(days=2, hours=9)       # server off for a day and a half
    days = [s["day"] for s in summaries(owner)]
    assert days[:2] == ["2026-12-10", "2026-12-09"]    # the 10th was missed, now made
    assert "2026-12-11" not in days                    # the 11th's 8 pm hasn't come yet


def test_later_entries_do_not_change_a_stored_summary(demo, clock):
    owner, ganesh = demo.owner(), demo.weaver("Ganesh")
    clock.now = DAY.replace(hour=20, minute=0)
    before = summaries(owner)[0]["text"]
    clock.now = DAY.replace(hour=21, minute=0)
    log(ganesh, "एक नंबरवर 10 मीटर")
    assert summaries(owner)[0]["text"] == before
    so_far = owner.get("/api/owner/summaries/today").json()
    assert so_far["data"]["total_metres"] == 346


# --- what it says -------------------------------------------------------------

def test_figures(demo, clock):
    clock.now = DAY.replace(hour=20, minute=0)
    data = summaries(demo.owner())[0]["data"]
    assert data["total_metres"] == 336 and data["total_pay"] == 840.0
    assert [(w["name"], w["metres"]) for w in data["weavers"]] == [
        ("Ganesh", 90), ("Suresh", 80), ("Ramesh", 91), ("Mahesh", 75)]
    assert data["lowest"] == {"loom": 7, "metres": 35}
    assert data["stoppages"]["minutes"] == 65
    assert [r["reason"] for r in data["stoppages"]["by_reason"]] == ["warp_break", "power_cut"]
    assert data["pending"] == 0


def test_past_day_text(demo):
    yesterday = summaries(demo.owner())[0]
    assert yesterday["day"] == "2026-12-08"
    assert yesterday["text"] == (
        "8 डिसेंबरचा हिशोब. एकूण 338 मीटर, 845 रुपये. "
        "गणेश 90, सुरेश 86, रमेश 85, महेश 77 मीटर. सगळ्यात कमी माग 8: 38 मीटर. "
        "माग एकूण 1 तास 30 मिनिटे बंद: बीम बदल 1 तास 30 मिनिटे.")


def test_in_hindi_with_numbers_spoken(demo, clock):
    clock.now = DAY.replace(hour=20, minute=0)
    s = summaries(demo.owner(), lang="hi")[0]
    assert s["text"] == (
        "9 दिसंबर का हिसाब. कुल 336 मीटर, 840 रुपये. "
        "गणेश 90, सुरेश 80, रमेश 91, महेश 75 मीटर. सबसे कम मशीन 7: 35 मीटर. "
        "मशीनें कुल 1 घंटा 5 मिनट बंद रहीं: ताना टूटा 40 मिनट, बिजली गई 25 मिनट.")
    assert not re.search(r"\d", s["speech"])
    assert "तीन सौ छत्तीस" in s["speech"]


def test_pending_entries_are_mentioned(demo, clock):
    ganesh = demo.weaver("Ganesh")
    log(ganesh, "एक नंबरवर 10 मीटर", answer=None)
    clock.now = DAY.replace(hour=20, minute=0)
    assert summaries(demo.owner())[0]["text"].endswith(" 1 नोंद अजून बाकी आहे.")
    log(ganesh, "दोन नंबरवर 12 मीटर", answer=None)
    today = demo.owner().get("/api/owner/summaries/today").json()
    assert today["text"].endswith(" 2 नोंदी अजून बाकी आहेत.")


def test_a_quiet_day(app, clock):
    clock.now = DAY.replace(hour=9)
    owner, _ = register(app)                    # a new shed with nothing logged
    clock.now = DAY.replace(hour=20, minute=5)
    [s] = summaries(owner)
    assert s["text"] == "9 डिसेंबरचा हिशोब. या दिवशी एकही नोंद नाही."


def test_a_shed_registered_after_8_pm_gets_no_summary_that_day(app, clock):
    clock.now = DAY.replace(hour=21)
    owner, _ = register(app)
    assert summaries(owner) == []


def test_sheds_have_separate_summaries(app, demo, clock):
    clock.now = DAY.replace(hour=9)
    owner_b, _ = register(app)
    clock.now = DAY.replace(hour=20, minute=0)
    assert [s["day"] for s in summaries(owner_b)] == ["2026-12-09"]
    assert summaries(owner_b)[0]["data"]["total_metres"] == 0
    assert len(summaries(demo.owner())) == 3


def test_limit(demo, clock):
    clock.now = DAY.replace(hour=20, minute=0)
    assert [s["day"] for s in summaries(demo.owner(), limit=1)] == ["2026-12-09"]


# --- asking for it -------------------------------------------------------------

def test_today_so_far_by_voice(demo, clock):
    clock.now = DAY.replace(hour=15)
    got = demo.owner().post("/api/ask", json={"transcript": "आजचा हिशोब?"}).json()
    assert got["intent"] == "day_summary"
    assert got["text"].startswith("आजचा हिशोब, आतापर्यंत. एकूण 336 मीटर, 840 रुपये.")
    assert "माग एकूण 1 तास 5 मिनिटे बंद" in got["text"]


def test_today_so_far_in_hindi(demo, clock):
    clock.now = DAY.replace(hour=15)
    got = demo.owner().post("/api/ask", json={"transcript": "आज का हिसाब?", "lang": "hi"}).json()
    assert got["text"].startswith("आज का हिसाब, अब तक. कुल 336 मीटर, 840 रुपये.")


def test_a_weaver_cannot_hear_the_shed_summary(demo):
    got = demo.weaver("Ganesh").post("/api/ask", json={"transcript": "आजचा हिशोब?"}).json()
    assert got["data"] == {"error": "owner_only"}
    assert not re.search(r"\d", got["text"])


@pytest.mark.parametrize("path", ["/api/owner/summaries", "/api/owner/summaries/today"])
def test_summaries_are_owner_only(demo, path):
    assert demo.weaver("Ganesh").get(path).status_code == 403
