"""usage: python3 sheet_fz.py <dir> <out.jpg> [cols] : label + tile the stills in <dir>"""
import sys, glob, os
from PIL import Image, ImageDraw
d, out = sys.argv[1], sys.argv[2]; cols = int(sys.argv[3]) if len(sys.argv) > 3 else 6
fs = sorted(glob.glob(os.path.join(d, 'f*.png')))
ims = [Image.open(f).convert('RGB') for f in fs]
w = 270; h = int(ims[0].height * w / ims[0].width)
rows = (len(ims) + cols - 1) // cols
S = Image.new('RGB', (cols * w, rows * (h + 22)), (20, 20, 20)); D = ImageDraw.Draw(S)
for i, (f, im) in enumerate(zip(fs, ims)):
    x, y = (i % cols) * w, (i // cols) * (h + 22)
    S.paste(im.resize((w, h)), (x, y + 22)); n = int(os.path.basename(f)[1:5]); D.text((x + 4, y + 4), f'{n}  {n/30:.2f}s', fill=(255, 255, 0))
S.save(out, quality=88)
