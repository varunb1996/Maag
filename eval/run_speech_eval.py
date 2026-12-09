"""Speech-model experiment: from your recorded voice all the way to an entry.

    .venv-speech/Scripts/python eval/run_speech_eval.py              # Whisper small
    .venv-speech/Scripts/python eval/run_speech_eval.py --model base --misses

For every clip recorded with eval/record_server.py (eval/audio/<id>.webm), the
model turns the audio into text, the normal parser reads that text, and the
result is scored exactly like eval/run_eval.py: intent, loom and metres per
language group. It also reports how long each clip takes on this computer,
because a weaver won't wait ten seconds for a read-back.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from app.parser import parse  # noqa: E402
from run_eval import ENTRY_INTENTS, GROUP_NAMES, GROUPS, load_cases, report  # noqa: E402

AUDIO = HERE / "audio"


def score(expected: dict, got: dict) -> dict[str, bool]:
    result = {"intent": got["intent"] == expected["intent"]}
    if expected["intent"] in ENTRY_INTENTS:
        result["loom"] = got["loom"] == expected["loom"]
    if expected["intent"] == "log_output":
        result["metres"] = got["metres"] == expected["metres"]
    return result


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="small", help="Whisper size (tiny, base, small, ...)")
    ap.add_argument("--compute", default="int8", help="int8 is fastest on a laptop CPU")
    ap.add_argument("--language", default="group",
                    help="'group' (Marathi for the Marathi groups, Hindi for Hindi), 'auto', or a code")
    ap.add_argument("--beam", type=int, default=5)
    ap.add_argument("--misses", action="store_true", help="list every clip it got wrong")
    args = ap.parse_args()

    cases = [c for c in load_cases() if (AUDIO / f"{c['id']}.webm").exists()]
    if not cases:
        print("No recordings yet. Run: python eval/record_server.py and record some sentences.")
        return 1

    from faster_whisper import WhisperModel  # only needed here, not by the app
    started = time.perf_counter()
    model = WhisperModel(args.model, device="cpu", compute_type=args.compute)
    load_seconds = time.perf_counter() - started

    tally = {g: {m: [0, 0] for m in ("intent", "loom", "metres")} for g in GROUPS}
    seconds, misses, rows = [], [], []
    for case in cases:
        language = None if args.language == "auto" else (
            ("hi" if case["language_group"] == "hi" else "mr") if args.language == "group"
            else args.language)
        t0 = time.perf_counter()
        segments, _info = model.transcribe(str(AUDIO / f"{case['id']}.webm"), language=language,
                                           beam_size=args.beam, vad_filter=True)
        heard = " ".join(s.text.strip() for s in segments).strip()
        took = time.perf_counter() - t0
        seconds.append(took)
        got = parse(heard)
        result = score(case["expected"], got)
        for metric, ok in result.items():
            tally[case["language_group"]][metric][0] += ok
            tally[case["language_group"]][metric][1] += 1
        rows.append({"id": case["id"], "said": case["transcript"], "heard": heard,
                     "ok": all(result.values()), "seconds": round(took, 2)})
        if not all(result.values()):
            misses.append((case, heard, got))

    print(f"Speech eval: Whisper {args.model} ({args.compute}), language={args.language}, "
          f"{len(cases)} clips\n")
    print(report(tally))
    print(f"\nModel load: {load_seconds:.1f} s   Per clip: median {statistics.median(seconds):.1f} s, "
          f"slowest {max(seconds):.1f} s")
    missing = [g for g in GROUPS if not tally[g]["intent"][1]]
    if missing:
        print("No recordings yet for: " + ", ".join(GROUP_NAMES[g] for g in missing))
    if args.misses and misses:
        print("\nMissed clips:")
        for case, heard, got in misses:
            exp = case["expected"]
            print(f"  [{case['id']}] said:  {case['transcript']}")
            print(f"         heard: {heard}")
            print(f"         expected {exp['intent']} loom={exp['loom']} metres={exp['metres']}; "
                  f"got {got['intent']} loom={got['loom']} metres={got['metres']}")
    out = AUDIO / f"results-{args.model}-{args.language}.json"
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nEvery clip's text: {out.relative_to(HERE.parent)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
