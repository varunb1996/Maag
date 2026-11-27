# Maag — voice bookkeeping for small powerloom sheds

Hackathon build (Scaler × Wispr "India Runs on Voice", Round 2, theme: Livelihoods and small business).
Deadline: 30 Nov 2026, 11:59 pm IST. One submission only. Build a working prototype, not a full product.

## What Maag does (one core flow, end to end)
Weavers in Solapur powerloom sheds are paid per metre; owners keep few written accounts.
Maag lets them keep the shed's books by speaking (Marathi mixed with Hindi and English loom words).

1. Weaver holds the mic and says: "सात नंबरवर आज 42 मीटर" (loom 7, 42 metres today).
2. Maag reads it back aloud and on screen: "माग 7, 42 मीटर. बरोबर?"
3. Weaver says "हो" (yes) or taps green → saved as confirmed. "नाही" (no) → Maag asks only for the field in doubt ("किती मीटर?" / "कोणता माग?").
4. Owner holds the mic and asks: "गणेशचे या आठवड्याचे किती पैसे?" (how much do I owe Ganesh this week?)
5. Maag answers aloud: "गणेश: या आठवड्यात 268 मीटर, 670 रुपये." Computed from the database.

Also in scope if time allows, in this order: stoppage logging ("सात नंबर बंद, ताणा तुटला"), a weaver asking his own weekly total, the eval script below.
Out of scope: login, multiple sheds, 8 pm summary, dashboards beyond one simple owner table.

## Hard requirements from the organisers (do not break these)
- Public GitHub repo with `docker-compose.yml`; `docker compose up` must start the app with one command.
- The app MUST start and show its main screen with NO secret keys set. Maag uses none, so this is met by design.
- At least ~300 lines of our own code (not a template with small changes).
- A friend must be able to clone and run it from the README alone.

## Free only: no paid APIs, no keys
Maag uses no paid services and needs no API keys at all. Do not add any paid API or SDK.
| Step | How |
| --- | --- |
| Speech to text | Browser Web Speech API (`webkitSpeechRecognition`), `lang = "mr-IN"`, with a toggle for `hi-IN`. Chrome only; needs internet; works on localhost. |
| Understanding | Rule-based parser (`app/parser.py`), fully local |
| Text to speech | Browser `speechSynthesis`; pick a Marathi voice, else Hindi, else default; always show the same text on screen |

Request several alternatives (`maxAlternatives = 5`) and let the parser pick the first alternative that yields a valid entry.

## Stack and layout
- Python 3.11, FastAPI, SQLite (via `sqlite3` or SQLModel), pytest. Plain HTML + vanilla JS front end served by FastAPI (no build step).
- One container. `docker-compose.yml` maps port 8000 and mounts a volume for the SQLite file.

```
app/
  main.py          # FastAPI app, routes, serves static/
  db.py            # schema, seed data
  parser.py        # transcript -> entry/query (rule-based, the core)
  numbers.py       # Marathi + Hindi number words 0-100 -> int
  queries.py       # owner/weaver questions answered from the DB
  static/index.html, static/app.js, static/style.css
tests/
  test_numbers.py, test_parser.py, test_queries.py, test_api.py
eval/
  cases.jsonl      # transcript, expected entry, language_group
  run_eval.py      # accuracy overall and per language group
docker-compose.yml, Dockerfile, README.md
```

## Data model
- weavers(id, name, language_group)
- looms(id, number, weaver_id)
- entries(id, type [output|stop|start], loom, metres, reason, weaver_id, transcript, language, confidence, status [pending|confirmed|rejected], created_at)
- settings(piece_rate_per_metre, loom_count, max_metres_per_entry default 150)
- Seed (marked as sample data): one shed, 8 looms, 4 weavers (Ganesh, Suresh, Ramesh, Mahesh), 3 days of entries, piece rate ₹2.50/metre.

## Parser spec (`parser.py`), the most important code — write tests first
Input: a transcript string. Output: `{type, loom, metres, reason, weaver_name, intent, confidence, missing[]}`.
- Numbers: accept digits, Marathi number words (एक…शंभर), Hindi number words (एक…सौ), Devanagari digits (०-९), and English words for 1-100. Build full 1-100 lookup tables; Marathi and Hindi numbers are irregular.
- Loom vs metres: a number next to "नंबर", "माग", "loom", "मशीन" is the loom; a number next to "मीटर", "meter", "metre", "मी" is metres.
- Never guess. Missing loom or metres → null + listed in `missing`. A loom number not in 1..loom_count, or metres above the limit → `confidence: low`.
- Stoppage reasons by keyword: ताणा/warp → warp_break; बाणा/weft → weft_break; बीम → beam_change; लाईट/वीज/power → power_cut; plus mechanical, yarn_shortage, other.
- Yes/no: हो, होय, हां, हाँ, yes, बरोबर → yes; नाही, नहीं, no, चूक → no.
- Owner intents: weaver name + (पैसे|रुपये|पगार) → weaver_week_pay; weaver name + मीटर → weaver_week_metres; (कमी|सगळ्यात कमी) + माग → lowest_loom_today; (बंद|किती वेळ बंद) → stoppage_time_today.

## API
- `GET /` main screen (role picker → weaver or owner view)
- `POST /api/parse` {transcript, role, weaver_id} → parsed entry + read-back text (pending entry created)
- `POST /api/confirm` {entry_id, answer} → confirmed / asks for missing field
- `POST /api/ask` {transcript} → spoken answer text for owner/weaver questions
- `GET /api/owner/summary` → weekly metres and wages per weaver

## Front end
- Role picker with big cards (Weaver: pick name / Owner). No typing required anywhere in the main flow.
- One large hold-to-talk mic button (≥160 px). Show the live transcript, then a big confirmation card (≥28 px text) with the parsed entry, and speak the read-back.
- Big green "हो" and red "नाही" buttons as well as voice yes/no.
- If speech recognition is unavailable (e.g. Firefox), show "Use Chrome for voice" and a text box fallback so the demo never dead-ends.
- After two failed tries, show a large digits-only number pad.
- Owner view: mic for questions + a simple table of weekly metres and wages per weaver.

## Eval (`eval/run_eval.py`)
~40 transcript cases tagged by language group (Marathi, Marathi+Hindi, Marathi+English, Hindi). Report: loom-number accuracy, metres accuracy, intent accuracy, each per group, and the gap between best and worst group. Print as a table. This is the "nobody is heard worse" story in the pitch.

## Done when
- `docker compose up` on a fresh clone shows the main screen at http://localhost:8000.
- Saying (or typing) "सात नंबरवर आज 42 मीटर" then "हो" adds 42 metres to that weaver's week.
- "42 मीटर" alone makes the app ask which loom; "माग 17" in an 8-loom shed is challenged.
- Owner asking "गणेशचे या आठवड्याचे किती पैसे?" returns the correct figure (metres × piece rate).
- A weaver never hears another weaver's totals.
- `pytest` passes; `python eval/run_eval.py` prints per-group accuracy.

## How to work
- Test-driven: write tests for numbers.py and parser.py before the code.
- Small commits with clear messages. Don't add features outside this file without asking.
- README: what Maag is, one-command start, "use Chrome and allow the microphone", no keys needed, how to run tests and eval.
