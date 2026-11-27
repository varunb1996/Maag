# Maag (माग): voice bookkeeping for small powerloom sheds

In Solapur's powerloom sheds, weavers are paid per metre, and owners keep few
written accounts. Maag lets a shed keep its books **by speaking**, in Marathi
or Hindi mixed with the English loom words people actually use.

- A weaver says **"सात नंबरवर आज 42 मीटर"** (loom 7, 42 metres today).
- Maag reads it back aloud and on screen: **"माग 7, 42 मीटर. बरोबर?"**
- The weaver says **हो** (or taps green) and it is saved. If they say **नाही**,
  Maag asks only for the part that was wrong ("किती मीटर?").
- The owner asks **"गणेशचे या आठवड्याचे किती पैसे?"** and hears
  **"गणेश: या आठवड्यात 268 मीटर, 670 रुपये."**, computed from confirmed entries.

It also logs stoppages ("सात नंबर बंद, ताणा तुटला"), loom restarts
("सात चालू झाला"), and lets a weaver hear his own weekly total. A weaver
never hears another weaver's totals.

Built for the Scaler × Wispr "India Runs on Voice" hackathon (Round 2,
Livelihoods and small business).

## Run it (one command)

You need Docker. No API keys, no accounts, no paid services.

```bash
git clone <this repo>
cd Maag
docker compose up
```

Open **http://localhost:8000** in **Chrome** (or Microsoft Edge) and **allow the
microphone** when asked.

The first start creates the database in a Docker volume and fills it with
**sample data**: one shed, 8 looms, 4 weavers (Ganesh, Suresh, Ramesh, Mahesh),
3 days of entries, and a piece rate of ₹2.50/metre. Data survives restarts. To
start again from the sample data, run `docker compose down -v`.

### Voice, briefly

- **Speech to text:** the browser's own speech recognition (Chrome or Edge, internet
  needed). Firefox has none, so it shows a text box instead.
- **Text to speech:** the browser's own voices. Maag only uses Marathi or Hindi
  voices, and speaks each reply in the voice's language, with numbers spelled
  out (बेचाळीस / बयालीस). **Edge has real Marathi voices** (Aarohi, Manohar).
  Chrome on a laptop usually has "Google हिन्दी". Chrome on Android uses Google's
  Marathi voice. Pick one under **आवाज**.
- **No microphone?** Tap "⌨ Type instead", or open http://localhost:8000/?text.
  Every flow works by typing too.
- After two failed tries, a large number pad appears.

## Try it

Tap a weaver's name, then tap the yellow mic button and speak. It sends
when you pause.

| Say | Maag |
|---|---|
| सात नंबरवर आज 42 मीटर | माग 7, 42 मीटर. बरोबर? (then **हो**) |
| बेचाळीस मीटर | …कोणता माग? (asks for the loom) |
| माग 17 | challenged: the shed has only 8 looms |
| सात नंबर बंद, ताणा तुटला | logs a stoppage (warp break) |
| सात चालू झाला | loom running again; ends the stoppage |
| माझे या आठवड्याचे किती पैसे? | that weaver's own week |
| मशीन नंबर तीन पर पैंतालीस मीटर | Hindi works too (switch बोली to हिंदी for Hindi replies) |

Tap **←**, then **मालक** (owner) to ask "गणेशचे या आठवड्याचे किती पैसे?",
"आज सगळ्यात कमी कोणत्या मागावर?" or "आज किती वेळ बंद होते?", and to see the
weekly table of metres and wages.

## Tests and eval

Without Docker (Python 3.11+):

```bash
pip install -r requirements.txt
python -m pytest -q                  # numbers, parser, queries, API
python eval/run_eval.py              # accuracy per language group
python eval/run_eval.py --misses     # ...and every case it got wrong
uvicorn --factory app.main:create_app --port 8000   # run without Docker
```

Inside Docker: `docker compose run --rm maag python -m pytest -q` and
`docker compose run --rm maag python eval/run_eval.py`.

### Is anyone heard worse? (eval, 40 cases)

`eval/cases.jsonl` holds 40 transcripts, written the way Chrome's recogniser returns
them, with 10 in each language group. The script reports intent, loom and metres
accuracy per group, and the gap between the best and worst group:

The first run showed that **Marathi+English speakers were heard worst**:

```
Language group     cases   intent     loom   metres   overall
Marathi               10   100.0%   100.0%   100.0%    100.0%
Marathi+Hindi         10   100.0%   100.0%   100.0%    100.0%
Marathi+English       10    80.0%    83.3%   100.0%     85.0%
Hindi                 10   100.0%   100.0%   100.0%    100.0%
Gap (best-worst)           20.0 pts   16.7 pts    0.0 pts   15.0 pts
```

The cause: Chrome's Marathi recogniser writes English words in Devanagari
(फोर, स्टार्ट, पेमेंट), and the parser didn't know those spellings. We taught it
English numbers and loom words as they are written in Devanagari (वन…नाइन्टी,
"फोर्टी टू", स्टॉप, स्टार्ट, पेमेंट, सॅलरी, येस/नो), with new tests that use
different sentences from the eval. We left the eval cases unchanged:

```
Language group     cases   intent     loom   metres   overall
Marathi               10   100.0%   100.0%   100.0%    100.0%
Marathi+Hindi         10   100.0%   100.0%   100.0%    100.0%
Marathi+English       10   100.0%   100.0%   100.0%    100.0%
Hindi                 10   100.0%   100.0%   100.0%    100.0%
Gap (best-worst)            0.0 pts    0.0 pts    0.0 pts    0.0 pts
```

This is a small set that we wrote ourselves, so 100% here does not mean 100% in
a real shed. The next step is to add transcripts recorded from real weavers.

## How it works

```
app/
  main.py       FastAPI routes; serves the page
  parser.py     transcript -> entry / yes-no / question (rule-based, local)
  numbers.py    Marathi, Hindi, English number words and Devanagari digits <-> int
  messages.py   every reply in Marathi and Hindi
  queries.py    weekly pay/metres, lowest loom, stoppage time (confirmed entries only)
  db.py         SQLite schema and sample seed
  static/       index.html, app.js, style.css (no build step)
eval/           cases.jsonl, run_eval.py
tests/          pytest
```

- **Never guesses.** A number counts as a loom only next to नंबर/माग/loom/मशीन,
  and as metres only next to मीटर/meter. Anything missing is asked for. A loom
  outside the shed or metres over the limit (150) is challenged.
- **Pay = confirmed metres × piece rate.** "This week" means the last 7 days.
- **API:** `POST /api/parse`, `POST /api/confirm`, `POST /api/ask`,
  `GET /api/owner/summary`. Interactive docs are at http://localhost:8000/docs.

Out of scope for this prototype: login, multiple sheds, dashboards.
