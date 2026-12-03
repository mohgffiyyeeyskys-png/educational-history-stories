"""Post for the Floor Zero Short: frames -> captioned, mixed, loudness-normalised MP4.

  python -I post.py                                  # out/frames -> out/floor-zero.mp4 (1080x1920)
  python -I post.py --frames DIR --out preview.mp4 --allow-missing   # a preview from a partial render

- crossfades: each transition's handle frames (the outgoing take rendered past its cut) are mixed over the first
  frames of the incoming take, a = (k + 1) / (n + 1)
- captions: 1-3 words, white with a dark outline at 70 % of the height, accent words in mustard, timed to the
  voice's word timings in plan.json
- sound: vo/voice.mp3 plus a quiet bed (low hum in the lobby and cab, a cold drone on floor zero) about 14 dB
  under the voice, then EBU R128 loudness to -14 LUFS, true peak -1.5 dB
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FONT = ROOT.parent / "blender-kit/fonts/Poppins-ExtraBold.ttf"
FPS = 30
WHITE, OUTLINE, ACCENT = (255, 255, 255), (43, 41, 32), (242, 178, 52)


def norm(w):
    return re.sub(r"[^a-z0-9'-]", "", w.lower().replace("’", "'"))


def chunks(words, accents):
    """caption groups: break after punctuation, at most 3 words / 16 characters"""
    out, cur = [], []
    for w, t, e in words:
        cur.append((w, t, e))
        text = " ".join(x[0] for x in cur)
        if re.search(r"[.,!?…\"]$", w) or len(cur) == 3 or len(text) >= 14:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    groups = []
    for i, g in enumerate(out):
        t0 = g[0][1]
        t1 = out[i + 1][0][1] if i + 1 < len(out) else g[-1][2] + 0.6
        t1 = min(t1, g[-1][2] + 0.7)
        groups.append((t0, t1, [(re.sub(r"[\"“”]", "", w).upper(), norm(w) in accents) for w, _, _ in g]))
    return groups


def draw_caption(im, words, W, H, pop):
    d = ImageDraw.Draw(im)
    size = int(W * 0.085 * pop)
    font = ImageFont.truetype(str(FONT), size)
    stroke = max(2, int(size * 0.11))
    space = d.textlength(" ", font=font)
    widths = [d.textlength(w, font=font) for w, _ in words]
    total = sum(widths) + space * (len(words) - 1)
    lines = [list(range(len(words)))]
    if total > W * 0.86 and len(words) > 1:  # two lines
        lines = [list(range(len(words) - 1)), [len(words) - 1]]
    y = int(H * 0.70) - (len(lines) - 1) * size // 2
    for ln in lines:
        lw = sum(widths[i] for i in ln) + space * (len(ln) - 1)
        x = (W - lw) / 2
        for i in ln:
            w, acc = words[i]
            d.text((x, y), w, font=font, fill=ACCENT if acc else WHITE, stroke_width=stroke, stroke_fill=OUTLINE,
                   anchor="lm")
            x += widths[i] + space
        y += int(size * 1.08)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", default=str(ROOT / "out/frames"))
    ap.add_argument("--plan", default=str(ROOT / "plan.json"))
    ap.add_argument("--voice", default=str(ROOT / "vo/voice.mp3"))
    ap.add_argument("--out", default=str(ROOT / "out/floor-zero.mp4"))
    ap.add_argument("--allow-missing", action="store_true", help="hold the last rendered frame over gaps")
    ap.add_argument("--no-captions", action="store_true")
    ap.add_argument("--crf", type=int, default=17)
    args = ap.parse_args(sys.argv[1:])

    plan = json.loads(Path(args.plan).read_text())
    fr = Path(args.frames)
    n = int(round(plan["duration_s"] * FPS))
    handles = json.loads((fr / "handles.json").read_text()) if (fr / "handles.json").exists() else []
    hmap = {h["main"]: h for h in handles}
    accents = {norm(a) for a in plan.get("accent_words", [])}
    groups = chunks(plan["words"], accents)

    first = next((fr / "main" / f"{f:04d}.png" for f in range(1, n + 1) if (fr / "main" / f"{f:04d}.png").exists()),
                 None)
    if first is None:
        sys.exit("no frames rendered yet")
    W, H = Image.open(first).size
    W2, H2 = W - W % 2, H - H % 2

    # sound first: voice + bed, loudness-normalised
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    wav = out.with_suffix(".mix.wav")
    dur = plan["duration_s"]
    zero_t = next(s["t"] for s in plan["shots"] if s["id"] == "S06") + 1.0
    bed = (f"anoisesrc=color=brown:amplitude=0.5:duration={dur}:seed=3,lowpass=f=220,highpass=f=35,"
           f"volume=0.22[hum];"
           f"sine=frequency=55:duration={dur},volume='0.05*gte(t,{zero_t})':eval=frame[drone1];"
           f"sine=frequency=82.4:duration={dur},volume='0.035*gte(t,{zero_t})':eval=frame,"
           f"tremolo=f=0.3:d=0.6[drone2];"
           f"[hum][drone1][drone2]amix=inputs=3:normalize=0,afade=t=in:d=0.8,afade=t=out:st={dur - 1.2}:d=1.2[bed];"
           f"[0:a]aresample=48000,pan=mono|c0=c0[v];"
           f"[v][bed]amix=inputs=2:weights='1 0.2':normalize=0,apad,atrim=0:{dur},"
           f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[a]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", args.voice, "-filter_complex", bed, "-map", "[a]",
                    "-ac", "2", str(wav)], check=True)
    # one-pass loudnorm lands within ~1 LU: measure and trim the gain to -14 LUFS exactly
    meas = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(wav), "-af", "ebur128=peak=true", "-f", "null", "-"],
                          capture_output=True, text=True).stderr
    i_lufs = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", meas)[-1])
    gain = -14.0 - i_lufs
    wav2 = out.with_suffix(".mix2.wav")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-af",
                    f"volume={gain:.2f}dB,alimiter=limit=0.84:level=false", str(wav2)], check=True)
    wav2.replace(wav)

    enc = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W2}x{H2}", "-r",
         str(FPS), "-i", "-", "-i", str(wav), "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "slow",
         "-crf", str(args.crf), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
         "-shortest", str(out)], stdin=subprocess.PIPE)
    last = np.asarray(Image.open(first).convert("RGB"), dtype=np.float32) if args.allow_missing else None
    missing = 0
    for f in range(1, n + 1):
        t = (f - 1) / FPS
        p = fr / "main" / f"{f:04d}.png"
        if p.exists():
            a = np.asarray(Image.open(p).convert("RGB"), dtype=np.float32)
            h = hmap.get(f)
            if h:
                hp = fr / "handles" / f"{h['into']}_{h['k']:02d}.png"
                if hp.exists():
                    b = np.asarray(Image.open(hp).convert("RGB"), dtype=np.float32)
                    k = (h["k"] + 1) / (h["len"] + 1)
                    a = b * (1 - k) + a * k
                elif not args.allow_missing:
                    sys.exit(f"missing handle {hp}")
            last = a
        else:
            if not args.allow_missing or last is None:
                sys.exit(f"missing frame {p}")
            missing += 1
            a = last
        im = Image.fromarray(np.clip(a + 0.5, 0, 255).astype(np.uint8))
        if not args.no_captions:
            for t0, t1, words in groups:
                if t0 <= t < t1:
                    pop = 1.0 + 0.12 * max(0.0, 1 - (t - t0) / 0.12)  # a quick pop on entry
                    draw_caption(im, words, W, H, pop)
                    break
        if (W2, H2) != (W, H):
            im = im.crop((0, 0, W2, H2))
        enc.stdin.write(im.tobytes())
    enc.stdin.close()
    enc.wait()
    wav.unlink(missing_ok=True)
    print(f"wrote {out} ({n} frames, {missing} held)")


if __name__ == "__main__":
    main()
