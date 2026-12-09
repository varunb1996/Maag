# Maag (माग)

[![tests](https://github.com/varunb1996/Maag/actions/workflows/tests.yml/badge.svg)](https://github.com/varunb1996/Maag/actions/workflows/tests.yml)

**Keeping a powerloom shed's books by voice, in Marathi and Hindi.**

**Try it live: [maag.onrender.com](https://maag.onrender.com)**. Open it in Chrome or
Edge and allow the microphone, then tap a name under "डेमो पहा" (try the demo). It
runs on Render's free plan, so the first visit after a quiet spell takes a few
seconds to wake up, and the demo data resets now and then.

In the powerloom sheds of Solapur, weavers are paid by the metre. At the end of
the week someone has to work out how many metres each weaver made and how much
he is owed, and most small shed owners don't keep proper written records. Notes
get lost, numbers get argued over, and the weaver usually has no way to check.

Maag is a small web app that lets the shed keep those records just by talking.
A weaver says what he made, Maag reads it back to him, and he says yes or no. The
owner can then ask questions out loud and get the answer spoken back, worked out
from what was actually confirmed.

I built it for the Scaler × Wispr "India Runs on Voice" hackathon (Round 2,
livelihoods and small business). I was selected for the final round. I
couldn't travel to it, so I kept building Maag into a complete product instead.

| Start | A weaver logs metres | The owner's 8 pm summary | Looms, with one behind | A payslip |
|---|---|---|---|---|
| <img src="docs/images/1-start.png" width="160" alt="Start screen: weaver or owner sign-in, and the demo shed"> | <img src="docs/images/2-read-back.png" width="160" alt="Read-back card: loom 7, 42 metres, with yes and no buttons"> | <img src="docs/images/3-owner-summary.png" width="160" alt="Owner screen with the 8 pm summary card"> | <img src="docs/images/4-looms.png" width="160" alt="Dashboard: metres per loom, loom 7 marked behind"> | <img src="docs/images/5-payslip.png" width="160" alt="Payslip for Ganesh: metres and pay per day"> |

## What it looks like in use

A weaver signs in on the shed's phone (the shed's code once, then his name and a
4-digit PIN, all on a big number pad), taps the yellow mic and says:

> सात नंबरवर आज 42 मीटर *(loom 7, 42 metres today)*

Maag shows it on a big card and says it back: **"माग 7, 42 मीटर. बरोबर?"** He says
**हो** (or taps the green button) and it's saved. If he says **नाही**, Maag doesn't
make him repeat everything. It just asks for the bit that was wrong, like
"किती मीटर?".

Later the owner asks:

> गणेशचे या आठवड्याचे किती पैसे? *(how much do I owe Ganesh this week?)*

and hears **"गणेश: या आठवड्यात 268 मीटर, 670 रुपये."**

A few other things it handles:

- **Stoppages:** "सात नंबर बंद, ताणा तुटला" (loom 7 stopped, warp broke), then
  "सात चालू झाला" when it's running again. The owner can ask how long looms were
  down today.
- **A weaver checking his own week:** "माझे या आठवड्याचे किती पैसे?" A weaver only
  ever hears his own numbers, never anyone else's.
- **Hindi:** switch बोली to हिंदी and both the screen and the replies are in Hindi.
- **Real-world speech:** people mix in English loom words, and Chrome often writes
  those in Devanagari (स्टॉप, पेमेंट, फोर्टी टू). Maag understands those too.

It also tries hard not to guess. "42 मीटर" on its own gets "कोणता माग?" (which
loom?), and "माग 17" in an 8-loom shed gets questioned instead of saved.

## Running it

You only need Docker. There are no API keys, no sign-ups and no paid services
anywhere in this project.

```bash
git clone https://github.com/varunb1996/Maag.git
cd Maag
docker compose up
```

Then open **http://localhost:8000** in **Chrome or Edge** and allow the microphone
when it asks.

The quickest way to look around is the **demo shed** on the first screen: tap a
weaver's name or "मालक म्हणून पहा" (as the owner) and you're in, with no sign-up.
It has 8 looms, four weavers (Ganesh, Suresh, Ramesh and Mahesh), three days of
entries and a rate of ₹2.50 per metre. If you'd rather sign in like a weaver would,
the demo shed's code is `100001` and every demo weaver's PIN is `1234`.

To set up a shed of your own, choose **मालक** (owner) → "नवीन शेड नोंदवा", and
register with a mobile number and password. Under **⚙ सेटिंग्ज** you'll find your
shed's 6-digit code. You can add weavers with their PINs there, say who runs which
loom, and change the rate.

Everything is kept between restarts. If you want to start again from just the
demo shed, run `docker compose down -v`. A database from the first, single-shed
version of Maag upgrades itself the first time the new version starts.

### How sign-in works

- Each shed's weavers, looms and entries are completely separate.
- The server always decides who you are from your sign-in session. It never trusts
  the page, so even a hand-made request can't get a weaver someone else's pay.
- Passwords and PINs are stored only as salted hashes. The session lives in a
  cookie that page scripts can't read.
- Five wrong PINs or passwords lock that account for five minutes.

### The owner's dashboard

Signed in as the owner, tap **📊 हिशोब**. You can look at the last 7 days, a
week or a whole month, and go back with ◀. It has four parts:

- **पगार (Pay):** what each weaver earned in that period, with a payslip for each
  one that you can print or have read aloud.
- **माग (Looms):** metres per loom, with a bar for each. Tap a loom to see each
  day. A loom well below the shed's usual output is marked **⚠ मागे** (behind).
- **बंद (Stoppages):** how much time was lost, by reason (warp break, power
  cut and so on) and by loom.
- **नोंदी (Entries):** every entry in the period. Tap one to correct the loom,
  metres or weaver, or to reject it. Maag keeps the original and a note of who
  changed what, and when, because wages depend on it.

Changing the rate never changes pay that's already been earned. Each entry
keeps the rate it was confirmed at.

### The 8 pm summary

Every evening at 8 pm, Maag writes up the shed's day: metres and pay, how much
each weaver made, the lowest loom, how long looms were stopped and why, and any
entries still waiting for a yes or no. The owner sees the latest one at the top
of their screen, can hear it read aloud, and can send it on WhatsApp with one
tap. (That uses WhatsApp's ordinary share link, so it's free.) Past days are
under "सगळे दिवस" (all days). To hear the day so far at any time, ask
**"आजचा हिशोब?"** (or "आज का हिसाब?" in Hindi).

### Putting it online (Render, free)

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/varunb1996/Maag)

The live demo at [maag.onrender.com](https://maag.onrender.com) runs this way.
The repository has a `render.yaml`, so Render can build and run it from the same
Dockerfile. With a Render account: **New + → Blueprint →** pick this repository →
**Apply** (or use the button above). Render gives you an `https://….onrender.com`
address, and HTTPS is what lets the microphone work on phones too.

On Render's free plan:

- There's no permanent disk, so the database starts fresh with the demo shed
  every time the service restarts or redeploys. That's fine for showing Maag to
  people, but not for keeping a real shed's records.
- It goes to sleep after about 15 minutes without visitors, and the first visit
  after that takes a little while. The 8 pm summary isn't lost: Maag fills in any
  missed summaries the next time the owner opens it.
- Anyone with the link can try the demo shed or register a shed of their own.

### A few notes on voice

- Speech recognition comes from the browser, so it needs Chrome or Edge and an
  internet connection. Firefox doesn't support it, so there you get a text box
  instead.
- The spoken replies use the voices your browser already has. **Edge has proper
  Marathi voices** (आरोही and मनोहर), so it sounds best there. Chrome on a laptop
  usually has a Hindi voice, and most Android phones have a Marathi one. You can
  choose the voice under **आवाज**.
- No microphone? Tap "⌨ Type instead", or open http://localhost:8000/?text.
  Everything works by typing as well.
- If it mishears you twice, a big number pad comes up so you can just tap the
  number in.

## Tests and the eval

To run things without Docker you need Python 3.11 or newer:

```bash
pip install -r requirements.txt
python -m pytest -q                 # all the tests
python eval/run_eval.py             # accuracy for each language group
python eval/run_eval.py --misses    # also shows what it got wrong
uvicorn --factory app.main:create_app --port 8000
```

With Docker: `docker compose run --rm maag python -m pytest -q`.

Every push to GitHub runs the tests and the eval, and also starts the app with
`docker compose up` and checks the main screen and a spoken question from
outside the container (`.github/workflows/tests.yml`). The badge at the top
shows the latest result.

### Is anyone understood worse than others?

This was the question I cared about most. A voice tool that works well for one
group of speakers and badly for another isn't fair to the people it's meant for.
So `eval/cases.jsonl` started with 40 sentences, written the way Chrome actually
returns them, with ten each in Marathi, Marathi mixed with Hindi, Marathi mixed
with English, and Hindi. `eval/run_eval.py` checks whether Maag got the loom, the
metres and the meaning right for each group.

The first run showed a real gap. Marathi+English speakers were only understood
85% of the time, while every other group was at 100%:

```
Language group     cases   intent     loom   metres   overall
Marathi               10   100.0%   100.0%   100.0%    100.0%
Marathi+Hindi         10   100.0%   100.0%   100.0%    100.0%
Marathi+English       10    80.0%    83.3%   100.0%     85.0%
Hindi                 10   100.0%   100.0%   100.0%    100.0%
Gap (best-worst)           20.0 pts   16.7 pts    0.0 pts   15.0 pts
```

The reason was that when someone says "four" or "start" or "payment", Chrome
writes it as फोर, स्टार्ट, पेमेंट, and Maag didn't know those spellings. After
teaching it those words (and testing with different sentences, so it wasn't just
learning the eval), all four groups are at 100%, with the same 40 cases:

```
Language group     cases   intent     loom   metres   overall
Marathi               10   100.0%   100.0%   100.0%    100.0%
Marathi+Hindi         10   100.0%   100.0%   100.0%    100.0%
Marathi+English       10   100.0%   100.0%   100.0%    100.0%
Hindi                 10   100.0%   100.0%   100.0%    100.0%
Gap (best-worst)            0.0 pts    0.0 pts    0.0 pts    0.0 pts
```

Later I added 40 more sentences, 10 per group, covering corrections, a loom
running again, "my own total" and the day's summary. All 80 pass in every group.

I should be honest that sentences I wrote myself are a limited test, even 80 of
them. I know how the parser works, so I can't easily surprise it. Passing them
doesn't mean Maag is perfect in a real shed. The next step is recording real
weavers and adding what they actually say.

## How it's put together

It's a small FastAPI app with SQLite and a plain HTML/JavaScript front end, with
no build step. Speech stays in the browser. The server only ever sees text, and
it does all the understanding and the sums.

```mermaid
flowchart LR
  subgraph Phone["Phone or laptop browser"]
    Mic["🎤 Speech recognition<br/>(Chrome / Edge, mr-IN or hi-IN)"]
    Page["Maag page<br/>app.js · account.js · dashboard.js"]
    Voice["🔊 Read-back<br/>(Marathi or Hindi voice)"]
  end
  subgraph Server["Maag server (FastAPI, one container)"]
    API["API<br/>sign-in session → shed"]
    Parser["parser.py + numbers.py<br/>text → entry / yes-no / question"]
    Queries["queries.py<br/>pay, looms, stoppages, 8 pm summary"]
    Words["messages.py<br/>reply in Marathi or Hindi,<br/>numbers as words"]
    DB[("SQLite<br/>sheds · weavers · entries<br/>change history · summaries")]
    Timer["8 pm timer"]
  end
  Mic -- "up to 5 guesses (text)" --> Page
  Page -- "text" --> API
  API --> Parser
  API --> Queries
  Queries <--> DB
  API <--> DB
  Timer --> Queries
  API --> Words
  Words -- "reply text + speech text" --> Page
  Page --> Voice
```

```
app/
  main.py       the web server and API
  parser.py     turns a sentence into an entry, a yes/no, or a question
  numbers.py    number words in Marathi, Hindi and English, plus Devanagari digits
  messages.py   everything Maag says, in Marathi and Hindi
  queries.py    pay, payslips, looms and stoppages for any period
  db.py         database tables, upgrades, and the demo shed
  auth.py       password and PIN hashing, sign-in sessions
  static/       the page: app.js (talking), account.js (sign-in and settings),
                dashboard.js (the owner's dashboard and payslips)
eval/           the 40 test sentences and the script that scores them
tests/          automated tests
SPEC.md         the original hackathon spec I worked from
docs/PLAN.md    the plan for turning the prototype into a full product
```

The understanding part is plain rules, not AI, and it runs entirely on your own
machine. A number only counts as a loom if it's next to a word like नंबर, माग or
मशीन, and only counts as metres if it's next to मीटर. Pay is always confirmed
metres times the rate each entry was confirmed at. When you ask by voice, "this
week" means the last seven days.

The main API calls are `POST /api/parse`, `POST /api/confirm` and `POST /api/ask`
for talking, `/api/auth/...` for signing in, and `/api/owner/...` for the owner's
pages. While it's running you can see them all at http://localhost:8000/docs.

Maag started as a hackathon prototype for a single shed. I'm now building it into
a complete product, one stage at a time. Sign-in, multiple sheds, the owner's
dashboard and the 8 pm summary are done. The plan is in [docs/PLAN.md](docs/PLAN.md).

I also tested replacing the browser's speech recognition with an open-source
model running on my own laptop (Whisper small). I recorded the 40 eval sentences
in my own voice and scored them the same way. It understood only 5–45% of them,
depending on the language group, and its Marathi was the weakest. So Maag keeps
using the browser. The recording and scoring tools are in `eval/`, and the full
result is in the plan.
