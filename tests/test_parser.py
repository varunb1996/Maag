"""Tests for app/parser.py: transcript -> entry / answer / question.

Each case is tagged with the language group it represents, matching the
groups used in the eval: mr (Marathi), mr+hi, mr+en, hi.

The shed in these tests has 8 looms and a 150 m per-entry limit (the seed
defaults), and weavers Ganesh, Suresh, Ramesh and Mahesh.
"""

import pytest

from app.parser import parse

KEYS = {"type", "loom", "metres", "reason", "weaver_name", "intent", "confidence", "missing"}


def case(group, transcript, **expected):
    return pytest.param(transcript, expected, id=f"{group}: {transcript}")


def check(transcript, expected, **kwargs):
    result = parse(transcript, **kwargs)
    assert set(result) == KEYS
    got = {k: result[k] for k in expected}
    assert got == expected, f"parse({transcript!r}) = {result}"
    return result


# --- output entries: loom and metres -------------------------------------

OUTPUT_BOTH = [
    case("mr", "सात नंबरवर आज 42 मीटर", loom=7, metres=42),
    case("mr", "सात नंबरवर आज बेचाळीस मीटर", loom=7, metres=42),
    case("mr", "माग तीन, पस्तीस मीटर", loom=3, metres=35),
    case("mr", "पाच नंबर अठ्ठेचाळीस मीटर झाले", loom=5, metres=48),
    case("mr", "माग ७ वर ४० मीटर", loom=7, metres=40),
    case("mr+hi", "सात नंबर पर बयालीस मीटर", loom=7, metres=42),
    case("mr+hi", "आठ नंबरला पचास मीटर हुआ", loom=8, metres=50),
    case("mr+en", "loom सात, forty two meter", loom=7, metres=42),
    case("mr+en", "सात नंबर मशीन 42 meter", loom=7, metres=42),
    case("mr+en", "machine number 2 वर 38 मीटर", loom=2, metres=38),
    case("hi", "मशीन नंबर तीन पर पैंतालीस मीटर", loom=3, metres=45),
    case("hi", "लूम नंबर छह पर चालीस मीटर", loom=6, metres=40),
    case("hi", "चार नंबर मशीन पर बावन मीटर बना", loom=4, metres=52),
]


@pytest.mark.parametrize("transcript,expected", OUTPUT_BOTH)
def test_output_with_loom_and_metres(transcript, expected):
    check(transcript, {
        **expected, "type": "output", "intent": "log_output",
        "confidence": "high", "missing": [], "reason": None,
    })


# --- output entries with a field missing: never guess --------------------

@pytest.mark.parametrize("transcript,expected", [
    case("mr", "42 मीटर", metres=42),
    case("mr", "आज बेचाळीस मीटर झाले", metres=42),
    case("mr+en", "forty meter", metres=40),
    case("hi", "आज पचपन मीटर", metres=55),
])
def test_metres_only_asks_for_loom(transcript, expected):
    check(transcript, {**expected, "loom": None, "type": "output",
                       "intent": "log_output", "missing": ["loom"]})


@pytest.mark.parametrize("transcript,expected", [
    case("mr", "माग पाच", loom=5),
    case("mr+en", "loom 3", loom=3),
    case("hi", "मशीन नंबर दो", loom=2),
])
def test_loom_only_asks_for_metres(transcript, expected):
    check(transcript, {**expected, "metres": None, "type": "output",
                       "intent": "log_output", "missing": ["metres"]})


@pytest.mark.parametrize("transcript", [
    "सात बेचाळीस",       # two bare numbers: which is which?
    "7 42",
])
def test_unmarked_numbers_are_not_assigned(transcript):
    check(transcript, {"loom": None, "metres": None, "intent": "log_output",
                       "missing": ["loom", "metres"], "confidence": "low"})


# --- range checks -> low confidence -------------------------------------

@pytest.mark.parametrize("transcript,expected", [
    case("mr", "माग 17", loom=17, metres=None, missing=["metres"]),
    case("mr", "सतरा नंबरवर 40 मीटर", loom=17, metres=40, missing=[]),
    case("mr", "माग 0 वर 40 मीटर", loom=0, metres=40, missing=[]),
    case("hi", "मशीन नंबर बारह पर तीस मीटर", loom=12, metres=30, missing=[]),
])
def test_loom_out_of_range_is_low_confidence(transcript, expected):
    check(transcript, {**expected, "confidence": "low", "intent": "log_output"})


@pytest.mark.parametrize("transcript,expected", [
    case("mr", "सात नंबरवर 160 मीटर", loom=7, metres=160),
    case("mr+en", "loom 3 200 meter", loom=3, metres=200),
    case("mr", "सात नंबरवर 0 मीटर", loom=7, metres=0),
])
def test_metres_out_of_range_is_low_confidence(transcript, expected):
    check(transcript, {**expected, "confidence": "low", "missing": []})


def test_metres_at_limit_is_fine():
    check("सात नंबर 150 मीटर", {"metres": 150, "confidence": "high"})


def test_limits_come_from_settings():
    check("माग 10 वर 40 मीटर", {"loom": 10, "confidence": "high"}, loom_count=12)
    check("सात नंबरवर 120 मीटर", {"confidence": "low"}, max_metres=100)


@pytest.mark.parametrize("transcript", [
    "सात नंबरवर एकशे साठ मीटर",   # 160 spoken: numbers.py stops at 100
    "मशीन नंबर सात पर एक सौ बीस मीटर",
])
def test_spoken_hundreds_are_never_silently_truncated(transcript):
    check(transcript, {"confidence": "low"})


# --- stoppages ----------------------------------------------------------

@pytest.mark.parametrize("transcript,expected", [
    case("mr", "सात नंबर बंद, ताणा तुटला", loom=7, reason="warp_break"),
    case("mr", "चार नंबरचा ताणा तुटला", loom=4, reason="warp_break"),
    case("mr+en", "loom 1 बंद, warp तुटला", loom=1, reason="warp_break"),
    case("mr+hi", "तीन नंबर बंद, बाना टूटा", loom=3, reason="weft_break"),
    case("mr", "पाच नंबरचे बीम बदलायचे आहे, माग बंद", loom=5, reason="beam_change"),
    case("hi", "बिजली चली गई, मशीन नंबर चार बंद", loom=4, reason="power_cut"),
    case("mr+en", "loom 2 बंद, power cut", loom=2, reason="power_cut"),
    case("mr", "सहा नंबर बंद, वीज गेली", loom=6, reason="power_cut"),
    case("mr+en", "सहा नंबर बंद, belt तुटला", loom=6, reason="mechanical"),
    case("mr", "आठ नंबर बंद, धागा संपला", loom=8, reason="yarn_shortage"),
    case("mr", "दोन नंबर बंद", loom=2, reason="other"),
    case("hi", "मशीन नंबर पाँच बंद है", loom=5, reason="other"),
])
def test_stoppage_reasons(transcript, expected):
    check(transcript, {**expected, "type": "stop", "intent": "log_stop",
                       "metres": None, "missing": [], "confidence": "high"})


def test_stoppage_without_loom_asks_for_loom():
    check("लाईट गेली, सगळे माग बंद", {
        "type": "stop", "reason": "power_cut", "loom": None, "missing": ["loom"]})


def test_stoppage_loom_out_of_range():
    check("माग 12 बंद", {"type": "stop", "loom": 12, "confidence": "low"})


# --- yes / no -----------------------------------------------------------

@pytest.mark.parametrize("transcript", [
    "हो", "होय", "हो बरोबर", "बरोबर",      # mr
    "हां", "हाँ",                          # hi
    "yes", "Yes.",                        # en
])
def test_yes(transcript):
    check(transcript, {"intent": "yes", "type": None, "loom": None,
                       "metres": None, "missing": []})


@pytest.mark.parametrize("transcript", [
    "नाही", "चूक", "नाही, चूक आहे",
    "बरोबर नाही",                          # "not right": negation wins
    "नहीं",                                # hi
    "no", "No!",                           # en
])
def test_no(transcript):
    check(transcript, {"intent": "no", "type": None, "missing": []})


def test_no_with_a_correction_is_parsed_as_an_entry():
    # "No, 40 metres": the number is the useful part.
    check("नाही, 40 मीटर", {"intent": "log_output", "metres": 40})


# --- owner questions ----------------------------------------------------

@pytest.mark.parametrize("transcript,expected", [
    case("mr", "गणेशचे या आठवड्याचे किती पैसे?", weaver_name="Ganesh"),
    case("mr+hi", "सुरेश का पगार कितना हुआ?", weaver_name="Suresh"),
    case("mr+en", "रमेशची salary किती?", weaver_name="Ramesh"),
    case("mr+en", "Ganesh pay किती?", weaver_name="Ganesh"),
    case("hi", "महेश के कितने रुपये बने?", weaver_name="Mahesh"),
])
def test_weaver_week_pay(transcript, expected):
    check(transcript, {**expected, "intent": "weaver_week_pay", "type": None,
                       "confidence": "high"})


@pytest.mark.parametrize("transcript,expected", [
    case("mr", "गणेशचे या आठवड्यात किती मीटर?", weaver_name="Ganesh"),
    case("mr+en", "Ramesh किती meter झाले?", weaver_name="Ramesh"),
    case("hi", "सुरेश ने इस हफ्ते कितने मीटर बनाए?", weaver_name="Suresh"),
])
def test_weaver_week_metres(transcript, expected):
    check(transcript, {**expected, "intent": "weaver_week_metres", "type": None,
                       "metres": None})


@pytest.mark.parametrize("transcript", [
    "आज सगळ्यात कमी कोणत्या मागावर?",    # mr
    "आज कमी काम कोणत्या मागावर झाले?",   # mr
    "आज सबसे कम किस मशीन पर?",           # hi
    "lowest loom आज कोणता?",              # mr+en
])
def test_lowest_loom_today(transcript):
    check(transcript, {"intent": "lowest_loom_today", "type": None})


@pytest.mark.parametrize("transcript,loom", [
    ("आज किती वेळ बंद होते?", None),              # mr
    ("सात नंबर आज किती वेळ बंद होता?", 7),        # mr, one loom
    ("आज मशीनें कितनी देर बंद रहीं?", None),      # hi
])
def test_stoppage_time_today(transcript, loom):
    check(transcript, {"intent": "stoppage_time_today", "type": None, "loom": loom})


def test_custom_weaver_names():
    check("विठ्ठलचे किती पैसे?", {"intent": "weaver_week_pay", "weaver_name": "Vitthal"},
          weavers={"विठ्ठल": "Vitthal", "vitthal": "Vitthal"})


def test_pay_question_without_a_name_means_my_pay():
    # A weaver asking "how much money?" means his own; the owner is asked "whose?".
    check("किती पैसे?", {"intent": "my_week_pay", "weaver_name": None})


# --- loom running again ("start") ----------------------------------------

@pytest.mark.parametrize("transcript,expected", [
    case("mr", "सात चालू झाला", loom=7),
    case("mr", "सात नंबर सुरू झाला", loom=7),
    case("mr", "लाईट आली, पाच नंबर चालू", loom=5),
    case("mr+hi", "सात नंबर चालू हो गया", loom=7),
    case("mr+en", "loom 4 start झाला", loom=4),
    case("hi", "मशीन नंबर तीन शुरू हो गई", loom=3),
])
def test_loom_running_again(transcript, expected):
    check(transcript, {**expected, "type": "start", "intent": "log_start", "reason": None,
                       "metres": None, "missing": [], "confidence": "high"})


def test_start_without_loom_asks_for_loom():
    check("चालू झाला", {"type": "start", "loom": None, "missing": ["loom"]})


def test_start_loom_out_of_range():
    check("माग 12 चालू", {"type": "start", "loom": 12, "confidence": "low"})


def test_not_running_is_a_stop():
    check("सात नंबर चालू नाही", {"type": "stop", "loom": 7, "reason": "other"})


@pytest.mark.parametrize("transcript,loom", [
    ("सात बंद", 7),                 # a lone number in a stop/start sentence is the loom
    ("सात बंद, ताणा तुटला", 7),
    ("आठ चालू", 8),
])
def test_bare_number_is_the_loom_in_stop_and_start(transcript, loom):
    check(transcript, {"loom": loom, "missing": [], "confidence": "high"})


def test_two_bare_numbers_in_a_stop_are_not_guessed():
    check("सात आठ बंद", {"type": "stop", "loom": None, "missing": ["loom"], "confidence": "low"})


def test_power_going_is_not_a_start():
    # "चली गई" (went away): must not be read as "चालू".
    check("बिजली चली गई, मशीन नंबर चार बंद", {"type": "stop", "reason": "power_cut"})


# --- English words as Chrome writes them in Devanagari (mr+en) ------------
# Different sentences from eval/cases.jsonl, so the eval stays a fair check.

@pytest.mark.parametrize("transcript,expected", [
    case("mr+en", "सेव्हन नंबरवर फोर्टी टू मीटर", intent="log_output", loom=7, metres=42),
    case("mr+en", "लूम थ्री वर थर्टी फाइव मीटर", intent="log_output", loom=3, metres=35),
    case("mr+en", "टू नंबर स्टॉप झाला", intent="log_stop", loom=2),
    case("mr+en", "एट नंबर स्टार्ट केला", intent="log_start", loom=8),
    case("mr+en", "फाइव नंबर रनिंग झाला", intent="log_start", loom=5),
    case("mr+en", "सिक्स नंबर बंद, वार्प तुटला", intent="log_stop", loom=6, reason="warp_break"),
    case("mr+en", "थ्री नंबर बंद, पॉवर गेली", intent="log_stop", loom=3, reason="power_cut"),
    case("mr+en", "माझी सॅलरी किती झाली?", intent="my_week_pay"),
    case("mr+en", "माझं पेमेंट सांगा", intent="my_week_pay"),
    case("mr+en", "सुरेशचं पेमेंट किती?", intent="weaver_week_pay", weaver_name="Suresh"),
    case("mr+en", "माझं किती मीटर झालं?", intent="my_week_metres"),
    case("mr+en", "येस", intent="yes"),
    case("mr+en", "ओके", intent="yes"),
    case("mr+en", "नो", intent="no"),
])
def test_devanagari_english(transcript, expected):
    check(transcript, expected)


# --- a weaver asking about himself ---------------------------------------

@pytest.mark.parametrize("transcript", [
    "माझे या आठवड्याचे किती पैसे?",       # mr
    "मला किती पगार मिळणार?",              # mr
    "माझे पैसे सांगा",                    # mr, no question word
    "मेरे इस हफ्ते कितने पैसे बने?",       # mr+hi / hi
    "माझी salary किती?",                  # mr+en
    "मेरा कितना पैसा हुआ?",               # hi
])
def test_my_week_pay(transcript):
    check(transcript, {"intent": "my_week_pay", "weaver_name": None, "type": None,
                       "confidence": "high"})


@pytest.mark.parametrize("transcript", [
    "माझे या आठवड्यात किती मीटर झाले?",   # mr
    "मी किती मीटर केले?",                 # mr
    "my meter किती?",                     # mr+en
    "मैंने कितने मीटर बनाए?",             # hi
])
def test_my_week_metres(transcript):
    check(transcript, {"intent": "my_week_metres", "weaver_name": None, "type": None,
                       "metres": None})


# A name the shed doesn't know is still a name: "सचिनचे किती पैसे?" asks about
# सचिन, not about me. (The API then says "not found" or "only your own".)
@pytest.mark.parametrize("transcript,intent,name", [
    ("सचिनचे किती पैसे?", "weaver_week_pay", "सचिन"),
    ("सचिनचा पगार किती?", "weaver_week_pay", "सचिन"),
    ("सचिनची salary किती?", "weaver_week_pay", "सचिन"),
    ("सचिनचे किती मीटर झाले?", "weaver_week_metres", "सचिन"),
    ("सचिन के कितने पैसे बने?", "weaver_week_pay", "सचिन"),
    ("सचिन का पगार कितना?", "weaver_week_pay", "सचिन"),
])
def test_unknown_name_is_still_a_question_about_that_name(transcript, intent, name):
    check(transcript, {"intent": intent, "weaver_name": name, "type": None})


@pytest.mark.parametrize("transcript,intent", [
    ("या आठवड्याचे किती पैसे?", "my_week_pay"),
    ("आठवड्याचे पैसे किती?", "my_week_pay"),     # "the week's", not a name
    ("आजचे किती मीटर झाले?", "my_week_metres"),  # "today's"
    ("इस हफ्ते के कितने पैसे?", "my_week_pay"),
    ("हफ्ते के कितने पैसे?", "my_week_pay"),
    ("मेरे कितने पैसे बने?", "my_week_pay"),
])
def test_time_words_are_not_names(transcript, intent):
    check(transcript, {"intent": intent, "weaver_name": None})


# "हिशोब" (the account): today's summary, unless it's someone's account.
@pytest.mark.parametrize("transcript,intent,name", [
    ("आजचा हिशोब?", "day_summary", None),
    ("आजचा हिशोब सांगा", "day_summary", None),
    ("हिशोब", "day_summary", None),
    ("आज का हिसाब?", "day_summary", None),
    ("today summary", "day_summary", None),
    ("गणेशचा हिशोब", "weaver_week_pay", "Ganesh"),
    ("माझा हिशोब", "my_week_pay", None),
    ("मेरा हिसाब", "my_week_pay", None),
])
def test_summary_question(transcript, intent, name):
    check(transcript, {"intent": intent, "weaver_name": name, "type": None})


# Recognisers spell a nasal either as a dot (नंबर) or a half letter (नम्बर), and
# write "metre" as मीटर, मिटर or मेटर. All mean the same thing.
@pytest.mark.parametrize("transcript,expected", [
    case("hi", "सात नम्बर पर 42 मीटर", intent="log_output", loom=7, metres=42),
    case("hi", "मशीन नम्बर तीन पर पैतालीस मेटर", intent="log_output", loom=3, metres=45),
    case("mr", "आठ नम्बर बन्द, धागा सम्पला", intent="log_stop", loom=8, reason="yarn_shortage"),
    case("mr", "पाच नंबरवर चाळीस मेटर", intent="log_output", loom=5, metres=40),
    case("hi", "मशिन नम्बर दो पर पचास मीटर्स", intent="log_output", loom=2, metres=50),
    case("hi", "पन्द्रह नम्बर पर बीस मीटर", intent="log_output", loom=15, metres=20),
])
def test_spelling_variants_from_real_recognisers(transcript, expected):
    check(transcript, expected)


def test_named_question_still_wins_over_my():
    check("माझ्या गणेशचे किती पैसे?", {"intent": "weaver_week_pay", "weaver_name": "Ganesh"})


def test_lowest_loom_with_metre_word_is_not_my_metres():
    check("आज सगळ्यात कमी मीटर कोणत्या मागावर?", {"intent": "lowest_loom_today"})


def test_my_metres_statement_with_a_number_is_an_entry():
    check("माझे 42 मीटर सात नंबरवर", {"intent": "log_output", "loom": 7, "metres": 42})


# --- gibberish ----------------------------------------------------------

@pytest.mark.parametrize("transcript", [
    "", "   ", "asdf qwerty", "ब्ला ब्ला ब्ला", "आज पाऊस पडतोय", "चहा आणा",
    "मी जेवायला जातो",   # "मी" means "I" here, not metres
])
def test_gibberish_is_unknown(transcript):
    check(transcript, {"intent": "unknown", "type": None, "loom": None, "metres": None,
                       "reason": None, "weaver_name": None, "confidence": "low",
                       "missing": []})
