"""Plan source for the Al-Jazari musical boat Short: setups, camera beats, accents and tags anchored to WORDS of the
voice-over, never to seconds. Re-run after every VO change; the times move with the words.

    python plan/plan_src.py vo/timings.json [src/plan.gen.ts]

Writes src/plan.gen.ts (imported by the composition), plan.json and PLAN.md, and prints the pacing report.
Targets for a Short (inkbeat-shorts SKILL.md): 56 +/- 4 beats/min, <= 35% fast frames, ~0 hard cuts,
sentence starts on a beat, fastest in the first 40%, the explanation calmest.
"""
import json
import re
import sys
from pathlib import Path

FPS = 30
LEAD = 0.2        # a move starts ~6 frames before its word
MOVE_DUR = 0.63   # ~19 frames, symmetric ease
FAST_DUR = {"PUNCH": 0.2, "WHIP": 0.3}
MAX_HOLD = {"hook": 1.4, "context": 1.6, "explain": 2.1, "twist": 1.8, "payoff": 2.2}  # longest gap before a fill beat
FILL_MOVES = ["ORBIT_R", "PUSH", "DOLLY_L", "PUSH", "ORBIT_L", "CRANE_UP"]

# ---- sets, acts and their light ---------------------------------------------------------------------------------
SETS = {
    "POOL": "palace courtyard pool at dusk / night, lamps on the rim; anchor: the musical boat with four automaton "
            "musicians (harpist, flute player, two drummers)",
    "STUDY": "an engineer's workshop lit by an oil lamp; anchor: the open book, drawings of the boat",
    "CUTAWAY": "the boat's hull opened as a cross-section: tank, tipping bucket, scoop wheel, shaft; clean and readable",
    "PEGS": "macro of a turning shaft with pegs under one drummer, labeled as a modern model",
    "ARCHIVE": "a modern library: a table with a replica of the book, shelves, a desk lamp; two historians",
}
ACTS = [  # (first setup of the act, act name)
    ("S01", "hook"), ("S03", "context"), ("S06", "explain"), ("S08", "twist"), ("S10", "payoff"),
]

# ---- setups: (id, anchor (turn, word, nth), set, mood, transition in, lens / staging note) ---------------------
SHOTS = [
    ("S01", (1, "four", 1), "POOL", "dusk", "OPEN", "macro on a drummer's hand mid-strike, pull out to the whole boat by 'boat'"),
    ("S02", (1, "none", 1), "POOL", "dusk", "PUNCH-IN", "close-up on a musician's face, then its jointed arm: a machine"),
    ("S03", (2, "in", 1), "STUDY", "lamp", "DISSOLVE", "medium on al-Jazari writing; the book's cover shows the 1206 tag"),
    ("S04", (2, "one", 1), "STUDY", "lamp", "PUSH-THROUGH", "macro onto the page's drawing of the boat"),
    ("S05", (2, "royal", 1), "POOL", "night", "PUSH-THROUGH", "the drawing becomes the real pool: wide, guests, lamps; then each musician"),
    ("S06", (3, "power", 1), "CUTAWAY", "cold", "PUSH-THROUGH", "push through the hull into the cross-section: tank, bucket"),
    ("S07", (3, "then", 1), "CUTAWAY", "cold", "ORBIT", "the bucket refilling; the half-hour tag on the bucket"),
    ("S08", (4, "in", 1), "PEGS", "cold", "MACRO-THROUGH", "macro on the peg shaft under a drummer, 'MODERN MODEL' label"),
    ("S09", (4, "historians", 1), "ARCHIVE", "lamp", "WHIP", "two historians over the open book, one shrugs: a debate, not a verdict"),
    ("S10", (5, "but", 1), "POOL", "golden", "DISSOLVE", "payoff: the boat at golden hour, water falling, drummers strike on 'drums'"),
]

# ---- beats: (turn, word, nth, move) ------------------------------------------------------------------------------
BEATS = [
    (1, "four", 1, "PULL"), (1, "musicians", 1, "ORBIT_R"), (1, "playing", 1, "CRANE_UP"), (1, "boat", 1, "PULL"),
    (1, "none", 1, "PUNCH"), (1, "alive", 1, "MACRO"),
    (2, "in", 1, "PUSH"), (2, "twelve", 1, "MACRO"), (2, "al-jazari", 1, "PUSH"), (2, "book", 1, "PUSH"),
    (2, "one", 1, "MACRO"), (2, "boat", 1, "PUSH"), (2, "royal", 1, "CRANE_DOWN"), (2, "parties", 1, "PUSH"),
    (2, "pool", 1, "PULL"), (2, "harpist", 1, "PUSH"), (2, "flute", 1, "WHIP"), (2, "two", 1, "WHIP"),
    (2, "drummers", 1, "PUNCH"),
    (3, "power", 1, "PUSH"), (3, "tank", 1, "PUSH"), (3, "bucket", 1, "TILT_DOWN"), (3, "full", 1, "PUSH"),
    (3, "tips", 1, "PUNCH"), (3, "rushes", 1, "CRANE_DOWN"), (3, "wheel", 2, "PUSH"), (3, "shaft", 1, "DOLLY_R"),
    (3, "move", 1, "PULL"), (3, "then", 1, "PUSH"), (3, "band", 1, "PULL"), (3, "half", 1, "PUSH"),
    (4, "in", 1, "MACRO"), (4, "reconstruction", 1, "DOLLY_L"), (4, "pegs", 1, "PUSH"), (4, "lift", 1, "CRANE_UP"),
    (4, "arms", 1, "PUSH"), (4, "move", 1, "PUNCH"), (4, "beat", 1, "PUSH"), (4, "that's", 1, "PULL"),
    (4, "programmable", 1, "PUSH"), (4, "historians", 1, "WHIP"), (4, "argue", 1, "ORBIT_R"), (4, "way", 1, "PULL"),
    (5, "but", 1, "CRANE_UP"), (5, "eight", 1, "PUSH"), (5, "falling", 1, "TILT_DOWN"), (5, "drums", 1, "PULL"),
]

# Optional accent color: at most one key word per sentence (captions stay all white unless an accent color is set).
ACCENT = {(1, "alive"), (3, "water"), (4, "pegs"), (5, "drums")}

# Painted, unlit tags on the key objects: only checked key facts, about one per 15 s (SCRIPT.md, claims table).
TAGS = [
    (2, "twelve", "1206", "painted on the book's cover", "claim 1"),
    (3, "then", "½ HOUR", "painted on the tipping bucket", "claim 5"),
    (4, "in", "MODERN MODEL", "label on the peg shaft's frame: marks the reconstruction", "claim 6"),
    (5, "eight", "800 YEARS", "carved on the boat's stern plate", "repeats the voice"),
]

# What must be built (look-dev gate).
CAST = [
    ("al-Jazari", "adult of the starter family, period engineer's robe and turban, no likeness claimed (no portrait survives)"),
    ("4 automaton musicians", "same family proportions but visibly mechanical: painted wood/metal finish, jointed arms"),
    ("2 historians", "kid- and elder-built members of the family in modern clothes, for the debate beat"),
    ("2-3 guests", "background only, seated on the pool rim"),
]
PROPS = [
    "the boat (hull, canopy, four musicians on a platform)", "harp", "flute", "two drums", "oil lamps on the pool rim",
    "book with a boat drawing and the 1206 cover tag", "reed pen, ink pot, drafting tools", "water tank",
    "tipping bucket (½ HOUR tag)", "scoop wheel", "shaft", "peg shaft (MODERN MODEL tag)", "cushions, trays, cups",
]


def norm(w):
    """the same normalization as core/captions.tsx: lowercase, keep letters, digits, ' and -"""
    return re.sub(r"[^a-z0-9'-]", "", w.lower())


def load(p):
    data = json.loads(Path(p).read_text(encoding="utf8"))
    words = []
    for tr in data["turns"]:
        for i, w in enumerate(tr["words"]):
            words.append({"turn": tr["turn"], "w": w["w"], "t": w["t"], "end": w["end"], "i": i})
    if not words:
        raise SystemExit(f"no words in {p}")
    return words, bool(data.get("scratch"))


def find(words, turn, word, nth=1):
    k = 0
    for w in words:
        if w["turn"] == turn and norm(w["w"]) == norm(word):
            k += 1
            if k == nth:
                return w
    raise SystemExit(f"anchor not found: turn {turn} word {word!r} #{nth}; edit SHOTS / BEATS / ACCENT / TAGS")


def sentence_starts(words):
    out, prev = [], None
    for w in words:
        if prev is None or prev["turn"] != w["turn"] or re.search(r"[.?!]$", prev["w"]):
            out.append(w)
        prev = w
    return out


def act_of(t, shots):
    act = ACTS[0][1]
    starts = {s["id"]: s["t"] for s in shots}
    for sid, name in ACTS:
        if t >= starts[sid] - 1e-6:
            act = name
    return act


def main(p, out):
    out = Path(out)
    if not out.parent.is_dir():
        raise SystemExit(f"{out.parent} does not exist: run this from the project folder or pass the output path")
    words, scratch = load(p)
    total = words[-1]["end"] + 0.7  # the picture ends ~0.7 s after the last word

    shots = []
    for i, (sid, (tn, wd, nth), set_, mood, trans, note) in enumerate(SHOTS):
        t0 = 0.0 if i == 0 else max(0.0, find(words, tn, wd, nth)["t"] - LEAD)
        shots.append({"id": sid, "t": round(t0, 3), "set": set_, "mood": mood, "transition": trans, "note": note})
    for a, b in zip(shots, shots[1:] + [{"t": total}]):
        a["end"] = round(b["t"], 3)

    beats = []
    for tn, wd, nth, mv in BEATS:
        w = find(words, tn, wd, nth)
        beats.append({"t": round(max(0.0, w["t"] - LEAD), 3), "move": mv, "dur": FAST_DUR.get(mv, MOVE_DUR),
                      "word": norm(w["w"]), "fill": False})
    beats.sort(key=lambda b: b["t"])
    # fill holds longer than the act's limit with small drift moves, so the camera never parks
    filled, k = [], 0
    for a, b in zip(beats, beats[1:] + [{"t": total}]):
        filled.append(a)
        gap, lim = b["t"] - a["t"], MAX_HOLD[act_of(a["t"], shots)]
        n = int(gap // lim)
        for j in range(1, n + 1):
            t = a["t"] + gap * j / (n + 1)
            filled.append({"t": round(t, 3), "move": FILL_MOVES[k % len(FILL_MOVES)], "dur": MOVE_DUR, "word": "",
                           "fill": True})
            k += 1
    beats = sorted(filled, key=lambda b: b["t"])
    for b in beats:
        b["shot"] = [s["id"] for s in shots if s["t"] <= b["t"] + 1e-6][-1]

    for tn, wd in ACCENT:
        find(words, tn, wd)
    accent_words = sorted({norm(wd) for _, wd in ACCENT})
    tags = [{"text": tx, "t": round(find(words, tn, wd)["t"], 3), "note": nt, "source": src}
            for tn, wd, tx, nt, src in TAGS]

    # ---- report ---------------------------------------------------------------------------------------------------
    mins = total / 60
    bpm = len(beats) / mins
    times = [b["t"] for b in beats]
    holds = sorted(((b2 - b1 - d, b1) for (b1, b2, d) in zip(times, times[1:] + [total], [b["dur"] for b in beats])),
                   reverse=True)[:3]
    starts = sentence_starts(words)
    on_beat = sum(1 for w in starts if any(abs((w["t"] - LEAD) - t) <= 0.12 for t in times))
    # fast-frame estimate: the middle ~60% of an eased move is fast; PUNCH and WHIP are fast throughout
    fast = sum(b["dur"] if b["move"] in FAST_DUR else 0.6 * b["dur"] for b in beats) / total
    pushes = sum(1 for b in beats if b["move"] in ("PUSH", "MACRO", "PUNCH"))
    pulls = sum(1 for b in beats if b["move"] == "PULL")
    hard_cuts = sum(1 for s in shots[1:] if s["transition"] == "CUT")
    per_act = []
    for (sid, name), nxt in zip(ACTS, ACTS[1:] + [(None, None)]):
        a0 = next(s["t"] for s in shots if s["id"] == sid)
        a1 = next(s["t"] for s in shots if s["id"] == nxt[0]) if nxt[0] else total
        nb = sum(1 for t in times if a0 <= t < a1)
        per_act.append((name, a0, a1, nb, nb / ((a1 - a0) / 60)))
    first40 = sum(1 for t in times if t < 0.4 * total) / (0.4 * total / 60)
    rest = sum(1 for t in times if t >= 0.4 * total) / (0.6 * total / 60)

    lines = []
    say = lines.append
    if scratch:
        say("SCRATCH TIMINGS: estimated from word length, not real speech. Re-run on the final VO's timings.")
    say(f"{total:.1f} s, {len(words)} words, {len(shots)} setups, {len(beats)} beats "
        f"({sum(b['fill'] for b in beats)} fill), {len(tags)} tags, {len(accent_words)} accent words")
    say(f"beats/min {bpm:.1f} (target 56 +/- 4) | first 40% {first40:.0f}/min, rest {rest:.0f}/min")
    say(f"fast frames ~{fast * 100:.0f}% (target <= 35%, estimate) | hard cuts {hard_cuts} (target ~0) | "
        f"pushes:pulls {pushes}:{pulls}")
    say(f"sentence starts on a beat {on_beat}/{len(starts)} ({on_beat / len(starts) * 100:.0f}%, target ~68%+)")
    say("longest holds: " + ", ".join(f"{h:.2f} s at {t:.1f} s" for h, t in holds))
    say("per act: " + ", ".join(f"{n} {a0:.1f}-{a1:.1f} s {r:.0f}/min" for n, a0, a1, _, r in per_act))
    for s in shots:
        if s["end"] - s["t"] < 1.5:
            say(f"WARN {s['id']} is only {s['end'] - s['t']:.2f} s")
    if not 52 <= bpm <= 60:
        say("WARN beats/min outside 56 +/- 4")
    if fast > 0.35:
        say("WARN fast frames over 35%")
    if len(tags) > max(1, total / 15 + 1):
        say("WARN too many tags: about one per 15 s, key facts only")
    if shots[0]["set"] != "POOL":
        say("WARN the key object (the boat) is not on screen in the first 2 s")
    print("\n".join(lines))

    # ---- outputs --------------------------------------------------------------------------------------------------
    rows = [[w["w"], round(w["t"], 3), round(w["end"], 3)] for w in words]
    gen_beats = [{k: b[k] for k in ("t", "move", "dur", "word", "shot")} for b in beats]
    out.write_text(
        "// generated by plan/plan_src.py; do not edit\n"
        f"export const FPS = {FPS};\nexport const DURATION = {round(total * FPS)};\n"
        f"export const SCRATCH_TIMINGS = {'true' if scratch else 'false'};\n"
        f"export const SHOTS = {json.dumps(shots)} as const;\n"
        "/** beat rig input: Beat[] for poseAt() in core/rig.ts */\n"
        f"export const BEATS = {json.dumps(gen_beats)} as const;\n"
        "/** [text, onset s, end s] for makeChunks() in core/captions.tsx */\n"
        f"export const WORDS = {json.dumps(rows)} as const;\n"
        f"export const ACCENT_WORDS = {json.dumps(accent_words)} as const;\n"
        f"export const TAGS = {json.dumps(tags)} as const;\n", encoding="utf8")
    root = out.parent.parent if out.parent.name == "src" else out.parent
    (root / "plan.json").write_text(json.dumps({"fps": FPS, "duration_s": round(total, 3), "scratch_timings": scratch,
                                                "shots": shots, "beats": gen_beats, "accent_words": accent_words,
                                                "tags": tags}, indent=1), encoding="utf8")

    md = ["# Plan: Al-Jazari's musical boat (Short)", "",
          "Generated by `plan/plan_src.py` from `vo/timings.json`; edit the source, not this file.", ""]
    if scratch:
        md += ["> **Scratch timings.** Word times are estimated from word length, not measured from a voice-over. "
               "Every time below moves once real timings replace `vo/timings.json`.", ""]
    md += ["## Report", "", "```", *lines, "```", "", "## Setups", "",
           "| Setup | Time | Set | Mood | In | Staging | Beats |", "|---|---|---|---|---|---|---|"]
    for s in shots:
        mv = " ".join(f"{b['move']}{'' if b['fill'] else '@' + b['word']}" for b in beats if b["shot"] == s["id"])
        md.append(f"| {s['id']} | {s['t']:.1f}-{s['end']:.1f} s | {s['set']} | {s['mood']} | {s['transition']} | "
                  f"{s['note']} | {mv} |")
    md += ["", "Fill beats (no `@word`) are small drift moves that keep a long hold alive.", "",
           "## Sound-off tags", "", "| Time | Tag | Where | Source |", "|---|---|---|---|"]
    md += [f"| {t['t']:.1f} s | {t['text']} | {t['note']} | {t['source']} |" for t in tags]
    md += ["", f"Caption accent words (optional color, one per sentence at most): {', '.join(accent_words)}", "",
           "## Sets", ""] + [f"- **{k}**: {v}" for k, v in SETS.items()]
    md += ["", "## Cast", ""] + [f"- **{n}**: {d}" for n, d in CAST]
    md += ["", "## Props", ""] + [f"- {p}" for p in PROPS]
    md += ["", "## Light by act", ""]
    for (sid, name), nxt in zip(ACTS, ACTS[1:] + [(None, None)]):
        moods = sorted({s["mood"] for s in shots if s["id"] >= sid and (nxt[0] is None or s["id"] < nxt[0])})
        md.append(f"- **{name}** (from {sid}): {', '.join(moods)}")
    (root / "PLAN.md").write_text("\n".join(md) + "\n", encoding="utf8")
    print("wrote", out, root / "plan.json", root / "PLAN.md")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "vo/timings.json", sys.argv[2] if len(sys.argv) > 2 else "src/plan.gen.ts")
