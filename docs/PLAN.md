# Maag: from hackathon prototype to a complete product

The hackathon version proved the core idea: a weaver says what he made, hears
it read back, confirms, and the owner can ask what he owes. This plan takes it
the rest of the way. It's meant as a portfolio project, so the goal is a
complete, well-built product rather than one tuned for a single real shed.

Two rules carry over from the prototype:

- **Free to run.** No paid APIs, hosting or SMS, and no API keys. `docker compose up`
  still starts everything.
- **Test-first.** Every stage starts with tests, and every stage ends with the
  full test suite and the language-group eval passing.

## What changes

| Area | Prototype | Final product |
|---|---|---|
| Who's who | Tap your name; the browser tells the server who you are | Real sign-in. The server knows who is speaking, so no one can ask for someone else's pay by faking a request |
| Sheds | One sample shed | Any number of sheds, each with its own owner, weavers, looms and rate, fully separate |
| Owner view | One weekly table | A dashboard with payslips, history, loom output, stoppage reasons, corrections and settings |
| End of day | Nothing | An 8 pm summary for the owner, on screen and read aloud, with a free "share on WhatsApp" button |
| Speech | The browser's speech recognition (Chrome and Edge only, needs Google or Microsoft online) | Our own open-source speech model on the server, so any browser works and no voice leaves the machine; browser speech stays as a fallback |

## Stage 1: Sign-in and multiple sheds ✅ done

The foundation everything else needs.

One thing found while testing it: if a weaver asked about someone who isn't in
their shed ("गणेशचे किती पैसे?" where there is no Ganesh), the name wasn't
recognised and Maag answered with the weaver's *own* total. That was safe
(nobody else's numbers) but wrong. It was fixed in Stage 2: the weaver now hears
the "only your own account" rule, and the owner hears "this weaver wasn't found".

- New tables: `sheds`, `users` (owner or weaver, linked to a shed), and sign-in sessions.
  Existing tables gain a `shed_id`.
- **Owners** sign in with a phone number and password. **Weavers** pick their
  name and type a 4-digit PIN on the same big number pad they already know, so
  there's still no typing of words.
- The server takes identity from the session, never from the request. Every
  query is limited to the signed-in user's shed, and a weaver only ever sees
  his own numbers.
- An owner can create a shed, add weavers (with their PINs) and looms, and set
  the piece rate.
- Simple database migrations, so an existing database upgrades itself.
- A **demo shed** with the current sample data and one-tap "try as Ganesh" /
  "try as owner" buttons, so anyone looking at the project can explore it
  without signing up.

**Done when:** two sheds can't see each other's data (tested), a weaver can't
reach another weaver's totals even with hand-made requests (tested), and the
whole existing flow works after signing in.

## Stage 2: Owner dashboard ✅ done

One decision came up while building it. Changing the piece rate used to
re-price every entry, so a rate change would quietly rewrite last month's
payslips. Now each entry keeps the rate it was confirmed at, and a new rate only
applies from then on. Entries from before this change got their shed's rate at
the time of the upgrade.

- **Payslips:** one per weaver per week, with metres per day, rate and total,
  printable and spoken.
- **History:** any past week or month, not just the last seven days.
- **Looms:** metres per loom per day, and which looms are falling behind.
- **Stoppages:** time lost by reason (warp break, power cut, yarn…) and by loom.
- **Corrections:** the owner can fix or reject an entry. The original is kept
  and the change is recorded with who made it and when, because wages depend
  on it.
- **Settings:** rate, looms, weavers and PINs.

**Done when:** every number on the dashboard is checked against hand-computed
values in tests, and a correction changes pay while keeping the record of the
original.

## Stage 3: The 8 pm summary ✅ done

The summary covers the day from midnight to 8 pm. It's made once per shed per
day, by a timer that checks every minute while the server runs, and also
whenever the owner opens the app. So if the server was off at 8 pm, the missed
days are filled in later (up to a week back). Asking "आजचा हिशोब?" at any time
gives the day so far.

- Every day at 8 pm (shed time), Maag writes a summary: metres per weaver,
  the lowest loom, stoppage time and reasons, and any entries still waiting
  for a yes or no.
- The owner sees it on opening the app, can hear it read aloud, and can ask for
  it any time ("आजचा हिशोब?").
- A **"Share on WhatsApp"** button opens WhatsApp with the summary filled in.
  This uses WhatsApp's normal share link, so it's free and needs no API.
- Past summaries are kept, so the owner can scroll back.

**Done when:** a test with a controllable clock produces the 8 pm summary at
the right time, once, with the right figures, in Marathi and Hindi.

## Stage 4: Our own speech model: tested, not adopted

Outcome first: I tested this and decided to keep the browser's speech
recognition. Details are at the end of this section.

The riskiest stage, so it starts with a small experiment before any real
building.

- **Experiment first:** try open-source Indian-language speech models on a
  normal laptop CPU. AI4Bharat's IndicConformer (which covers Marathi and Hindi)
  is the main candidate, with Whisper-based Indian models as the alternative.
  Record the eval sentences, then measure accuracy per language group and how
  long each sentence takes. Pick a model only if it's good enough and fast
  enough on a CPU.
- The browser records audio and sends it to our server. The server turns it into
  text, and everything after that (parser, read-back, confirmation) stays as it is.
- It runs as a separate optional container (`docker compose --profile speech up`),
  so the main app stays small and still starts with one command. If the speech
  server isn't running, Maag falls back to browser speech automatically.
- The eval gets an audio version, so it measures the whole chain from voice
  to entry, not just the parser.

**Done when:** a sentence spoken in Firefox (which has no browser speech) is
logged correctly through our own model, and the audio eval prints accuracy per
language group.

### First experiment: Whisper small (December 2026)

I recorded the 40 eval sentences in my own voice (`eval/record_server.py`) and
ran them through Whisper small (int8, `faster-whisper`) on my laptop (Ryzen 5
7520U, 4 cores, 7 GB RAM, no GPU), then through the normal parser
(`eval/run_speech_eval.py`):

```
Language group     intent     loom   metres   overall
Marathi             30.0%    33.3%     0.0%     25.0%
Marathi+Hindi       30.0%    16.7%     0.0%     20.0%
Marathi+English     10.0%     0.0%     0.0%      5.0%
Hindi               70.0%    33.3%     0.0%     45.0%
```

About 4 seconds per sentence, and much slower when the laptop ran short of
memory. The model can't really hear Marathi number words (बेचाळीस came out as
"भे चाईस"), Marathi-only words (सहा चालू झाला → "सहाजा लुचा ला"), or mixed
English ("machine 2 वर 38 meter" → "zier ga ga ga…"). Hindi does best, but
still with spellings the parser doesn't know (नमबर, मेटार).

**Verdict:** not good enough. Whisper small stays out of the product.

### Decision

The next candidate was AI4Bharat's IndicConformer, which is built for Indian
languages. But it's 2.6 GB, needs about 3 GB of free memory (more than this
laptop has to spare), and its download is gated behind an account. I chose not
to pursue it for now. Maag keeps using the browser's speech recognition
(Chrome, Edge, Android), which already handles these sentences well.

The experiment still improved Maag. The misheard text showed that recognisers
write the same nasal sound two ways (नम्बर / नंबर, बन्द / बंद), and the parser
now treats them as the same. It also accepts मेटर for "metre" and पैतालीस
without its dot. Re-scoring Whisper's text with that change moved Marathi only
from 25% to 30%, which confirms that the problem was the model mishearing words,
not the parser.

If Maag ever runs on a bigger machine, the tools are ready: record with
`eval/record_server.py`, score with `eval/run_speech_eval.py`, and IndicConformer
is the model to try next.

## Stage 5: Finishing for the portfolio ✅ done

Tests, the eval and a real `docker compose up` check run on every push. The README
has screenshots and an architecture diagram, the start screen explains how it
works, and the eval has grown to 80 sentences (all passing). I left out the
animated GIF, because the screenshots show the same screens without needing
another tool.

- Tests run on every push with GitHub Actions (free for public repos), with a
  badge in the README.
- README with screenshots, a short demo GIF and an architecture diagram.
- A landing page explaining the problem, with the demo-shed buttons.
- A bigger eval: more sentences per language group, including the corrections
  and questions people really ask.

## Not planned

Paid SMS or WhatsApp APIs, paid hosting, a native Android app, offline mode, and
running a real pilot. Those would come later, if this ever moves from portfolio
project to real use.
