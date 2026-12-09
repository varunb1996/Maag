"""Tests for app/numbers.py: spoken/written numbers 0-100 -> int.

Speech recognition for mr-IN / hi-IN returns a mix of plain digits,
Devanagari digits, Marathi words, Hindi words and English words. Every one
of these must map to the same integer, and anything that is not a number
must map to None (the parser never guesses).
"""

import pytest

from app.numbers import (find_numbers, spoken_marathi, spoken_text, to_hindi_words, to_int,
                         to_marathi_words)

# Canonical spellings, index i -> value i+1. Kept independent of the
# implementation's tables on purpose: if a word is wrong in either place,
# a test fails.
MARATHI_1_100 = [
    "एक", "दोन", "तीन", "चार", "पाच", "सहा", "सात", "आठ", "नऊ", "दहा",
    "अकरा", "बारा", "तेरा", "चौदा", "पंधरा", "सोळा", "सतरा", "अठरा", "एकोणीस", "वीस",
    "एकवीस", "बावीस", "तेवीस", "चोवीस", "पंचवीस", "सव्वीस", "सत्तावीस", "अठ्ठावीस", "एकोणतीस", "तीस",
    "एकतीस", "बत्तीस", "तेहेतीस", "चौतीस", "पस्तीस", "छत्तीस", "सदतीस", "अडतीस", "एकोणचाळीस", "चाळीस",
    "एक्केचाळीस", "बेचाळीस", "त्रेचाळीस", "चव्वेचाळीस", "पंचेचाळीस", "सेहेचाळीस", "सत्तेचाळीस", "अठ्ठेचाळीस", "एकोणपन्नास", "पन्नास",
    "एक्कावन्न", "बावन्न", "त्रेपन्न", "चोपन्न", "पंचावन्न", "छप्पन्न", "सत्तावन्न", "अठ्ठावन्न", "एकोणसाठ", "साठ",
    "एकसष्ठ", "बासष्ठ", "त्रेसष्ठ", "चौसष्ठ", "पासष्ठ", "सहासष्ठ", "सदुसष्ठ", "अडुसष्ठ", "एकोणसत्तर", "सत्तर",
    "एक्काहत्तर", "बाहत्तर", "त्र्याहत्तर", "चौऱ्याहत्तर", "पंच्याहत्तर", "शहात्तर", "सत्याहत्तर", "अठ्ठ्याहत्तर", "एकोणऐंशी", "ऐंशी",
    "एक्क्याऐंशी", "ब्याऐंशी", "त्र्याऐंशी", "चौऱ्याऐंशी", "पंच्याऐंशी", "शहाऐंशी", "सत्त्याऐंशी", "अठ्ठ्याऐंशी", "एकोणनव्वद", "नव्वद",
    "एक्क्याण्णव", "ब्याण्णव", "त्र्याण्णव", "चौऱ्याण्णव", "पंच्याण्णव", "शहाण्णव", "सत्त्याण्णव", "अठ्ठ्याण्णव", "नव्याण्णव", "शंभर",
]

HINDI_1_100 = [
    "एक", "दो", "तीन", "चार", "पाँच", "छह", "सात", "आठ", "नौ", "दस",
    "ग्यारह", "बारह", "तेरह", "चौदह", "पंद्रह", "सोलह", "सत्रह", "अठारह", "उन्नीस", "बीस",
    "इक्कीस", "बाईस", "तेईस", "चौबीस", "पच्चीस", "छब्बीस", "सत्ताईस", "अट्ठाईस", "उनतीस", "तीस",
    "इकतीस", "बत्तीस", "तैंतीस", "चौंतीस", "पैंतीस", "छत्तीस", "सैंतीस", "अड़तीस", "उनतालीस", "चालीस",
    "इकतालीस", "बयालीस", "तैंतालीस", "चौवालीस", "पैंतालीस", "छियालीस", "सैंतालीस", "अड़तालीस", "उनचास", "पचास",
    "इक्यावन", "बावन", "तिरेपन", "चौवन", "पचपन", "छप्पन", "सत्तावन", "अट्ठावन", "उनसठ", "साठ",
    "इकसठ", "बासठ", "तिरसठ", "चौंसठ", "पैंसठ", "छियासठ", "सड़सठ", "अड़सठ", "उनहत्तर", "सत्तर",
    "इकहत्तर", "बहत्तर", "तिहत्तर", "चौहत्तर", "पचहत्तर", "छिहत्तर", "सतहत्तर", "अठहत्तर", "उन्यासी", "अस्सी",
    "इक्यासी", "बयासी", "तिरासी", "चौरासी", "पचासी", "छियासी", "सत्तासी", "अट्ठासी", "नवासी", "नब्बे",
    "इक्यानवे", "बानवे", "तिरानवे", "चौरानवे", "पचानवे", "छियानवे", "सत्तानवे", "अट्ठानवे", "निन्यानवे", "सौ",
]

ENGLISH_UNITS = [
    "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
    "eighteen", "nineteen",
]
ENGLISH_TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def english_1_100():
    """Yield (spelling, value) for 1..100, in the forms STT produces."""
    for i, w in enumerate(ENGLISH_UNITS, start=1):
        yield w, i
    for t, tens in enumerate(ENGLISH_TENS, start=2):
        yield tens, t * 10
        for u in range(1, 10):
            yield f"{tens}-{ENGLISH_UNITS[u - 1]}", t * 10 + u
    yield "hundred", 100


DEVANAGARI_DIGITS = "०१२३४५६७८९"


def to_devanagari(n: int) -> str:
    return "".join(DEVANAGARI_DIGITS[int(d)] for d in str(n))


# --- sanity checks on the test data itself ------------------------------

def test_word_lists_are_complete_and_unique():
    assert len(MARATHI_1_100) == 100 and len(set(MARATHI_1_100)) == 100
    assert len(HINDI_1_100) == 100 and len(set(HINDI_1_100)) == 100
    assert sorted(v for _, v in english_1_100()) == list(range(1, 101))


# --- to_int: single tokens ----------------------------------------------

@pytest.mark.parametrize("value,word", list(enumerate(MARATHI_1_100, start=1)))
def test_marathi_words_1_to_100(value, word):
    assert to_int(word) == value


@pytest.mark.parametrize("value,word", list(enumerate(HINDI_1_100, start=1)))
def test_hindi_words_1_to_100(value, word):
    assert to_int(word) == value


@pytest.mark.parametrize("word,value", list(english_1_100()))
def test_english_words_1_to_100(word, value):
    assert to_int(word) == value


@pytest.mark.parametrize("value", range(0, 101))
def test_plain_digits_0_to_100(value):
    assert to_int(str(value)) == value


@pytest.mark.parametrize("value", range(0, 101))
def test_devanagari_digits_0_to_100(value):
    assert to_int(to_devanagari(value)) == value


@pytest.mark.parametrize("word", ["शून्य", "zero", "0", "०"])
def test_zero(word):
    assert to_int(word) == 0


@pytest.mark.parametrize(
    "word,value",
    [
        ("Forty-Two", 42),   # case-insensitive
        ("forty two", 42),   # space instead of hyphen
        ("one hundred", 100),
        ("FIVE", 5),
    ],
)
def test_english_case_and_spacing(word, value):
    assert to_int(word) == value


# Spelling variants that Chrome's mr-IN / hi-IN recognisers actually emit.
@pytest.mark.parametrize(
    "word,value",
    [
        ("पांच", 5),          # anusvara instead of chandrabindu
        ("छः", 6),
        ("छे", 6),
        ("पन्द्रह", 15),
        ("अड़तीस", 38),        # nukta as a separate combining mark
        ("अड़तीस", 38),
        ("अडतीस", 38),         # nukta dropped
        ("चौर्‍याहत्तर", 74),  # र + virama + ZWJ instead of ऱ
        ("तेहतीस", 33),
        ("एकेचाळीस", 41),
        ("चौवेचाळीस", 44),
        ("एक्कावन", 51),
        ("बावन", 52),
        ("छप्पन", 56),
        ("चवालीस", 44),
        ("चौसठ", 64),
        ("एक सौ", 100),
    ],
)
def test_spelling_variants(word, value):
    assert to_int(word) == value


# Marathi glues case endings onto the number: "सातवर" = "on seven".
@pytest.mark.parametrize(
    "word,value",
    [
        ("सातवर", 7),
        ("सातला", 7),
        ("बेचाळीसचे", 42),
        ("दहामध्ये", 10),
        ("सातच", 7),
    ],
)
def test_marathi_suffixes(word, value):
    assert to_int(word) == value


@pytest.mark.parametrize(
    "word",
    [
        "", "  ", "मीटर", "नंबर", "माग", "loom", "meter", "हो", "नाही",
        "साठी",        # "for" in Marathi, must not become 60
        "आठवड्याचे",   # "of the week", must not become 8
        "42.5",       # decimals are not whole metres; never guess
        "101", "१०१", "-3", "4a", "a hundred and one",
    ],
)
def test_non_numbers_and_out_of_range_return_none(word):
    assert to_int(word) is None


@pytest.mark.parametrize("word,value", [
    ("पैतालीस", 45),        # anusvara dropped
    ("पन्द्रह", 15),         # half-nasal instead of anusvara
    ("छप्पन्न", 56),
    ("पंचावन", 55),
])
def test_nasal_spellings(word, value):
    assert to_int(word) == value


def test_half_nasal_and_anusvara_normalise_the_same():
    from app.numbers import normalize
    assert normalize("नम्बर") == normalize("नंबर")
    assert normalize("बन्द") == normalize("बंद")
    assert normalize("सम्पला") == normalize("संपला")


def test_whitespace_is_trimmed():
    assert to_int("  बेचाळीस ") == 42


# --- find_numbers: numbers inside a sentence ----------------------------

def values(text):
    return [m.value for m in find_numbers(text)]


@pytest.mark.parametrize(
    "text,expected",
    [
        ("सात नंबरवर आज 42 मीटर", [7, 42]),
        ("सात नंबरवर आज बेचाळीस मीटर", [7, 42]),
        ("माग ७, ४२ मीटर", [7, 42]),
        ("loom seven forty-two meter", [7, 42]),
        ("loom seven forty two meter", [7, 42]),
        ("मशीन नंबर तीन पर पैंतालीस मीटर", [3, 45]),
        ("42मीटर", [42]),
        ("७वर ४२", [7, 42]),
        ("गणेशचे या आठवड्याचे किती पैसे?", []),
        ("", []),
    ],
)
def test_find_numbers_values(text, expected):
    assert values(text) == expected


# --- English numbers written in Devanagari --------------------------------
# Chrome's mr-IN / hi-IN recognisers write a spoken English "four" as "फोर".

@pytest.mark.parametrize("word,value", [
    ("वन", 1), ("टू", 2), ("थ्री", 3), ("फोर", 4), ("फाइव", 5), ("फाईव", 5), ("सिक्स", 6),
    ("सेव्हन", 7), ("सेवन", 7), ("एट", 8), ("नाइन", 9), ("नाईन", 9), ("टेन", 10),
    ("इलेव्हन", 11), ("ट्वेल्व", 12), ("थर्टीन", 13), ("फिफ्टीन", 15), ("एटीन", 18),
    ("ट्वेंटी", 20), ("थर्टी", 30), ("फोर्टी", 40), ("फिफ्टी", 50), ("सिक्स्टी", 60),
    ("सेव्हन्टी", 70), ("एटी", 80), ("नाइन्टी", 90), ("हंड्रेड", 100),
])
def test_english_numbers_in_devanagari(word, value):
    assert to_int(word) == value


@pytest.mark.parametrize("text,value", [
    ("फोर्टी टू", 42), ("थर्टी फाइव", 35), ("फिफ्टी एट", 58), ("वन हंड्रेड", 100),
])
def test_devanagari_english_compounds(text, value):
    assert to_int(text) == value


def test_devanagari_english_in_a_sentence():
    assert values("सेव्हन नंबरवर फोर्टी टू मीटर") == [7, 42]


# --- int -> Marathi words, for read-back and answers ----------------------

@pytest.mark.parametrize("value,word", list(enumerate(MARATHI_1_100, start=1)))
def test_marathi_words_round_trip_1_to_100(value, word):
    assert to_marathi_words(value) == word


@pytest.mark.parametrize("value,words", [
    (0, "शून्य"),
    (101, "एकशे एक"),
    (150, "एकशे पन्नास"),
    (200, "दोनशे"),
    (268, "दोनशे अडुसष्ठ"),
    (670, "सहाशे सत्तर"),
    (977, "नऊशे सत्याहत्तर"),
    (1000, "एक हजार"),
    (1129, "एक हजार एकशे एकोणतीस"),
    (2822, "दोन हजार आठशे बावीस"),
    (45000, "पंचेचाळीस हजार"),
    (100000, "एक लाख"),
    (250075, "दोन लाख पन्नास हजार पंच्याहत्तर"),
])
def test_marathi_words_above_100(value, words):
    assert to_marathi_words(value) == words


@pytest.mark.parametrize("text,spoken", [
    ("माग 7, 42 मीटर. बरोबर?", "माग सात, बेचाळीस मीटर. बरोबर?"),
    ("गणेश: या आठवड्यात 268 मीटर, 670 रुपये.",
     "गणेश: या आठवड्यात दोनशे अडुसष्ठ मीटर, सहाशे सत्तर रुपये."),
    ("रमेश: या आठवड्यात 265 मीटर, 662.50 रुपये.",
     "रमेश: या आठवड्यात दोनशे पासष्ठ मीटर, सहाशे बासष्ठ रुपये पन्नास पैसे."),
    ("775.00 रुपये", "सातशे पंच्याहत्तर रुपये"),
    ("आज माग एकूण 1 तास 5 मिनिटे बंद होते.", "आज माग एकूण एक तास पाच मिनिटे बंद होते."),
    ("माग 17? शेडमध्ये फक्त 8 माग आहेत.", "माग सतरा? शेडमध्ये फक्त आठ माग आहेत."),
    ("माग ७", "माग सात"),
    ("समजले नाही. पुन्हा सांगा.", "समजले नाही. पुन्हा सांगा."),
])
def test_spoken_marathi_replaces_digits_with_words(text, spoken):
    assert spoken_marathi(text) == spoken


# --- int -> Hindi words, so a Hindi voice says बयालीस, not बेचाळीस --------

@pytest.mark.parametrize("value,word", list(enumerate(HINDI_1_100, start=1)))
def test_hindi_words_round_trip_1_to_100(value, word):
    assert to_hindi_words(value) == word


@pytest.mark.parametrize("value,words", [
    (0, "शून्य"),
    (101, "एक सौ एक"),
    (150, "एक सौ पचास"),
    (200, "दो सौ"),
    (268, "दो सौ अड़सठ"),
    (670, "छह सौ सत्तर"),
    (1000, "एक हज़ार"),
    (1187, "एक हज़ार एक सौ सत्तासी"),
    (100000, "एक लाख"),
    (250075, "दो लाख पचास हज़ार पचहत्तर"),
])
def test_hindi_words_above_100(value, words):
    assert to_hindi_words(value) == words


@pytest.mark.parametrize("text,spoken", [
    ("मशीन 7, 42 मीटर. सही है?", "मशीन सात, बयालीस मीटर. सही है?"),
    ("गणेश: इस हफ़्ते 268 मीटर, 670 रुपये.", "गणेश: इस हफ़्ते दो सौ अड़सठ मीटर, छह सौ सत्तर रुपये."),
    ("1187.50 रुपये", "एक हज़ार एक सौ सत्तासी रुपये पचास पैसे"),
    ("1 घंटा 5 मिनट", "एक घंटा पाँच मिनट"),
])
def test_spoken_hindi(text, spoken):
    assert spoken_text(text, "hi") == spoken


def test_spoken_text_marathi_matches_spoken_marathi():
    text = "गणेश: या आठवड्यात 268 मीटर, 662.50 रुपये."
    assert spoken_text(text, "mr") == spoken_marathi(text)


def test_find_numbers_digit_max_allows_larger_digit_input():
    assert values("160 मीटर") == []
    assert [m.value for m in find_numbers("160 मीटर", digit_max=10_000)] == [160]
    assert [m.value for m in find_numbers("१६० मीटर", digit_max=10_000)] == [160]


def test_find_numbers_reports_token_positions():
    # Parser needs to know which word each number sits next to.
    matches = find_numbers("सात नंबरवर आज forty two मीटर")
    assert [(m.value, m.start, m.end) for m in matches] == [(7, 0, 0), (42, 3, 4)]
