"""Parser accuracy per language group: is anyone heard worse than others?

    python eval/run_eval.py            # table + gap
    python eval/run_eval.py --misses   # also list every case it got wrong

Each case in cases.jsonl has a transcript (as Chrome's recogniser returns it),
a language group (mr, mr+hi, mr+en, hi) and the expected intent, loom and
metres. Three accuracies are reported per group:

  intent  - every case: did we understand what kind of utterance it was?
  loom    - entries (output / stop / start): right loom, or rightly "missing"
  metres  - output entries: right metres, or rightly "missing"

The gap is best group minus worst group, per metric and overall.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.parser import parse  # noqa: E402

CASES = Path(__file__).resolve().parent / "cases.jsonl"
GROUPS = ["mr", "mr+hi", "mr+en", "hi"]
GROUP_NAMES = {"mr": "Marathi", "mr+hi": "Marathi+Hindi", "mr+en": "Marathi+English", "hi": "Hindi"}
METRICS = ["intent", "loom", "metres"]
ENTRY_INTENTS = {"log_output", "log_stop", "log_start"}


def load_cases(path: Path = CASES) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def score(case: dict) -> dict[str, bool]:
    """Which metrics apply to this case, and whether the parser got each right."""
    exp, got = case["expected"], parse(case["transcript"])
    result = {"intent": got["intent"] == exp["intent"]}
    if exp["intent"] in ENTRY_INTENTS:
        result["loom"] = got["loom"] == exp["loom"]
    if exp["intent"] == "log_output":
        result["metres"] = got["metres"] == exp["metres"]
    return result


def evaluate(cases: list[dict]) -> tuple[dict, list[tuple[dict, dict]]]:
    """Per group and metric: [right, total]. Plus the cases with any miss."""
    tally = {g: {m: [0, 0] for m in METRICS} for g in GROUPS}
    misses = []
    for case in cases:
        result = score(case)
        for metric, ok in result.items():
            tally[case["language_group"]][metric][0] += ok
            tally[case["language_group"]][metric][1] += 1
        if not all(result.values()):
            misses.append((case, parse(case["transcript"])))
    return tally, misses


def pct(right: int, total: int) -> float | None:
    return 100.0 * right / total if total else None


def overall(row: dict) -> float | None:
    right = sum(r for r, _ in row.values())
    total = sum(t for _, t in row.values())
    return pct(right, total)


def fmt(value: float | None) -> str:
    return "   -  " if value is None else f"{value:5.1f}%"


def report(tally: dict) -> str:
    header = f"{'Language group':<18}{'cases':>6}  {'intent':>7}  {'loom':>7}  {'metres':>7}  {'overall':>8}"
    lines = [header, "-" * len(header)]
    for g in GROUPS:
        row = tally[g]
        cells = "  ".join(f"{fmt(pct(*row[m])):>7}" for m in METRICS)
        lines.append(f"{GROUP_NAMES[g]:<18}{row['intent'][1]:>6}  {cells}  {fmt(overall(row)):>8}")
    lines.append("-" * len(header))

    gaps = []
    for m in METRICS + ["overall"]:
        values = [(pct(*tally[g][m]) if m != "overall" else overall(tally[g]), g) for g in GROUPS]
        values = [(v, g) for v, g in values if v is not None]
        best, worst = max(v for v, _ in values), min(v for v, _ in values)
        gaps.append(f"{best - worst:5.1f} pts")
        if m == "overall":
            def names(target):  # every group on that score, so ties are not hidden
                return ", ".join(GROUP_NAMES[g] for v, g in values if v == target)
            summary = (f"All groups equal: {best:.1f}%" if best == worst else
                       f"Best: {names(best)} {best:.1f}%   Worst: {names(worst)} {worst:.1f}%")
    lines.append(f"{'Gap (best-worst)':<18}{'':>6}  " + "  ".join(f"{x:>7}" for x in gaps[:3])
                 + f"  {gaps[3]:>8}")
    lines.append("")
    lines.append(summary)
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Devanagari on Windows consoles
    cases = load_cases()
    tally, misses = evaluate(cases)
    print(f"Maag parser eval: {len(cases)} cases\n")
    print(report(tally))
    if "--misses" in argv and misses:
        print("\nMissed cases:")
        for case, got in misses:
            exp = case["expected"]
            print(f"  [{case['id']}] {case['transcript']}")
            print(f"      expected {exp['intent']} loom={exp['loom']} metres={exp['metres']}")
            print(f"      got      {got['intent']} loom={got['loom']} metres={got['metres']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
