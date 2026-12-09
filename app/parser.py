"""Transcript -> entry, yes/no answer, or owner question. Rule-based, local.

    parse("सात नंबरवर आज 42 मीटर")
    -> {"type": "output", "loom": 7, "metres": 42, "intent": "log_output",
        "confidence": "high", "missing": [], ...}

Rules (see SPEC.md, "Parser spec"):
- A number directly followed by a metre word is metres. Otherwise a number
  next to a loom word (नंबर, माग, loom, मशीन) is the loom.
- Never guess. A field we cannot place is None and listed in `missing`;
  a number we cannot place, a loom outside 1..loom_count, or metres
  outside 1..max_metres makes the result low confidence.
"""

from __future__ import annotations

from app.numbers import NumberMatch, find_numbers, normalize, to_int, tokenize

DEFAULT_WEAVERS = {
    "गणेश": "Ganesh", "ganesh": "Ganesh",
    "सुरेश": "Suresh", "suresh": "Suresh",
    "रमेश": "Ramesh", "ramesh": "Ramesh",
    "महेश": "Mahesh", "mahesh": "Mahesh",
}


def _n(words: str) -> frozenset[str]:
    return frozenset(normalize(w) for w in words.split())


def _p(words: str) -> tuple[str, ...]:
    return tuple(normalize(w) for w in words.split())


# Loom words: exact forms, plus prefixes that take Marathi endings (नंबरवर).
# "माग" is exact-only: as a prefix it would catch मागे, मागच्या, मागितले.
LOOM_EXACT = _n("माग मागावर मागवर मागाचा मागाची मागाचे मागाला मागात मागा मागाने "
                "loom looms लूम नं")
LOOM_PREFIX = _p("नंबर number मशीन मशिन machine")
METRE_PREFIX = _p("मीटर मिटर मेटर meter metre")
METRE_WEAK = _n("मी मि m mtr")   # "मी" is also "I": only used if no loom word is next to it

# Each list also has the English words as Chrome's Marathi/Hindi recognisers
# write them in Devanagari (स्टॉप, पेमेंट, येस): Marathi+English speakers
# say these, and missing them made that group the worst heard in the eval.
YES = _n("हो होय हां हांजी yes yeah yep बरोबर ठीक सही ok okay correct येस ओके")
NO = _n("नाही नहीं नको नाय चूक गलत no nope wrong नो")
QUESTION = _n("किती कितना कितनी कितने किस कोणता कोणती कोणत्या कोण कौन कौनसा "
              "काय क्या how which what")
PAY_PREFIX = _p("पैस पैश रुपय रुपए पगार मजुरी pay money salar wage पेमेंट सॅलरी सैलरी सॅलेरी")
LOWEST = _n("कमी कम lowest least minimum लोएस्ट")
SUMMARY_PREFIX = _p("हिशोब हिशेब हिसाब summary समरी")   # "the account": the day's summary
STOP_PREFIX = _p("बंद रुक थांब stop स्टॉप")
# Running again. Not "चल": "बिजली चली गई" means the power went.
START_PREFIX = _p("चालू चालु सुरू सुरु शुरू start running स्टार्ट रनिंग")
SELF = _n("माझे माझा माझी माझ्या माझं मला मी मैं मैंने मेरा मेरे मेरी मुझे my mine me i")
HUNDRED = _n("सौ शंभर hundred हंड्रेड")
HUNDREDS_SUFFIX = normalize("शे")  # एकशे, दीडशे: 100+ spoken in Marathi

# "Whose?": Marathi glues it on (सचिनचे, सचिनचा, सचिनच्या), Hindi puts it after (सचिन के).
GENITIVE_SUFFIXES = tuple(sorted(_p("च्या चे चा ची चं"), key=len, reverse=True))
HINDI_GENITIVE = _n("का के की")
# Words that take "whose" endings but are not people: आठवड्याचे (the week's), आजचे (today's)...
NOT_NAMES = _n("आठवडा आठवड्या आठवड हफ्ते हफ्ता हफ़्ते हप्त्या आज आजच्या काल कालच्या "
               "महिना महिन्या महीने महीना दिवस दिवसा शेड माग मशीन लूम या इस त्या उस "
               "सगळ्या सर्व सब एकूण")

# First match wins, in this order.
REASONS = [
    ("warp_break", _p("ताण ताना warp वार्प")),
    ("weft_break", _p("बाण बाना weft वेफ्ट")),
    ("beam_change", _p("बीम beam")),
    ("power_cut", _p("लाईट लाइट light वीज बिजली करंट current power पॉवर पावर")),
    ("mechanical", _p("बेल्ट belt मोटर motor गियर gear शटल shuttle दुरुस्त बिघड "
                      "रिपेअर repair mechanical")),
    ("yarn_shortage", _p("धागा धागे सूत सुत yarn thread यार्न")),
]

_DIGIT_MAX = 100_000  # let "160 मीटर" through so it can be challenged


def _is_loom_word(tok: str | None) -> bool:
    return tok is not None and (tok in LOOM_EXACT or tok.startswith(LOOM_PREFIX))


def _is_metre_word(tok: str | None) -> bool:
    return tok is not None and tok.startswith(METRE_PREFIX)


def _has_prefix(tokens: list[str], prefixes: tuple[str, ...]) -> bool:
    return any(t.startswith(prefixes) for t in tokens)


def _find_weaver(tokens: list[str], weavers: dict[str, str]) -> str | None:
    # Longest alias first; prefix match so "गणेशचे" finds "गणेश".
    aliases = sorted(((normalize(a), n) for a, n in weavers.items()),
                     key=lambda an: len(an[0]), reverse=True)
    for tok in tokens:
        for alias, name in aliases:
            if tok.startswith(alias):
                return name
    return None


def _unknown_name(tokens: list[str]) -> str | None:
    """The name in "सचिनचे किती पैसे?" / "सचिन के कितने पैसे?", if the sentence
    starts with one. Time words, numbers, loom words and question words are not names."""
    first = tokens[0]
    if len(tokens) > 1 and tokens[1] in HINDI_GENITIVE:
        stem = first
    else:
        stem = next((first[:-len(s)] for s in GENITIVE_SUFFIXES
                     if first.endswith(s) and len(first) > len(s)), None)
    if (not stem or len(stem) < 2 or stem in NOT_NAMES or stem in QUESTION or stem in SELF
            or _is_loom_word(stem) or to_int(stem) is not None):
        return None
    return stem


def _find_reason(tokens: list[str]) -> str | None:
    for reason, prefixes in REASONS:
        if _has_prefix(tokens, prefixes):
            return reason
    return None


def _assign(tokens: list[str], nums: list[NumberMatch]):
    """Split numbers into loom / metres by their neighbouring words.

    Returns (loom, metres, clash, unplaced): clash is True if a field got two
    different values; unplaced lists numbers next to neither kind of word.
    """
    looms, metres, unplaced = [], [], []
    for m in nums:
        before = tokens[m.start - 1] if m.start > 0 else None
        after = tokens[m.end + 1] if m.end + 1 < len(tokens) else None
        if _is_metre_word(after):
            metres.append(m.value)
        elif _is_loom_word(before) or _is_loom_word(after):
            looms.append(m.value)
        elif after in METRE_WEAK:
            metres.append(m.value)
        else:
            unplaced.append(m.value)

    def single(values):
        distinct = set(values)
        return (values[0], False) if len(distinct) == 1 else (None, len(distinct) > 1)

    loom, loom_clash = single(looms)
    metre, metre_clash = single(metres)
    return loom, metre, loom_clash or metre_clash, unplaced


def _spoken_hundreds(tokens: list[str], nums: list[NumberMatch]) -> bool:
    """True if the speaker said a number above 100 in words (we only read 0-100)."""
    starts = {m.start for m in nums}
    for i, tok in enumerate(tokens):
        if tok.endswith(HUNDREDS_SUFFIX) and len(tok) > len(HUNDREDS_SUFFIX):
            return True
        if tok in HUNDRED and i + 1 in starts:
            return True
    return False


def _result(**fields) -> dict:
    out = {"type": None, "loom": None, "metres": None, "reason": None,
           "weaver_name": None, "intent": "unknown", "confidence": "low", "missing": []}
    out.update(fields)
    return out


def parse(transcript: str, *, loom_count: int = 8, max_metres: int = 150,
          weavers: dict[str, str] | None = None) -> dict:
    """Parse one transcript. See module docstring for the rules."""
    tokens = tokenize(transcript or "")
    if not tokens:
        return _result()
    nums = find_numbers(transcript, digit_max=_DIGIT_MAX)
    weaver = _find_weaver(tokens, DEFAULT_WEAVERS if weavers is None else weavers)
    is_question = any(t in QUESTION for t in tokens)
    is_stop_word = _has_prefix(tokens, STOP_PREFIX)
    is_negated = any(t in NO for t in tokens)
    loom, metres, clash, unplaced = _assign(tokens, nums)
    has_summary = _has_prefix(tokens, SUMMARY_PREFIX)
    has_pay = _has_prefix(tokens, PAY_PREFIX)
    has_metre_word = _has_prefix(tokens, METRE_PREFIX)
    says_self = any(t in SELF for t in tokens)
    about_self = is_question or says_self

    # 1. Owner / weaver questions. "गणेशचा हिशोब" (Ganesh's account) is his pay.
    if weaver and (has_pay or has_summary):
        return _result(intent="weaver_week_pay", weaver_name=weaver, confidence="high")
    if weaver and has_metre_word and (is_question or not nums):
        return _result(intent="weaver_week_metres", weaver_name=weaver, confidence="high")
    if any(t in LOWEST for t in tokens) and any(
            _is_loom_word(t) or t.startswith(normalize("माग")) for t in tokens):
        return _result(intent="lowest_loom_today", confidence="high")
    if is_stop_word and is_question:
        return _result(intent="stoppage_time_today", loom=loom, confidence="high")
    # A name this shed doesn't have is still someone else's name: "सचिनचे किती
    # पैसे?" asks about सचिन, not about me. The API answers "not found" (owner)
    # or "only your own account" (weaver).
    if (not weaver and (has_pay or has_summary or (has_metre_word and not nums))
            and not says_self):
        stranger = _unknown_name(tokens)
        if stranger:
            intent = "weaver_week_pay" if has_pay or has_summary else "weaver_week_metres"
            return _result(intent=intent, weaver_name=stranger, confidence="high")
    # "हिशोब" alone is the shed's day so far; "माझा हिशोब" is my own account.
    if not weaver and has_summary:
        if says_self:
            return _result(intent="my_week_pay", confidence="high")
        return _result(intent="day_summary", confidence="high")
    # No name: "माझे किती पैसे?" / "किती पैसे?" is about the speaker. The
    # API answers a weaver with his own total and asks the owner "whose?".
    if not weaver and has_pay and about_self:
        return _result(intent="my_week_pay", confidence="high")
    if not weaver and has_metre_word and about_self and not nums:
        return _result(intent="my_week_metres", confidence="high")

    # 2. Stoppage or running again. "चालू नाही" (not running) is a stop.
    reason = _find_reason(tokens)
    is_start = _has_prefix(tokens, START_PREFIX) and not is_negated
    is_stop = is_stop_word or bool(reason) or (_has_prefix(tokens, START_PREFIX) and is_negated)
    if is_start or is_stop:
        # Here a lone number with no मीटर next to it can only be the loom: "सात बंद".
        if loom is None and metres is None and not clash and len(unplaced) == 1:
            loom, unplaced = unplaced[0], []
        low = clash or bool(unplaced) or not (loom is None or 1 <= loom <= loom_count)
        kind = "start" if is_start else "stop"
        return _result(type=kind, intent=f"log_{kind}", loom=loom,
                       reason=None if is_start else reason or "other",
                       weaver_name=weaver, missing=[] if loom is not None else ["loom"],
                       confidence="low" if low else "high")

    loom_ok = loom is None or 1 <= loom <= loom_count
    low = clash or bool(unplaced) or not loom_ok

    # 3. Production entry.
    if nums:
        metres_ok = metres is None or 1 <= metres <= max_metres
        missing = [f for f, v in (("loom", loom), ("metres", metres)) if v is None]
        low = low or not metres_ok or _spoken_hundreds(tokens, nums)
        if loom is None and metres is None:
            low = True
        return _result(type="output", intent="log_output", loom=loom, metres=metres,
                       weaver_name=weaver, missing=missing,
                       confidence="low" if low else "high")

    # 4. Yes / no. Negation wins: "बरोबर नाही" means "not right".
    if is_negated:
        return _result(intent="no", confidence="high")
    if any(t in YES for t in tokens):
        return _result(intent="yes", confidence="high")

    return _result()
