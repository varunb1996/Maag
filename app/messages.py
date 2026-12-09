"""Everything Maag says, in Marathi and Hindi.

The screen text uses the language the user picked (बोली); the spoken text
uses the language of the voice that will read it. Keeping both languages
in one table means a Hindi voice never has to read a Marathi sentence
(which sounds like a mix of the two).

Numbers stay as digits here; numbers.spoken_text() turns them into words
in the voice's language.
"""

from __future__ import annotations

LANGS = ("mr", "hi")

MESSAGES = {
    "mr": {
        # read-back and confirmation
        "confirm_output": "माग {loom}, {metres} मीटर.",
        "confirm_stop": "माग {loom} बंद.",
        "confirm_stop_reason": "माग {loom} बंद, {reason}.",
        "confirm_start": "माग {loom} चालू झाला.",
        "is_it_right": "बरोबर?",
        "saved": "जतन केले:",
        "ask_loom": "कोणता माग?",
        "ask_metres": "माग {loom}. किती मीटर?",
        "metres_prefix": "{metres} मीटर.",
        "loom_out_of_range": "माग {loom}? शेडमध्ये फक्त {count} माग आहेत. कोणता माग?",
        "metres_impossible": "माग {loom}: {metres} मीटर शक्य नाही. किती मीटर?",
        "cancelled": "रद्द केले.",
        "not_understood": "समजले नाही. पुन्हा सांगा.",
        # answers
        "week_metres": "{name}: या आठवड्यात {metres} मीटर.",
        "week_pay": "{name}: या आठवड्यात {metres} मीटर, {rupees} रुपये.",
        "my_week_metres": "{name}, या आठवड्यात तुमचे {metres} मीटर.",
        "my_week_pay": "{name}, या आठवड्यात तुमचे {metres} मीटर, {rupees} रुपये.",
        "lowest_loom": "आज सगळ्यात कमी: माग {loom}, {metres} मीटर.",
        "no_entries_today": "आज अजून कोणतीही नोंद नाही.",
        "loom_stopped_for": "माग {loom} आज {duration} बंद होता.",
        "loom_not_stopped": "माग {loom} आज बंद झाला नाही.",
        "shed_stopped_for": "आज माग एकूण {duration} बंद होते.",
        "no_stoppage": "आज कोणताही माग बंद झाला नाही.",
        "not_allowed": "तुम्ही फक्त तुमचा स्वतःचा हिशोब ऐकू शकता.",
        "owner_only": "हा प्रश्न फक्त मालकासाठी आहे.",
        "unknown_weaver": "हा विणकर सापडला नाही.",
        "need_weaver": "कोणाचे? विणकराचे नाव सांगा.",
        "question_not_understood": "मला प्रश्न समजला नाही. पुन्हा सांगा.",
        "payslip": "{name}: {period}, {metres} मीटर, {rupees} रुपये.",
        # the 8 pm summary
        "summary_head": "{date}चा हिशोब.",
        "summary_head_today": "आजचा हिशोब, आतापर्यंत.",
        "summary_total": "एकूण {metres} मीटर, {rupees} रुपये.",
        "summary_weavers": "{list} मीटर.",
        "summary_lowest": "सगळ्यात कमी माग {loom}: {metres} मीटर.",
        "summary_stops": "माग एकूण {duration} बंद: {reasons}.",
        "summary_no_stops": "एकही माग बंद झाला नाही.",
        "summary_pending_one": "1 नोंद अजून बाकी आहे.",
        "summary_pending_many": "{count} नोंदी अजून बाकी आहेत.",
        "summary_empty": "या दिवशी एकही नोंद नाही.",
        "summary_empty_today": "आज अजून एकही नोंद नाही.",
        "reason_other": "इतर",
    },
    "hi": {
        "confirm_output": "मशीन {loom}, {metres} मीटर.",
        "confirm_stop": "मशीन {loom} बंद.",
        "confirm_stop_reason": "मशीन {loom} बंद, {reason}.",
        "confirm_start": "मशीन {loom} चालू हो गई.",
        "is_it_right": "सही है?",
        "saved": "दर्ज किया:",
        "ask_loom": "कौन सी मशीन?",
        "ask_metres": "मशीन {loom}. कितने मीटर?",
        "metres_prefix": "{metres} मीटर.",
        "loom_out_of_range": "मशीन {loom}? शेड में सिर्फ़ {count} मशीनें हैं. कौन सी मशीन?",
        "metres_impossible": "मशीन {loom}: {metres} मीटर मुमकिन नहीं. कितने मीटर?",
        "cancelled": "रद्द किया.",
        "not_understood": "समझ नहीं आया. फिर से बोलिए.",
        "week_metres": "{name}: इस हफ़्ते {metres} मीटर.",
        "week_pay": "{name}: इस हफ़्ते {metres} मीटर, {rupees} रुपये.",
        "my_week_metres": "{name}, इस हफ़्ते आपके {metres} मीटर.",
        "my_week_pay": "{name}, इस हफ़्ते आपके {metres} मीटर, {rupees} रुपये.",
        "lowest_loom": "आज सबसे कम: मशीन {loom}, {metres} मीटर.",
        "no_entries_today": "आज अभी तक कोई एंट्री नहीं हुई.",
        "loom_stopped_for": "मशीन {loom} आज {duration} बंद रही.",
        "loom_not_stopped": "मशीन {loom} आज बंद नहीं हुई.",
        "shed_stopped_for": "आज मशीनें कुल {duration} बंद रहीं.",
        "no_stoppage": "आज कोई मशीन बंद नहीं हुई.",
        "not_allowed": "आप सिर्फ़ अपना हिसाब सुन सकते हैं.",
        "owner_only": "यह सवाल सिर्फ़ मालिक के लिए है.",
        "unknown_weaver": "यह बुनकर नहीं मिला.",
        "need_weaver": "किसका? बुनकर का नाम बताइए.",
        "question_not_understood": "सवाल समझ नहीं आया. फिर से बोलिए.",
        "payslip": "{name}: {period}, {metres} मीटर, {rupees} रुपये.",
        "summary_head": "{date} का हिसाब.",
        "summary_head_today": "आज का हिसाब, अब तक.",
        "summary_total": "कुल {metres} मीटर, {rupees} रुपये.",
        "summary_weavers": "{list} मीटर.",
        "summary_lowest": "सबसे कम मशीन {loom}: {metres} मीटर.",
        "summary_stops": "मशीनें कुल {duration} बंद रहीं: {reasons}.",
        "summary_no_stops": "कोई मशीन बंद नहीं हुई.",
        "summary_pending_one": "1 एंट्री अभी बाकी है.",
        "summary_pending_many": "{count} एंट्री अभी बाकी हैं.",
        "summary_empty": "इस दिन कोई एंट्री नहीं हुई.",
        "summary_empty_today": "आज अभी तक कोई एंट्री नहीं हुई.",
        "reason_other": "अन्य",
    },
}

MONTHS = {
    "mr": "जानेवारी फेब्रुवारी मार्च एप्रिल मे जून जुलै ऑगस्ट सप्टेंबर ऑक्टोबर नोव्हेंबर डिसेंबर".split(),
    "hi": "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split(),
}
_TO = {"mr": "ते", "hi": "से"}


def period_text(start, end, lang: str) -> str:
    """"7 ते 9 डिसेंबर", "30 नोव्हेंबर ते 6 डिसेंबर", or "9 डिसेंबर" (Hindi: "से")."""
    months = MONTHS.get(lang, MONTHS["mr"])
    to = _TO.get(lang, _TO["mr"])
    if start == end:
        return f"{start.day} {months[start.month - 1]}"
    if (start.year, start.month) == (end.year, end.month):
        return f"{start.day} {to} {end.day} {months[end.month - 1]}"
    return f"{start.day} {months[start.month - 1]} {to} {end.day} {months[end.month - 1]}"

REASONS = {
    "mr": {"warp_break": "ताणा तुटला", "weft_break": "बाणा तुटला", "beam_change": "बीम बदल",
           "power_cut": "लाईट गेली", "mechanical": "मशीन बिघाड", "yarn_shortage": "धागा संपला",
           "other": None},
    "hi": {"warp_break": "ताना टूटा", "weft_break": "बाना टूटा", "beam_change": "बीम बदलना",
           "power_cut": "बिजली गई", "mechanical": "मशीन खराब", "yarn_shortage": "धागा खत्म",
           "other": None},
}


def t(lang: str, key: str, **values) -> str:
    """One message in `lang` (Marathi if the language is unknown)."""
    return MESSAGES.get(lang, MESSAGES["mr"])[key].format(**values)


def reason_text(lang: str, reason: str | None) -> str | None:
    return REASONS.get(lang, REASONS["mr"]).get(reason or "other")


def duration(minutes: int, lang: str) -> str:
    """65 -> "1 तास 5 मिनिटे" (mr) / "1 घंटा 5 मिनट" (hi)."""
    hours, mins = divmod(minutes, 60)
    if lang == "hi":
        hour_word, min_one, min_many = ("घंटा" if hours == 1 else "घंटे"), "मिनट", "मिनट"
    else:
        hour_word, min_one, min_many = "तास", "मिनिट", "मिनिटे"
    parts = []
    if hours:
        parts.append(f"{hours} {hour_word}")
    if mins or not hours:
        parts.append(f"{mins} {min_one if mins == 1 else min_many}")
    return " ".join(parts)
