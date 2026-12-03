"""SCRATCH word timings for planning only: estimated from word length, not measured speech.
Replace vo/timings.json with real TTS or forced-alignment timings of the final voice-over, then re-run the plan.

    python vo/scratch_timings.py vo/script.txt vo/timings.json
"""
import json
import re
import sys
from pathlib import Path

WPM_SCALE = 0.80  # a tense read, ~140 words/min
LEAD_IN = 0.25


def main(src, out):
    turns, t = [], LEAD_IN
    for n, line in enumerate([l for l in Path(src).read_text(encoding="utf8").splitlines() if l.strip()], start=1):
        words = []
        for w in line.split():
            letters = len(re.sub(r"[^A-Za-z0-9]", "", w))
            d = (0.10 + 0.052 * letters) * WPM_SCALE
            words.append({"w": w, "t": round(t, 3), "end": round(t + d, 3)})
            t += d + 0.04
            if w.endswith("…"):
                t += 0.55
            elif re.search(r"[.?!\"]$", w):
                t += 0.38
            elif re.search(r"[,;:]$", w):
                t += 0.18
        turns.append({"turn": n, "words": words})
        t += 0.45
    n = sum(len(x["words"]) for x in turns)
    end = turns[-1]["words"][-1]["end"]
    Path(out).write_text(json.dumps({"scratch": True, "turns": turns}, indent=1), encoding="utf8")
    print(f"SCRATCH timings: {n} words, {end:.1f} s, {n / end * 60:.0f} words/min -> {out}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
