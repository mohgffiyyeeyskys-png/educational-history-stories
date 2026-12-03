"""Word timings of the real voice-over: forced alignment of vo/script.txt against the recording (pocketsphinx).

    ffmpeg -i vo/voice.mp3 -ac 1 -ar 16000 -sample_fmt s16 out/voice16k.wav
    python vo/align.py vo/script.txt out/voice16k.wav vo/timings.json
"""
import json
import re
import sys
import wave
from pathlib import Path

from pocketsphinx import Decoder

PRON = {"alex": "AE L IH K S", "alex's": "AE L IH K S IH Z", "shouldn't": "SH UH D AH N T",
        "building's": "B IH L D IH NG Z", "you're": "Y UH R"}


def main(script, wav, out):
    lines = [l for l in Path(script).read_text(encoding="utf8").splitlines() if l.strip()]
    toks = []  # (turn, original word)
    for n, line in enumerate(lines, start=1):
        toks += [(n, w) for w in line.split()]
    key = lambda w: re.sub(r"[^a-z']", "", w.lower().replace("’", "'")).strip("'") or "ah"
    words = [key(w) for _, w in toks]
    d = Decoder(lm=None, samprate=16000, loglevel="FATAL")
    for w in set(words):
        if d.lookup_word(w) is None:
            d.add_word(w, PRON.get(w, "AH"), True)
            print("added", w, PRON.get(w, "AH (unknown)"))
    d.set_align_text(" ".join(words))
    with wave.open(wav, "rb") as f:
        raw = f.readframes(f.getnframes())
    d.start_utt(); d.process_raw(raw, full_utt=True); d.end_utt()
    d.set_alignment()
    d.start_utt(); d.process_raw(raw, full_utt=True); d.end_utt()
    segs = [s for s in d.get_alignment() if s.name not in ("<s>", "</s>", "<sil>")]
    if len(segs) != len(toks):
        raise SystemExit(f"aligned {len(segs)} words, script has {len(toks)}")
    turns = {}
    for (n, w), s in zip(toks, segs):
        turns.setdefault(n, []).append({"w": w, "t": round(s.start / 100, 3), "end": round((s.start + s.duration) / 100, 3)})
    Path(out).write_text(json.dumps({"scratch": False, "source": "vo/voice.mp3, forced alignment",
                                     "turns": [{"turn": n, "words": ws} for n, ws in sorted(turns.items())]}, indent=1))
    print(f"{len(segs)} words aligned, {segs[0].start / 100:.2f}-{(segs[-1].start + segs[-1].duration) / 100:.2f} s -> {out}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
