"""Plan source for the Floor Zero Short: setups, camera beats, accents and tags anchored to WORDS of the voice-over,
never to seconds. Re-run after every VO change; the times move with the words.

    python plan/plan_src.py vo/timings.json

Writes plan.json (read by blender/build.py and blender/post.py) and PLAN.md, and prints the pacing report.
Targets for a Short (inkbeat-shorts SKILL.md): 56 +/- 4 beats/min, <= 35% fast frames, ~0 hard cuts,
sentence starts on a beat, fastest in the first 40%, the payoff calmer.
"""
import json
import re
import sys
from pathlib import Path

FPS = 30
LEAD = 0.2        # a move starts ~6 frames before its word
MOVE_DUR = 0.63   # ~19 frames, symmetric ease
FAST_DUR = {"PUNCH": 0.2, "WHIP": 0.3}
MAX_HOLD = {"hook": 1.4, "setup": 1.8, "reveal": 1.8, "twist": 1.7, "payoff": 2.2}  # longest gap before a fill beat
FILL_MOVES = ["ORBIT_R", "PUSH", "DOLLY_L", "PUSH", "ORBIT_L", "CRANE_UP"]

# ---- sets, acts and their light ---------------------------------------------------------------------------------
SETS = {
    "LOBBY": "an apartment building lobby at night: mailboxes, a potted plant, a bench, the elevator at the end",
    "CAB": "inside the elevator: brushed-metal walls, a handrail, the button panel, a floor display above the doors",
    "STREET": "floor zero: Alex's own city street, the same buildings in wrong colors, crowded with identical Alexes",
}
ACTS = [("S01", "hook"), ("S02", "setup"), ("S07", "reveal"), ("S09", "twist"), ("S11", "payoff")]

# ---- takes: (id, anchor (turn, word, nth), set, mood, transition in, lens / staging note) ----------------------
# 12 takes of ~4.4 s (animated-shorts-kit camera grammar): the camera travels inside a take and pushes in on words;
# short dissolves only where the place changes.
SHOTS = [
    ("S01", (1, "imagine", 1), "LOBBY", "night", "OPEN", "lobby at night, the elevator glowing at the end; push in, tilt to the floor dial"),
    ("S02", (2, "one", 1), "LOBBY", "night", "DISSOLVE-S", "Alex (straw boater, mustard vest) walks into the elevator; arc after him"),
    ("S03", (3, "he", 1), "CAB", "lamp", "DISSOLVE", "macro on the button panel: his finger presses 10"),
    ("S04", (4, "but", 1), "CAB", "lamp", "PUNCH-IN", "Alex medium; the down arrow lights; the lights flicker"),
    ("S05", (6, "then", 1), "CAB", "lamp", "PUNCH-IN", "macro on the floor dial: 1, a glitch, then 0"),
    ("S06", (7, "the", 1), "CAB", "lamp", "PUNCH-IN", "over his shoulder: the doors slide open, pale light spills in"),
    ("S07", (8, "outside", 1), "STREET", "zero", "PUSH-THROUGH", "through the doors: his city at night, in the wrong colors"),
    ("S08", (9, "every", 1), "STREET", "zero", "DISSOLVE-S", "the crowd: every walker is Alex; crane up to hundreds"),
    ("S09", (11, "one", 1), "STREET", "zero", "PUNCH-IN", "one Alex stops, looks up at the lens and whispers"),
    ("S10", (12, "then", 1), "STREET", "zero", "PUNCH-IN", "from the elevator: every Alex turns toward him"),
    ("S11", (13, "and", 1), "CAB", "zero", "DISSOLVE", "inside: the doors begin closing, Alex backs away in shock"),
    ("S12", (14, "hand", 1), "CAB", "zero", "MACRO-THROUGH", "macro: a hand in the gap, the same mustard sleeve and red wristband"),
]

# ---- beats: (turn, word, nth, move) ------------------------------------------------------------------------------
BEATS = [
    (1, "imagine", 1, "PUSH"), (1, "elevator", 1, "PUSH"), (1, "shouldn't", 1, "PUNCH"),
    (2, "one", 1, "CRANE_DOWN"), (2, "alex", 1, "PUSH"), (2, "elevator", 1, "PUSH"),
    (3, "he", 1, "MACRO"), (3, "pressed", 1, "PUSH"), (3, "ten", 1, "PUNCH"),
    (4, "but", 1, "PULL"), (4, "down", 1, "CRANE_DOWN"),
    (5, "lights", 1, "TILT_UP"), (5, "flickered", 1, "PUNCH"),
    (6, "then", 1, "PUSH"), (6, "screen", 1, "MACRO"), (6, "zero", 1, "PUNCH"),
    (7, "doors", 1, "PULL"), (7, "opened", 1, "PUSH"),
    (8, "outside", 1, "CRANE_UP"), (8, "city", 1, "PULL"), (8, "wrong", 1, "PUNCH"),
    (9, "every", 1, "ORBIT_R"), (9, "exactly", 1, "PUSH"), (9, "alex", 1, "PUNCH"),
    (10, "hundreds", 1, "CRANE_UP"), (10, "versions", 1, "PULL"), (10, "himself", 1, "PUSH"),
    (11, "one", 1, "PUSH"), (11, "suddenly", 1, "PUNCH"), (11, "you're", 1, "MACRO"),
    (11, "here", 1, "PUNCH"),
    (12, "then", 1, "PULL"), (12, "every", 1, "ORBIT_L"), (12, "turned", 1, "PUNCH"),
    (13, "and", 1, "PULL"), (13, "closing", 1, "PUSH"),
    (14, "but", 1, "PUSH"), (14, "shut", 1, "PUNCH"), (14, "hand", 1, "MACRO"),
    (15, "it", 1, "PUSH"), (15, "own", 1, "PUSH"),
]

# Optional accent color: at most one key word per sentence (captions stay all white unless an accent color is set).
ACCENT = {(6, "zero"), (8, "wrong"), (9, "alex"), (15, "hand")}

# Painted, unlit tags on the key objects: about one per 15 s. Here they are in-world screens and buttons.
TAGS = [
    (3, "ten", "10", "the lit floor button", "story"),
    (6, "zero", "0", "the floor display above the doors", "story"),
]

CAST = [
    ("Alex", "the kit's youngman: straw boater, slick dark hair, mustard vest over a cream shirt, navy trousers, "
             "plus a red wristband on his right wrist"),
    ("the other Alexes", "exact copies of Alex, a few hundred, instanced; same clothes, same red wristband"),
]
PROPS = [
    "elevator doors (two sliding panels)", "button panel with a lit 10", "floor display (counts 3, 2, 1, 0)",
    "handrail", "ceiling light panel", "mailboxes", "potted plant", "bench", "lobby lamp", "street lamps",
    "parked cars", "shop fronts with blank signs", "traffic light", "trees in planters",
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
    if not out.is_dir():
        raise SystemExit(f"{out} is not a folder: run this from the project folder")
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
    if shots[0]["set"] != "LOBBY":
        say("WARN the key object (the elevator) is not on screen in the first 2 s")
    print("\n".join(lines))

    # ---- outputs --------------------------------------------------------------------------------------------------
    rows = [[w["w"], round(w["t"], 3), round(w["end"], 3)] for w in words]
    gen_beats = [{k: b[k] for k in ("t", "move", "dur", "word", "shot")} for b in beats]
    root = out
    (root / "plan.json").write_text(json.dumps({"fps": FPS, "duration_s": round(total, 3), "scratch_timings": scratch,
                                                "shots": shots, "beats": gen_beats, "accent_words": accent_words,
                                                "tags": tags, "words": rows}, indent=1), encoding="utf8")

    md = ["# Plan: The Floor That Doesn't Exist (Short)", "",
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
    print("wrote", root / "plan.json", root / "PLAN.md")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "vo/timings.json", sys.argv[2] if len(sys.argv) > 2 else ".")
