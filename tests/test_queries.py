"""Tests for app/db.py (schema, seed) and app/queries.py (answers).

All times are shed-local (IST). NOW is a fixed Friday evening so the seed's
three days (Wed, Thu, Fri) and "today" are deterministic.

Seed, per loom, metres on day -2, -1, today (all confirmed):
  Ganesh  loom 1: 45 44 46   loom 2: 43 46 44   -> 268 m -> ₹670
  Suresh  loom 3: 40 42 41   loom 4: 38 44 39   -> 244 m -> ₹610
  Ramesh  loom 5: 47 45 48   loom 6: 42 40 43   -> 265 m -> ₹662.50
  Mahesh  loom 7: 36 39 35   loom 8: 41 38 40   -> 229 m -> ₹572.50
Stoppages today: loom 7 10:00-10:40 (warp), loom 3 14:00-14:25 (power).
Yesterday: loom 5 11:00-12:30 (beam).
"""

import re
from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from app import db
from app.messages import MESSAGES, REASONS
from app.parser import parse
from app.queries import (answer, format_minutes, lowest_loom_today, stoppage_minutes_today,
                         weaver_week)

NOW = datetime(2026, 11, 27, 19, 0)  # Friday
WEAVERS = ["Ganesh", "Suresh", "Ramesh", "Mahesh"]
SEED_METRES = {"Ganesh": 268, "Suresh": 244, "Ramesh": 265, "Mahesh": 229}


@pytest.fixture
def conn():
    c = db.connect(":memory:")
    db.init_db(c)
    db.seed(c, now=NOW)
    yield c
    c.close()


@pytest.fixture
def empty_shed():
    """Weavers, looms and settings, but no entries."""
    c = db.connect(":memory:")
    db.init_db(c)
    db.seed(c, now=NOW, with_entries=False)
    yield c
    c.close()


def shed(conn):
    """The demo shed the seed creates."""
    return db.demo_shed_id(conn)


def wid(conn, name):
    return db.get_weaver(conn, shed(conn), name)["id"]


def add_output(conn, loom, metres, *, status="confirmed", at=None, weaver=None):
    weaver_id = wid(conn, weaver) if weaver else db.weaver_for_loom(conn, shed(conn), loom)
    return db.add_entry(conn, shed_id=shed(conn), type="output", loom=loom, metres=metres, weaver_id=weaver_id,
                        status=status, created_at=at or NOW - timedelta(hours=1))


def add_stop(conn, loom, at, *, kind="stop", status="confirmed", reason="other"):
    return db.add_entry(conn, shed_id=shed(conn), type=kind, loom=loom, reason=reason if kind == "stop" else None,
                        weaver_id=db.weaver_for_loom(conn, shed(conn), loom), status=status, created_at=at)


def ask(conn, intent, *, role="owner", asker=None, weaver_name=None, loom=None, lang="mr"):
    parsed = {"intent": intent, "weaver_name": weaver_name, "loom": loom}
    weaver_id = wid(conn, asker) if asker else None
    return answer(conn, parsed, shed_id=shed(conn), role=role, weaver_id=weaver_id, now=NOW, lang=lang)


# --- schema and seed ----------------------------------------------------

def test_seed_shape(conn):
    assert [w["name"] for w in db.list_weavers(conn, shed(conn))] == WEAVERS
    assert db.get_settings(conn, shed(conn)) == {
        "piece_rate_per_metre": 2.5, "loom_count": 8, "max_metres_per_entry": 150}
    looms = conn.execute("SELECT number, weaver_id FROM looms ORDER BY number").fetchall()
    assert [l["number"] for l in looms] == list(range(1, 9))
    assert all(l["weaver_id"] is not None for l in looms)


def test_seed_spans_three_days_and_is_marked_sample(conn):
    rows = conn.execute("SELECT DISTINCT substr(created_at, 1, 10) AS d, transcript "
                        "FROM entries").fetchall()
    assert {r["d"] for r in rows} == {"2026-11-25", "2026-11-26", "2026-11-27"}
    assert {r["transcript"] for r in rows} == {db.SAMPLE_TRANSCRIPT}


def test_seed_is_idempotent(conn):
    before = conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
    db.seed(conn, now=NOW)
    assert conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0] == before
    assert len(db.list_weavers(conn, shed(conn))) == 4


def test_entry_status_must_be_valid(conn):
    with pytest.raises(Exception):
        add_output(conn, 1, 40, status="maybe")


def test_set_entry_status(conn):
    entry_id = add_output(conn, 1, 40, status="pending")
    db.set_entry_status(conn, entry_id, "confirmed")
    assert db.get_entry(conn, entry_id)["status"] == "confirmed"


# --- weekly metres and pay ----------------------------------------------

@pytest.mark.parametrize("name", WEAVERS)
def test_seed_weekly_metres(conn, name):
    assert weaver_week(conn, wid(conn, name), now=NOW)["metres"] == SEED_METRES[name]


@pytest.mark.parametrize("name", WEAVERS)
def test_pay_is_confirmed_metres_times_piece_rate(conn, name):
    week = weaver_week(conn, wid(conn, name), now=NOW)
    assert week["pay"] == Decimal(week["metres"]) * Decimal("2.50")


def test_pay_keeps_the_rate_each_entry_was_confirmed_at(conn):
    db.update_settings(conn, shed(conn), piece_rate_per_metre=3.0)
    assert weaver_week(conn, wid(conn, "Ganesh"), now=NOW)["pay"] == Decimal("670")
    add_output(conn, 1, 10)   # confirmed after the change: paid at 3.00
    assert weaver_week(conn, wid(conn, "Ganesh"), now=NOW)["pay"] == Decimal("700")


def test_owner_asks_ganesh_pay_end_to_end(conn):
    parsed = parse("गणेशचे या आठवड्याचे किती पैसे?")
    result = answer(conn, parsed, shed_id=shed(conn), role="owner", now=NOW)
    assert result["text"] == "गणेश: या आठवड्यात 268 मीटर, 670 रुपये."
    assert result["data"]["metres"] == 268 and result["data"]["pay"] == 670.0


def test_weekly_metres_answer(conn):
    result = ask(conn, "weaver_week_metres", weaver_name="Suresh")
    assert result["text"] == "सुरेश: या आठवड्यात 244 मीटर."


def test_paise_are_spoken_with_two_decimals(conn):
    assert ask(conn, "weaver_week_pay", weaver_name="Ramesh")["text"] == \
        "रमेश: या आठवड्यात 265 मीटर, 662.50 रुपये."


def test_new_confirmed_entry_is_added_to_the_week(conn):
    add_output(conn, 1, 42)  # loom 1 is Ganesh's
    assert weaver_week(conn, wid(conn, "Ganesh"), now=NOW)["metres"] == 268 + 42


@pytest.mark.parametrize("status", ["pending", "rejected"])
def test_unconfirmed_entries_never_count(conn, status):
    add_output(conn, 1, 99, status=status)
    week = weaver_week(conn, wid(conn, "Ganesh"), now=NOW)
    assert week["metres"] == 268 and week["pay"] == Decimal("670")


def test_week_is_the_last_seven_days(conn):
    add_output(conn, 1, 10, at=datetime(2026, 11, 21, 8, 0))   # 6 days ago: counts
    add_output(conn, 1, 20, at=datetime(2026, 11, 20, 23, 59))  # 7 days ago: does not
    assert weaver_week(conn, wid(conn, "Ganesh"), now=NOW)["metres"] == 268 + 10


def test_metres_belong_to_the_weaver_who_logged_them(conn):
    # Suresh covers loom 1 for a shift: those metres are his, not Ganesh's.
    add_output(conn, 1, 30, weaver="Suresh")
    assert weaver_week(conn, wid(conn, "Ganesh"), now=NOW)["metres"] == 268
    assert weaver_week(conn, wid(conn, "Suresh"), now=NOW)["metres"] == 244 + 30


def test_stop_entries_do_not_add_metres(conn):
    add_stop(conn, 1, NOW - timedelta(minutes=5))
    assert weaver_week(conn, wid(conn, "Ganesh"), now=NOW)["metres"] == 268


def test_weaver_with_no_entries_gets_zero(empty_shed):
    result = ask(empty_shed, "weaver_week_pay", weaver_name="Ganesh")
    assert result["text"] == "गणेश: या आठवड्यात 0 मीटर, 0 रुपये."


def test_unknown_weaver(conn):
    result = ask(conn, "weaver_week_pay", weaver_name="Vitthal")
    assert result["data"] == {"error": "unknown_weaver"}
    assert not re.search(r"\d", result["text"])


# --- privacy: a weaver never hears another weaver's totals ----------------

@pytest.mark.parametrize("intent", ["weaver_week_pay", "weaver_week_metres"])
@pytest.mark.parametrize("asker", WEAVERS)
@pytest.mark.parametrize("target", WEAVERS)
def test_weaver_only_hears_own_totals(conn, intent, asker, target):
    result = ask(conn, intent, role="weaver", asker=asker, weaver_name=target)
    if asker == target:
        assert result["data"]["metres"] == SEED_METRES[target]
    else:
        assert result["data"] == {"error": "not_allowed"}
        assert not re.search(r"\d", result["text"]), result["text"]


@pytest.mark.parametrize("intent", ["lowest_loom_today", "stoppage_time_today"])
def test_shed_wide_questions_are_owner_only(conn, intent):
    result = ask(conn, intent, role="weaver", asker="Ganesh")
    assert result["data"] == {"error": "owner_only"}
    assert not re.search(r"\d", result["text"])


def test_weaver_without_identity_gets_nothing(conn):
    result = ask(conn, "weaver_week_pay", role="weaver", asker=None, weaver_name="Ganesh")
    assert result["data"] == {"error": "not_allowed"}


def test_owner_can_ask_about_anyone(conn):
    for name in WEAVERS:
        assert ask(conn, "weaver_week_metres", weaver_name=name)["data"]["metres"] == \
            SEED_METRES[name]


# --- a weaver asking about himself ---------------------------------------

@pytest.mark.parametrize("name", WEAVERS)
def test_my_week_pay_is_the_askers_own(conn, name):
    result = ask(conn, "my_week_pay", role="weaver", asker=name)
    week = weaver_week(conn, wid(conn, name), now=NOW)
    assert result["data"]["weaver"] == name
    assert result["data"]["metres"] == SEED_METRES[name]
    assert Decimal(str(result["data"]["pay"])) == week["pay"]


def test_my_week_texts(conn):
    assert ask(conn, "my_week_pay", role="weaver", asker="Ganesh")["text"] == \
        "गणेश, या आठवड्यात तुमचे 268 मीटर, 670 रुपये."
    assert ask(conn, "my_week_metres", role="weaver", asker="Suresh")["text"] == \
        "सुरेश, या आठवड्यात तुमचे 244 मीटर."


def test_my_week_counts_only_confirmed(conn):
    add_output(conn, 1, 50, status="pending")
    add_output(conn, 2, 10)
    assert ask(conn, "my_week_metres", role="weaver", asker="Ganesh")["data"]["metres"] == 278


@pytest.mark.parametrize("intent", ["my_week_pay", "my_week_metres"])
def test_owner_asking_my_week_is_asked_whose(conn, intent):
    result = ask(conn, intent, role="owner")
    assert result["data"] == {"error": "need_weaver"}
    assert not re.search(r"\d", result["text"])


def test_my_week_without_identity_gets_nothing(conn):
    result = ask(conn, "my_week_pay", role="weaver", asker=None)
    assert result["data"] == {"error": "not_allowed"}


# --- lowest loom today --------------------------------------------------

def test_lowest_loom_today_from_seed(conn):
    assert lowest_loom_today(conn, shed(conn), now=NOW) == {"loom": 7, "metres": 35}
    assert ask(conn, "lowest_loom_today")["text"] == "आज सगळ्यात कमी: माग 7, 35 मीटर."


def test_loom_with_no_entry_today_counts_as_zero(empty_shed):
    for loom in range(1, 8):
        add_output(empty_shed, loom, 40)
    assert lowest_loom_today(empty_shed, shed(empty_shed), now=NOW) == {"loom": 8, "metres": 0}


def test_lowest_loom_ignores_pending_and_other_days(empty_shed):
    for loom in range(1, 9):
        add_output(empty_shed, loom, 40 + loom)
    add_output(empty_shed, 5, 1, status="pending")
    add_output(empty_shed, 6, 100, at=NOW - timedelta(days=1))
    assert lowest_loom_today(empty_shed, shed(empty_shed), now=NOW) == {"loom": 1, "metres": 41}


def test_lowest_loom_tie_picks_lower_number(empty_shed):
    for loom in range(1, 9):
        add_output(empty_shed, loom, 40)
    assert lowest_loom_today(empty_shed, shed(empty_shed), now=NOW)["loom"] == 1


def test_lowest_loom_with_no_entries_today(empty_shed):
    assert lowest_loom_today(empty_shed, shed(empty_shed), now=NOW) is None
    assert ask(empty_shed, "lowest_loom_today")["text"] == "आज अजून कोणतीही नोंद नाही."


# --- stoppage time today ------------------------------------------------

def test_stoppage_time_from_seed(conn):
    assert stoppage_minutes_today(conn, shed(conn), now=NOW) == 65
    assert stoppage_minutes_today(conn, shed(conn), now=NOW, loom=7) == 40
    assert stoppage_minutes_today(conn, shed(conn), now=NOW, loom=5) == 0  # yesterday's stop
    assert ask(conn, "stoppage_time_today")["text"] == "आज माग एकूण 1 तास 5 मिनिटे बंद होते."
    assert ask(conn, "stoppage_time_today", loom=7)["text"] == "माग 7 आज 40 मिनिटे बंद होता."


def test_open_stoppage_runs_until_now(conn):
    add_stop(conn, 2, NOW - timedelta(minutes=30))
    assert stoppage_minutes_today(conn, shed(conn), now=NOW, loom=2) == 30
    assert stoppage_minutes_today(conn, shed(conn), now=NOW) == 95


def test_repeated_stop_is_not_double_counted(empty_shed):
    add_stop(empty_shed, 1, NOW.replace(hour=9))
    add_stop(empty_shed, 1, NOW.replace(hour=9, minute=10))
    add_stop(empty_shed, 1, NOW.replace(hour=9, minute=20), kind="start")
    assert stoppage_minutes_today(empty_shed, shed(empty_shed), now=NOW) == 20


def test_unconfirmed_stoppages_never_count(empty_shed):
    add_stop(empty_shed, 1, NOW.replace(hour=9), status="pending")
    add_stop(empty_shed, 2, NOW.replace(hour=9), status="rejected")
    assert stoppage_minutes_today(empty_shed, shed(empty_shed), now=NOW) == 0
    assert ask(empty_shed, "stoppage_time_today")["text"] == "आज कोणताही माग बंद झाला नाही."


def test_stoppage_whole_hours(empty_shed):
    add_stop(empty_shed, 1, NOW.replace(hour=9))
    add_stop(empty_shed, 1, NOW.replace(hour=11), kind="start")
    assert ask(empty_shed, "stoppage_time_today")["text"] == "आज माग एकूण 2 तास बंद होते."


# --- Hindi answers ------------------------------------------------------

def test_every_message_exists_in_both_languages():
    assert set(MESSAGES["mr"]) == set(MESSAGES["hi"])
    assert set(REASONS["mr"]) == set(REASONS["hi"])


@pytest.mark.parametrize("kwargs,text", [
    (dict(intent="weaver_week_pay", weaver_name="Ganesh"), "गणेश: इस हफ़्ते 268 मीटर, 670 रुपये."),
    (dict(intent="weaver_week_metres", weaver_name="Suresh"), "सुरेश: इस हफ़्ते 244 मीटर."),
    (dict(intent="my_week_pay", role="weaver", asker="Ramesh"),
     "रमेश, इस हफ़्ते आपके 265 मीटर, 662.50 रुपये."),
    (dict(intent="my_week_metres", role="weaver", asker="Mahesh"), "महेश, इस हफ़्ते आपके 229 मीटर."),
    (dict(intent="lowest_loom_today"), "आज सबसे कम: मशीन 7, 35 मीटर."),
    (dict(intent="stoppage_time_today"), "आज मशीनें कुल 1 घंटा 5 मिनट बंद रहीं."),
    (dict(intent="stoppage_time_today", loom=7), "मशीन 7 आज 40 मिनट बंद रही."),
    (dict(intent="stoppage_time_today", loom=5), "मशीन 5 आज बंद नहीं हुई."),
    (dict(intent="weaver_week_pay", role="weaver", asker="Suresh", weaver_name="Ganesh"),
     "आप सिर्फ़ अपना हिसाब सुन सकते हैं."),
    (dict(intent="lowest_loom_today", role="weaver", asker="Ganesh"),
     "यह सवाल सिर्फ़ मालिक के लिए है."),
    (dict(intent="my_week_pay"), "किसका? बुनकर का नाम बताइए."),
    (dict(intent="weaver_week_pay", weaver_name="Vitthal"), "यह बुनकर नहीं मिला."),
    (dict(intent="unknown"), "सवाल समझ नहीं आया. फिर से बोलिए."),
])
def test_hindi_answers(conn, kwargs, text):
    assert ask(conn, lang="hi", **kwargs)["text"] == text


def test_hindi_empty_shed_answers(empty_shed):
    assert ask(empty_shed, "lowest_loom_today", lang="hi")["text"] == "आज अभी तक कोई एंट्री नहीं हुई."
    assert ask(empty_shed, "stoppage_time_today", lang="hi")["text"] == "आज कोई मशीन बंद नहीं हुई."


@pytest.mark.parametrize("intent,extra", [
    ("weaver_week_pay", {"weaver_name": "Ganesh"}), ("lowest_loom_today", {}),
    ("stoppage_time_today", {"loom": 7}),
])
def test_language_changes_only_the_text(conn, intent, extra):
    assert ask(conn, intent, lang="hi", **extra)["data"] == ask(conn, intent, lang="mr", **extra)["data"]


@pytest.mark.parametrize("minutes,lang,text", [
    (65, "hi", "1 घंटा 5 मिनट"), (120, "hi", "2 घंटे"), (40, "hi", "40 मिनट"),
    (65, "mr", "1 तास 5 मिनिटे"), (1, "mr", "1 मिनिट"),
])
def test_format_minutes(minutes, lang, text):
    assert format_minutes(minutes, lang) == text


# --- anything else ------------------------------------------------------

def test_unsupported_intent(conn):
    result = ask(conn, "unknown")
    assert result["data"] == {"error": "not_understood"}
