#!/bin/bash
# Restart-safe full render: muted video in 150-frame chunks (finished chunks are skipped), then one audio mix + concat.
#   bash scripts/render_chunks_fz.sh        -> out/fz/chunks/c_XXXX.mp4, then out/fz/floor-zero.mp4
cd "$(dirname "$0")/.."
export VIDEO=02_floor_zero REMOTION_LOOK=full
BR=/opt/pw-browsers/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell
N=1518; C=150; mkdir -p out/fz/chunks
for ((a=0; a<N; a+=C)); do
  b=$((a+C-1)); [ $b -ge $N ] && b=$((N-1)); f=out/fz/chunks/c_$(printf %04d $a).mp4
  [ -s "$f" ] && continue
  echo "chunk $a-$b $(date +%H:%M:%S)"
  npx remotion render src/index.ts Video "$f.tmp.mp4" --frames=$a-$b --muted --browser-executable=$BR --gl=swangle --concurrency=3 --crf=17 --log=error >/dev/null 2>out/fz/chunks/err_$a.log \
    && mv "$f.tmp.mp4" "$f" || { echo "chunk $a failed"; exit 1; }
done
echo "all chunks $(date +%H:%M:%S)"
ls out/fz/chunks/c_*.mp4 | sed "s#^out/fz/chunks/#file '#; s#\$#'#" > out/fz/chunks/list.txt
ffmpeg -y -loglevel error -f concat -safe 0 -i out/fz/chunks/list.txt -c copy out/fz/video_only.mp4
# audio: voice + quiet bed (bed already 14 dB down), 50.6 s
ffmpeg -y -loglevel error -i public/fz/voice.mp3 -i public/fz/bed.mp3 -filter_complex "[0:a]aresample=48000,pan=stereo|c0=c0|c1=c0,apad[v];[1:a]aresample=48000[b];[v][b]amix=inputs=2:normalize=0:duration=longest,atrim=0:50.6[a]" -map "[a]" -c:a aac -b:a 256k out/fz/mix.m4a
ffmpeg -y -loglevel error -i out/fz/video_only.mp4 -i out/fz/mix.m4a -map 0:v -map 1:a -c copy -shortest out/fz/floor-zero_raw.mp4
python3 scripts/finish_fz.py out/fz/floor-zero_raw.mp4 out/fz/floor-zero.mp4
echo "DONE $(date +%H:%M:%S)"
