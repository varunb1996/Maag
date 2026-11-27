"""End-to-end API tests with FastAPI's TestClient, on a fresh in-memory DB."""

import re
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

RATE = 2.5


@pytest.fixture
def client():
    with TestClient(create_app(db_path=":memory:")) as c:
        yield c


def weaver_id(client, name):
    return next(w["id"] for w in client.get("/api/weavers").json() if w["name"] == name)


def parse(client, transcript, *, role="weaver", weaver="Ganesh", **extra):
    body = {"transcript": transcript, "role": role, **extra}
    if weaver:
        body["weaver_id"] = weaver_id(client, weaver)
    r = client.post("/api/parse", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def confirm(client, entry_id, answer, **extra):
    r = client.post("/api/confirm", json={"entry_id": entry_id, "answer": answer, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def ask(client, transcript, *, role="owner", weaver=None, **extra):
    body = {"transcript": transcript, "role": role, **extra}
    if weaver:
        body["weaver_id"] = weaver_id(client, weaver)
    r = client.post("/api/ask", json=body)
    assert r.status_code == 200, r.text
    return r.json()


GANESH_PAY_Q = "गणेशचे या आठवड्याचे किती पैसे?"


# --- the core flow ------------------------------------------------------

def test_full_flow_log_confirm_then_owner_asks_pay(client):
    before = ask(client, GANESH_PAY_Q)["data"]

    got = parse(client, "सात नंबरवर आज 42 मीटर")
    assert got["kind"] == "entry"
    assert got["text"] == "माग 7, 42 मीटर. बरोबर?"
    assert got["ask_field"] is None
    assert got["entry"]["status"] == "pending"
    assert (got["entry"]["loom"], got["entry"]["metres"]) == (7, 42)

    # Pending entries must not count yet.
    assert ask(client, GANESH_PAY_Q)["data"] == before

    done = confirm(client, got["entry_id"], "हो")
    assert done["done"] is True and done["entry"]["status"] == "confirmed"

    after = ask(client, GANESH_PAY_Q)
    assert after["data"]["metres"] == before["metres"] + 42
    assert after["data"]["pay"] == pytest.approx(before["pay"] + 42 * RATE)
    assert after["text"] == (f"गणेश: या आठवड्यात {before['metres'] + 42} मीटर, "
                             f"{before['pay'] + 42 * RATE:g} रुपये.")


def test_seeded_ganesh_pay_matches_spec(client):
    assert ask(client, GANESH_PAY_Q)["text"] == "गणेश: या आठवड्यात 268 मीटर, 670 रुपये."


def test_speech_uses_marathi_number_words(client):
    # Screen text keeps digits; the spoken version never contains a digit.
    got = parse(client, "सात नंबरवर आज 42 मीटर")
    assert got["speech"] == "माग सात, बेचाळीस मीटर. बरोबर?"
    done = confirm(client, got["entry_id"], "हो")
    assert done["speech"] == "जतन केले: माग सात, बेचाळीस मीटर."
    assert not re.search(r"[0-9०-९]", ask(client, GANESH_PAY_Q)["speech"])
    assert parse(client, "आज पाऊस पडतोय")["speech"] == "समजले नाही. पुन्हा सांगा."


# --- asking only for what is missing ------------------------------------

def test_metres_only_asks_which_loom(client):
    got = parse(client, "42 मीटर")
    assert got["ask_field"] == "loom"
    assert got["text"] == "42 मीटर. कोणता माग?"

    step = confirm(client, got["entry_id"], "सात")
    assert step["ask_field"] is None and step["text"] == "माग 7, 42 मीटर. बरोबर?"
    assert confirm(client, got["entry_id"], "हो")["entry"]["status"] == "confirmed"


def test_loom_only_asks_how_many_metres(client):
    got = parse(client, "माग पाच")
    assert got["ask_field"] == "metres" and got["text"] == "माग 5. किती मीटर?"
    step = confirm(client, got["entry_id"], "अठ्ठेचाळीस")
    assert step["text"] == "माग 5, 48 मीटर. बरोबर?"


def test_loom_out_of_range_is_challenged(client):
    got = parse(client, "माग 17 वर 40 मीटर")
    assert got["ask_field"] == "loom"
    assert "17" in got["text"] and "8" in got["text"]
    step = confirm(client, got["entry_id"], "७")
    assert step["text"] == "माग 7, 40 मीटर. बरोबर?"


def test_metres_above_limit_is_challenged(client):
    got = parse(client, "सात नंबरवर 160 मीटर")
    assert got["ask_field"] == "metres" and "160" in got["text"]
    assert confirm(client, got["entry_id"], "60")["text"] == "माग 7, 60 मीटर. बरोबर?"


def test_no_asks_only_for_metres_then_saves(client):
    got = parse(client, "सात नंबरवर आज 42 मीटर")
    step = confirm(client, got["entry_id"], "नाही")
    assert step["ask_field"] == "metres" and step["text"] == "माग 7. किती मीटर?"
    step = confirm(client, got["entry_id"], "40")
    assert step["text"] == "माग 7, 40 मीटर. बरोबर?"
    done = confirm(client, got["entry_id"], "हो")
    assert (done["entry"]["loom"], done["entry"]["metres"], done["entry"]["status"]) == \
        (7, 40, "confirmed")


def test_no_then_correcting_the_loom_instead(client):
    got = parse(client, "सात नंबरवर आज 42 मीटर")
    confirm(client, got["entry_id"], "नाही")
    step = confirm(client, got["entry_id"], "माग सहा")
    assert step["text"] == "माग 6, 42 मीटर. बरोबर?"


def test_no_with_correction_in_one_go(client):
    got = parse(client, "सात नंबरवर आज 42 मीटर")
    step = confirm(client, got["entry_id"], "नाही, 40 मीटर")
    assert step["text"] == "माग 7, 40 मीटर. बरोबर?"


def test_unclear_answer_repeats_the_question(client):
    got = parse(client, "42 मीटर")
    step = confirm(client, got["entry_id"], "ब्ला ब्ला")
    assert step["understood"] is False
    assert step["ask_field"] == "loom" and step["entry"]["status"] == "pending"


def test_no_while_asked_for_a_field_cancels(client):
    got = parse(client, "42 मीटर")
    step = confirm(client, got["entry_id"], "नाही")
    assert step["done"] is True and step["entry"]["status"] == "rejected"


def test_cannot_confirm_twice(client):
    got = parse(client, "सात नंबरवर आज 42 मीटर")
    confirm(client, got["entry_id"], "हो")
    r = client.post("/api/confirm", json={"entry_id": got["entry_id"], "answer": "हो"})
    assert r.status_code == 409


def test_unknown_entry(client):
    r = client.post("/api/confirm", json={"entry_id": 99999, "answer": "हो"})
    assert r.status_code == 404


# --- stoppages ----------------------------------------------------------

def test_stoppage_flow(client):
    before = ask(client, "सात नंबर आज किती वेळ बंद होता?")["data"]["minutes"]
    got = parse(client, "सात नंबर बंद, ताणा तुटला")
    assert got["text"] == "माग 7 बंद, ताणा तुटला. बरोबर?"
    done = confirm(client, got["entry_id"], "हो")
    assert done["entry"]["type"] == "stop" and done["entry"]["reason"] == "warp_break"
    # The open stop is counted from now, so the total cannot drop.
    assert ask(client, "सात नंबर आज किती वेळ बंद होता?")["data"]["minutes"] >= before


class Clock:
    """A clock the test can move forward."""
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


@pytest.fixture
def timed():
    clock = Clock(datetime(2026, 11, 27, 15, 0))  # seed: loom 7 already stopped 40 min today
    with TestClient(create_app(db_path=":memory:", clock=clock)) as c:
        yield c, clock


LOOM7_TIME_Q = "सात नंबर आज किती वेळ बंद होता?"


def test_stop_then_running_again_records_the_stoppage(timed):
    client, clock = timed
    assert ask(client, LOOM7_TIME_Q)["data"]["minutes"] == 40

    got = parse(client, "सात नंबर बंद, ताणा तुटला")
    assert got["text"] == "माग 7 बंद, ताणा तुटला. बरोबर?"
    assert confirm(client, got["entry_id"], "हो")["entry"]["status"] == "confirmed"

    clock.now += timedelta(minutes=30)
    assert ask(client, LOOM7_TIME_Q)["data"]["minutes"] == 70   # still stopped: counts to now

    got = parse(client, "सात चालू झाला")
    assert got["kind"] == "entry" and got["entry"]["type"] == "start"
    assert got["text"] == "माग 7 चालू झाला. बरोबर?"
    assert got["speech"] == "माग सात चालू झाला. बरोबर?"
    done = confirm(client, got["entry_id"], "हो")
    assert done["text"] == "जतन केले: माग 7 चालू झाला."

    clock.now += timedelta(hours=1)                             # running: no longer counts
    answer = ask(client, LOOM7_TIME_Q)
    assert answer["data"]["minutes"] == 70
    assert answer["text"] == "माग 7 आज 1 तास 10 मिनिटे बंद होता."


def test_unconfirmed_start_does_not_end_the_stoppage(timed):
    client, clock = timed
    got = parse(client, "सात बंद")
    confirm(client, got["entry_id"], "हो")
    parse(client, "सात चालू झाला")          # never confirmed
    clock.now += timedelta(minutes=20)
    assert ask(client, LOOM7_TIME_Q)["data"]["minutes"] == 60


def test_no_on_a_start_asks_which_loom(client):
    got = parse(client, "सात चालू झाला")
    step = confirm(client, got["entry_id"], "नाही")
    assert step["ask_field"] == "loom" and step["text"] == "कोणता माग?"
    assert confirm(client, got["entry_id"], "आठ")["text"] == "माग 8 चालू झाला. बरोबर?"


def test_start_without_loom_asks_which_loom(client):
    got = parse(client, "चालू झाला")
    assert got["ask_field"] == "loom" and got["text"] == "कोणता माग?"


# --- Hindi: screen text follows `lang`, speech follows the voice ----------

HI = {"lang": "hi"}
MARATHI_ONLY = ["माग", "बरोबर", "झाला", "आठवड्यात", "जतन", "कोणता", "किती"]


def test_full_flow_in_hindi(client):
    got = parse(client, "सात नंबर पर बयालीस मीटर", **HI)
    assert got["text"] == "मशीन 7, 42 मीटर. सही है?"
    assert got["speech"] == "मशीन सात, बयालीस मीटर. सही है?"
    done = confirm(client, got["entry_id"], "हां", **HI)
    assert done["text"] == "दर्ज किया: मशीन 7, 42 मीटर."
    pay = ask(client, "गणेश के कितने पैसे बने?", **HI)
    assert pay["text"] == "गणेश: इस हफ़्ते 310 मीटर, 775 रुपये."
    assert pay["speech"] == "गणेश: इस हफ़्ते तीन सौ दस मीटर, सात सौ पचहत्तर रुपये."


@pytest.mark.parametrize("transcript,answers,last_text", [
    ("42 मीटर", [], "42 मीटर. कौन सी मशीन?"),
    ("माग पाच", [], "मशीन 5. कितने मीटर?"),
    ("मशीन नंबर 17 पर 40 मीटर", [], "मशीन 17? शेड में सिर्फ़ 8 मशीनें हैं. कौन सी मशीन?"),
    ("सात नंबरवर 160 मीटर", [], "मशीन 7: 160 मीटर मुमकिन नहीं. कितने मीटर?"),
    ("सात नंबर बंद, ताणा तुटला", [], "मशीन 7 बंद, ताना टूटा. सही है?"),
    ("सात चालू झाला", [], "मशीन 7 चालू हो गई. सही है?"),
    ("सात नंबरवर आज 42 मीटर", ["नहीं"], "मशीन 7. कितने मीटर?"),
    ("42 मीटर", ["नहीं"], "रद्द किया."),
])
def test_every_read_back_in_hindi(client, transcript, answers, last_text):
    got = parse(client, transcript, **HI)
    for a in answers:
        got = confirm(client, got["entry_id"], a, **HI)
    assert got["text"] == last_text
    assert not any(w in got["speech"] for w in MARATHI_ONLY), got["speech"]


def test_hindi_not_understood(client):
    assert parse(client, "आज बारिश हो रही है", **HI)["text"] == "समझ नहीं आया. फिर से बोलिए."


def test_marathi_screen_with_a_hindi_voice(client):
    # Device has only Hindi voices: screen stays Marathi, the voice gets a Hindi sentence.
    got = parse(client, "सात नंबरवर आज 42 मीटर", lang="mr", speech_lang="hi")
    assert got["text"] == "माग 7, 42 मीटर. बरोबर?"
    assert got["speech"] == "मशीन सात, बयालीस मीटर. सही है?"
    done = confirm(client, got["entry_id"], "हो", lang="mr", speech_lang="hi")
    assert done["text"] == "जतन केले: माग 7, 42 मीटर."
    assert done["speech"] == "दर्ज किया: मशीन सात, बयालीस मीटर."


def test_hindi_screen_with_a_marathi_voice(client):
    got = ask(client, "गणेशचे किती पैसे?", lang="hi", speech_lang="mr")
    assert got["text"] == "गणेश: इस हफ़्ते 268 मीटर, 670 रुपये."
    assert got["speech"] == "गणेश: या आठवड्यात दोनशे अडुसष्ठ मीटर, सहाशे सत्तर रुपये."


def test_speech_language_defaults_to_screen_language(client):
    got = parse(client, "सात नंबरवर आज 42 मीटर", **HI)
    assert "बयालीस" in got["speech"]
    got = parse(client, "सात नंबरवर आज 42 मीटर")
    assert got["speech"] == "माग सात, बेचाळीस मीटर. बरोबर?"


def test_unknown_language_is_rejected(client):
    r = client.post("/api/parse", json={"transcript": "हो", "role": "owner", "lang": "fr"})
    assert r.status_code == 422


# --- a weaver asking his own weekly total --------------------------------

def test_weaver_asks_own_pay_by_voice(client):
    got = parse(client, "माझे या आठवड्याचे किती पैसे?", weaver="Ganesh")
    assert got["kind"] == "answer" and got["entry_id"] is None
    assert got["text"] == "गणेश, या आठवड्यात तुमचे 268 मीटर, 670 रुपये."
    assert not re.search(r"[0-9]", got["speech"])

    logged = parse(client, "सात नंबरवर आज 42 मीटर", weaver="Ganesh")
    confirm(client, logged["entry_id"], "हो")
    again = parse(client, "मेरे इस हफ्ते कितने पैसे बने?", weaver="Ganesh")
    assert again["data"]["metres"] == 268 + 42
    assert again["data"]["pay"] == pytest.approx((268 + 42) * RATE)


@pytest.mark.parametrize("name,metres", [("Suresh", 244), ("Mahesh", 229)])
def test_each_weaver_hears_only_their_own_total(client, name, metres):
    got = parse(client, "किती पैसे?", weaver=name)
    assert got["data"]["weaver"] == name and got["data"]["metres"] == metres


def test_owner_asking_my_pay_is_asked_whose(client):
    got = ask(client, "किती पैसे?")
    assert got["data"] == {"error": "need_weaver"}
    assert not re.search(r"\d", got["text"])


# --- alternatives, questions, nonsense ----------------------------------

def test_picks_first_alternative_that_gives_a_full_entry(client):
    got = parse(client, "सात नंबर वर आज बेचाळीस",
                alternatives=["साथ नंबर", "सात नंबरवर आज 42 मीटर", "माग 3 वर 10 मीटर"])
    assert got["text"] == "माग 7, 42 मीटर. बरोबर?"
    assert got["transcript"] == "सात नंबरवर आज 42 मीटर"


def test_gibberish_creates_no_entry(client):
    got = parse(client, "आज पाऊस पडतोय")
    assert got["kind"] == "not_understood" and got["entry_id"] is None


def test_weaver_can_ask_own_pay_from_the_mic(client):
    got = parse(client, GANESH_PAY_Q, weaver="Ganesh")
    assert got["kind"] == "answer" and got["text"].startswith("गणेश: या आठवड्यात 268 मीटर")


@pytest.mark.parametrize("endpoint", ["parse", "ask"])
def test_weaver_never_hears_another_weavers_totals(client, endpoint):
    if endpoint == "parse":
        got = parse(client, GANESH_PAY_Q, weaver="Suresh")
    else:
        got = ask(client, GANESH_PAY_Q, role="weaver", weaver="Suresh")
    assert not re.search(r"\d", got["text"]), got["text"]
    assert "metres" not in got.get("data", {})


def test_owner_question_on_ask(client):
    assert ask(client, "आज सगळ्यात कमी कोणत्या मागावर?")["intent"] == "lowest_loom_today"


def test_weaver_role_needs_a_weaver(client):
    r = client.post("/api/parse", json={"transcript": "सात नंबरवर 42 मीटर", "role": "weaver"})
    assert r.status_code == 400
    r = client.post("/api/parse", json={"transcript": "सात नंबरवर 42 मीटर", "role": "weaver",
                                        "weaver_id": 999})
    assert r.status_code == 404


def test_owner_can_log_for_a_loom(client):
    got = parse(client, "सात नंबरवर आज 42 मीटर", role="owner", weaver=None)
    done = confirm(client, got["entry_id"], "हो")
    assert done["entry"]["weaver_id"] == weaver_id(client, "Mahesh")  # loom 7's weaver


# --- owner summary and main screen --------------------------------------

def test_owner_summary(client):
    s = client.get("/api/owner/summary").json()
    assert s["rate"] == RATE
    rows = {w["name"]: w for w in s["weavers"]}
    assert set(rows) == {"Ganesh", "Suresh", "Ramesh", "Mahesh"}
    assert rows["Ganesh"]["metres"] == 268 and rows["Ganesh"]["pay"] == 670
    for w in s["weavers"]:
        assert w["pay"] == pytest.approx(w["metres"] * RATE)
    assert s["total_metres"] == sum(w["metres"] for w in s["weavers"])


def test_summary_updates_after_confirm(client):
    got = parse(client, "सात नंबरवर आज 42 मीटर")
    confirm(client, got["entry_id"], "हो")
    rows = {w["name"]: w for w in client.get("/api/owner/summary").json()["weavers"]}
    assert rows["Ganesh"]["metres"] == 268 + 42


@pytest.mark.parametrize("path", ["/", "/static/app.js", "/static/style.css"])
def test_browser_always_checks_for_a_newer_page(client, path):
    # Without this, Chrome can keep showing an old copy after an update.
    assert client.get(path).headers["cache-control"] == "no-cache"


def test_main_screen(client):
    r = client.get("/")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert "Use Chrome for voice" in r.text
    for path in ("/static/app.js", "/static/style.css"):
        assert client.get(path).status_code == 200
