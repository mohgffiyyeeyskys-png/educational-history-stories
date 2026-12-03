"""usage: python3 scripts/finish_fz.py <raw.mp4> <out.mp4> : audio to -14 LUFS (true peak about -1.5 dB), video stream copied"""
import re, subprocess, sys
src, out = sys.argv[1], sys.argv[2]
def lufs(f):
    e = subprocess.run(['ffmpeg', '-hide_banner', '-i', f, '-af', 'ebur128=peak=true', '-f', 'null', '-'], capture_output=True, text=True).stderr
    return float(re.findall(r'I:\s+(-?[\d.]+) LUFS', e)[-1])
i0 = lufs(src)
af = f'loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000'
subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', src, '-map', '0:a', '-af', af, '-ac', '2', out + '.wav'], check=True)
g = -14.0 - lufs(out + '.wav')
subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', src, '-i', out + '.wav', '-map', '0:v', '-map', '1:a', '-c:v', 'copy',
                '-af', f'volume={g:.2f}dB,alimiter=limit=0.84:level=false', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', '-shortest', out], check=True)
subprocess.run(['rm', '-f', out + '.wav'])
print(f'in {i0:.1f} LUFS -> out {lufs(out):.1f} LUFS')
