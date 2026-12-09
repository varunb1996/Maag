"""Spoken and written numbers 0-100 -> int.

Handles plain digits, Devanagari digits, Marathi number words, Hindi number
words and English words, as emitted by Chrome's mr-IN / hi-IN / en speech
recognisers. Marathi and Hindi numbers are irregular, so both are full
lookup tables rather than tens + units rules.

Anything that is not clearly a whole number in 0..100 returns None. The
parser relies on this: it would rather ask than guess.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# Index i -> value i+1.
_MARATHI = """
एक दोन तीन चार पाच सहा सात आठ नऊ दहा
अकरा बारा तेरा चौदा पंधरा सोळा सतरा अठरा एकोणीस वीस
एकवीस बावीस तेवीस चोवीस पंचवीस सव्वीस सत्तावीस अठ्ठावीस एकोणतीस तीस
एकतीस बत्तीस तेहेतीस चौतीस पस्तीस छत्तीस सदतीस अडतीस एकोणचाळीस चाळीस
एक्केचाळीस बेचाळीस त्रेचाळीस चव्वेचाळीस पंचेचाळीस सेहेचाळीस सत्तेचाळीस अठ्ठेचाळीस एकोणपन्नास पन्नास
एक्कावन्न बावन्न त्रेपन्न चोपन्न पंचावन्न छप्पन्न सत्तावन्न अठ्ठावन्न एकोणसाठ साठ
एकसष्ठ बासष्ठ त्रेसष्ठ चौसष्ठ पासष्ठ सहासष्ठ सदुसष्ठ अडुसष्ठ एकोणसत्तर सत्तर
एक्काहत्तर बाहत्तर त्र्याहत्तर चौऱ्याहत्तर पंच्याहत्तर शहात्तर सत्याहत्तर अठ्ठ्याहत्तर एकोणऐंशी ऐंशी
एक्क्याऐंशी ब्याऐंशी त्र्याऐंशी चौऱ्याऐंशी पंच्याऐंशी शहाऐंशी सत्त्याऐंशी अठ्ठ्याऐंशी एकोणनव्वद नव्वद
एक्क्याण्णव ब्याण्णव त्र्याण्णव चौऱ्याण्णव पंच्याण्णव शहाण्णव सत्त्याण्णव अठ्ठ्याण्णव नव्याण्णव शंभर
""".split()

_HINDI = """
एक दो तीन चार पाँच छह सात आठ नौ दस
ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस
इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस
इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस चालीस
इकतालीस बयालीस तैंतालीस चौवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास पचास
इक्यावन बावन तिरेपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ
इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर
इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उन्यासी अस्सी
इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे
इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे सौ
""".split()

# Other spellings seen in speech-recognition output. Differences that
# normalisation already absorbs (chandrabindu, nukta, ZWJ) are not listed.
_VARIANTS = {
    "शून्य": 0,
    # Marathi
    "तेहतीस": 33, "एकेचाळीस": 41, "चौवेचाळीस": 44, "एक्कावन": 51, "त्रेपन": 53,
    "चोपन": 54, "पंचावन": 55, "अठ्ठावन": 58,
    # Hindi (बावन, छप्पन, सत्तावन are already Hindi canonical forms)
    "पैतालीस": 45, "पैतीस": 35, "तैतीस": 33,   # the dot (anusvara) dropped
    "छः": 6, "छे": 6, "छै": 6, "पन्द्रह": 15, "अट्ठारह": 18, "इकत्तीस": 31,
    "तेतीस": 33, "उनचालीस": 39, "चवालीस": 44, "छयालीस": 46, "इकावन": 51,
    "तिरपन": 53, "चौसठ": 64, "सरसठ": 67, "पिचहत्तर": 75, "अठत्तर": 78,
    "उनासी": 79, "उन्नासी": 79, "इक्यानबे": 91, "बानबे": 92, "तिरानबे": 93,
    "चौरानबे": 94, "पंचानवे": 95, "छियानबे": 96, "सत्तानबे": 97,
    "अट्ठानबे": 98, "निन्यानबे": 99,
}

_EN_UNITS = (
    "zero one two three four five six seven eight nine ten eleven twelve "
    "thirteen fourteen fifteen sixteen seventeen eighteen nineteen"
).split()
_EN_TENS = {w: (i + 2) * 10 for i, w in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split())}

# English number words as Chrome's mr-IN / hi-IN recognisers write them,
# in Devanagari ("four" -> "फोर"). value -> spellings seen.
_EN_DEVA_UNITS = {
    1: "वन", 2: "टू", 3: "थ्री", 4: "फोर", 5: "फाइव फाईव", 6: "सिक्स", 7: "सेव्हन सेवन",
    8: "एट", 9: "नाइन नाईन", 10: "टेन", 11: "इलेव्हन इलेवन", 12: "ट्वेल्व ट्वेल्व्ह",
    13: "थर्टीन", 14: "फोर्टीन", 15: "फिफ्टीन", 16: "सिक्स्टीन", 17: "सेव्हनटीन सेवनटीन",
    18: "एटीन", 19: "नाइनटीन नाईनटीन",
}
_EN_DEVA_TENS = {
    20: "ट्वेंटी ट्वेन्टी", 30: "थर्टी", 40: "फोर्टी", 50: "फिफ्टी", 60: "सिक्स्टी",
    70: "सेव्हन्टी सेवंटी सेवन्टी", 80: "एटी एट्टी", 90: "नाइन्टी नाइंटी नाईन्टी",
}

_HUNDRED_WORDS = {"hundred", "सौ", "शंभर", "हंड्रेड"}
_ONE_WORDS = {"one", "एक", "वन"}

# Marathi case endings glued onto a number ("सातवर" = on seven).
# Longest first so "च्या" wins over "च".
_MARATHI_SUFFIXES = sorted(
    ["मध्ये", "च्या", "वर", "ला", "चा", "ची", "चे", "ने", "नं", "ही", "त", "च"],
    key=len, reverse=True,
)

_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_ZERO_WIDTH = dict.fromkeys(map(ord, "‌‍"))  # ZWNJ, ZWJ
_NUKTA = "़"
_CHANDRABINDU, _ANUSVARA = "ँ", "ं"
# A nasal written as a half letter before another consonant (नम्बर, बन्द, सम्पला)
# is the same sound as the dot (नंबर, बंद, संपला); recognisers use either.
_HALF_NASAL = re.compile("[ङञणनम]्(?=[क-ह])")


def normalize(text: str) -> str:
    """Fold the spelling differences STT output varies on.

    Lowercases, converts Devanagari digits to ASCII, drops nukta and
    zero-width joiners, treats chandrabindu as anusvara, and writes a
    half-letter nasal before a consonant as anusvara.
    """
    text = unicodedata.normalize("NFD", text.lower())
    text = text.translate(_ZERO_WIDTH).replace(_NUKTA, "").replace(_CHANDRABINDU, _ANUSVARA)
    text = _HALF_NASAL.sub(_ANUSVARA, unicodedata.normalize("NFC", text))
    return text.translate(_DEVANAGARI_DIGITS)


def _spellings(table: dict[int, str]) -> list[tuple[str, int]]:
    return [(w, v) for v, words in table.items() for w in words.split()]


def _build_words() -> dict[str, int]:
    pairs = [(w, i) for i, w in enumerate(_EN_UNITS)]
    pairs += list(_EN_TENS.items()) + [("hundred", 100)]
    pairs += _spellings(_EN_DEVA_UNITS) + _spellings(_EN_DEVA_TENS) + [("हंड्रेड", 100)]
    pairs += [(w, i) for i, w in enumerate(_MARATHI, start=1)]
    pairs += [(w, i) for i, w in enumerate(_HINDI, start=1)]
    pairs += list(_VARIANTS.items())
    words: dict[str, int] = {}
    for word, value in pairs:
        key = normalize(word)
        if words.get(key, value) != value:
            raise ValueError(f"{word!r} maps to both {words[key]} and {value}")
        words[key] = value
    return words


WORDS = _build_words()
assert len(_MARATHI) == 100 and len(_HINDI) == 100

# English tens and units (Latin or Devanagari) that combine: "forty two", "फोर्टी टू".
_COMPOUND_TENS = {normalize(w): v for w, v in [*_EN_TENS.items(), *_spellings(_EN_DEVA_TENS)]}
_COMPOUND_UNITS = {normalize(w): v for w, v in
                   [*((w, i) for i, w in enumerate(_EN_UNITS[1:10], start=1)),
                    *((w, v) for w, v in _spellings(_EN_DEVA_UNITS) if v <= 9)]}
_HUNDRED_WORDS = {normalize(w) for w in _HUNDRED_WORDS}
_ONE_WORDS = {normalize(w) for w in _ONE_WORDS}


@dataclass(frozen=True)
class NumberMatch:
    value: int
    start: int  # index of first token
    end: int    # index of last token (inclusive)


# Separators: whitespace and punctuation, but a "." only when it is not
# inside a number (so "42.5" stays one token and is rejected, not split).
_SEPARATORS = re.compile(r"[\s,;:!?।॥\"'()\[\]{}]+|(?<![0-9])\.|\.(?![0-9])")
_DIGIT_RUN = re.compile(r"[0-9]+(?:\.[0-9]+)?|[^0-9]+")
_LATIN_HYPHEN = re.compile(r"(?<=[a-z])-(?=[a-z])")


def tokenize(text: str) -> list[str]:
    """Split a transcript into normalised tokens.

    Digits are split off glued words ("42मीटर" -> "42", "मीटर") and English
    hyphenated compounds are split ("forty-two" -> "forty", "two").
    """
    tokens: list[str] = []
    for chunk in _SEPARATORS.split(normalize(text)):
        for piece in _DIGIT_RUN.findall(chunk):
            tokens.extend(p for p in _LATIN_HYPHEN.split(piece) if p)
    return tokens


def _token_value(token: str, digit_max: int = 100) -> int | None:
    if token.isascii() and token.isdigit():
        n = int(token)
        return n if n <= digit_max else None
    if token in WORDS:
        return WORDS[token]
    for suffix in _MARATHI_SUFFIXES:
        if token.endswith(suffix) and token[: -len(suffix)] in WORDS:
            return WORDS[token[: -len(suffix)]]
    return None


def _match_at(tokens: list[str], i: int, digit_max: int = 100) -> NumberMatch | None:
    """Longest number starting at tokens[i], or None."""
    tok = tokens[i]
    nxt = tokens[i + 1] if i + 1 < len(tokens) else None
    if tok in _ONE_WORDS and nxt in _HUNDRED_WORDS:           # "one hundred", "एक सौ"
        return NumberMatch(100, i, i + 1)
    if tok in _COMPOUND_TENS and nxt in _COMPOUND_UNITS:      # "forty two", "फोर्टी टू"
        return NumberMatch(_COMPOUND_TENS[tok] + _COMPOUND_UNITS[nxt], i, i + 1)
    value = _token_value(tok, digit_max)
    return None if value is None else NumberMatch(value, i, i)


def find_numbers(text: str, digit_max: int = 100) -> list[NumberMatch]:
    """All numbers in a transcript, with the token span each one covers.

    Token indices refer to tokenize(text). Words only go up to 100;
    `digit_max` lets digit input go higher so the parser can see (and
    challenge) values like "160 मीटर" instead of dropping them.
    """
    tokens = tokenize(text)
    matches: list[NumberMatch] = []
    i = 0
    while i < len(tokens):
        m = _match_at(tokens, i, digit_max)
        if m:
            matches.append(m)
            i = m.end + 1
        else:
            i += 1
    return matches


# --- int -> Marathi words (for speech) ----------------------------------

_MARATHI_HUNDREDS = "एकशे दोनशे तीनशे चारशे पाचशे सहाशे सातशे आठशे नऊशे".split()


def to_marathi_words(n: int) -> str:
    """Spell a whole number in Marathi, Indian grouping (हजार, लाख, कोटी).

    268 -> "दोनशे अडुसष्ठ", 1129 -> "एक हजार एकशे एकोणतीस".
    """
    if n < 0:
        raise ValueError("negative numbers are not spoken")
    if n == 0:
        return "शून्य"
    if n <= 100:
        return _MARATHI[n - 1]
    parts = []
    for size, name in ((10**7, "कोटी"), (10**5, "लाख"), (1000, "हजार")):
        if n >= size:
            parts.append(f"{to_marathi_words(n // size)} {name}")
            n %= size
    if n >= 100:
        parts.append(_MARATHI_HUNDREDS[n // 100 - 1])
        n %= 100
    if n:
        parts.append(_MARATHI[n - 1])
    return " ".join(parts)


def to_hindi_words(n: int) -> str:
    """Spell a whole number in Hindi, Indian grouping (हज़ार, लाख, करोड़).

    268 -> "दो सौ अड़सठ", 1187 -> "एक हज़ार एक सौ सत्तासी".
    """
    if n < 0:
        raise ValueError("negative numbers are not spoken")
    if n == 0:
        return "शून्य"
    if n <= 100:
        return _HINDI[n - 1]
    parts = []
    for size, name in ((10**7, "करोड़"), (10**5, "लाख"), (1000, "हज़ार")):
        if n >= size:
            parts.append(f"{to_hindi_words(n // size)} {name}")
            n %= size
    if n >= 100:
        parts.append(f"{_HINDI[n // 100 - 1]} सौ")
        n %= 100
    if n:
        parts.append(_HINDI[n - 1])
    return " ".join(parts)


_WORDS_BY_LANG = {"mr": to_marathi_words, "hi": to_hindi_words}
_RUPEES_WITH_PAISE = re.compile(r"(\d+)\.(\d{2}) रुपये")
_WHOLE_NUMBER = re.compile(r"\d+")


def spoken_text(text: str, lang: str = "mr") -> str:
    """Screen text -> text for speech: every number becomes words in `lang`.

    Voices read digits in their own language ("42" -> "forty-two"), so the
    number is spelled out in the voice's language: बेचाळीस for Marathi,
    बयालीस for Hindi. "662.50 रुपये" becomes "... रुपये पन्नास पैसे".
    """
    words = _WORDS_BY_LANG[lang]

    def rupees(m: re.Match) -> str:
        said = f"{words(int(m.group(1)))} रुपये"
        paise = int(m.group(2))
        return f"{said} {words(paise)} पैसे" if paise else said

    text = _RUPEES_WITH_PAISE.sub(rupees, text)
    return _WHOLE_NUMBER.sub(lambda m: words(int(m.group())), text)


def spoken_marathi(text: str) -> str:
    return spoken_text(text, "mr")


def to_int(text: str) -> int | None:
    """The number `text` says, if the whole of `text` is one number in 0..100."""
    tokens = tokenize(text)
    if not tokens:
        return None
    m = _match_at(tokens, 0)
    return m.value if m and m.end == len(tokens) - 1 else None
