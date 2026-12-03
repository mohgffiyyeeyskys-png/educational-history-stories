"""Cut-out characters in the animated-shorts-kit style, for Blender.

Every body part is painted once (PIL, 3x supersampled) into its own RGBA card with the ink baked in, heavier on the
lower-right edge, and mounted on an alpha-cut plane. A character is a 2D puppet: every joint rotates in the card
plane (about local Y). Three views (front, side, back); a hero picks the view per frame from the camera, a crowd
uses one view per instance source. Numbers follow the kit (code/src/engine/chars_full/charparts.ts):
skeleton SK, head radii 0.258 x 0.252 m, ink #2b2920 ~2.8 % of head width, white faces #fdf9f6, stick limbs.
"""
import math
from pathlib import Path

import bpy
import numpy as np
from PIL import Image, ImageDraw

INK = (0x2b, 0x29, 0x20)
FACE = (0xfd, 0xf9, 0xf6)
SHADE = (0xe6, 0xdf, 0xd8)        # warm grey shade on the ball heads (not purple)
LIMB = (0x3a, 0x2a, 0x2c)
SK = dict(T=0.18, S=0.18, FH=0.035, HX=0.06, NECK=0.49, HC=0.205, SX=0.135, SY=0.375, UA=0.215, FA=0.20, RX=0.258,
          RY=0.252, TOP=0.56, BOT=0.075)
OUT = 0.0135                      # main outline (m)
LIMB_INK = 0.0105
SS = 3                            # supersampling
CACHE = Path(__import__("os").environ.get("CUTOUT_CACHE", "/tmp/cutout_cards"))


def hx(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


YOUNGMAN = dict(hair="#2a1f1a", hat="boater", hatCol="#e8c878", hatBand="#d0532f", main="#f2b234",
                second="#f4ead6", accent="#2f6f73", pants="#384a6b", shoe="#3a2620", band="#c8322a",
                shape=dict(w=1.0, h=1.0, jaw=-0.03, sq=2.2, sk=0.04, lean=-0.022, tilt=-0.2))


class Card:
    """a canvas in metres: x right, y up, origin at the part's pivot"""

    def __init__(self, x0, y0, x1, y1, ppm=900):
        self.x0, self.y0, self.x1, self.y1, self.ppm = x0, y0, x1, y1, ppm * SS
        self.W = max(4, int(round((x1 - x0) * self.ppm)))
        self.H = max(4, int(round((y1 - y0) * self.ppm)))
        self.im = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        self.g = ImageDraw.Draw(self.im, "RGBA")

    def P(self, x, y):
        return ((x - self.x0) * self.ppm, (self.y1 - y) * self.ppm)

    def poly(self, pts, fill, dx=0.0, dy=0.0):
        self.g.polygon([self.P(x + dx, y + dy) for x, y in pts], fill=fill + (255,) if len(fill) == 3 else fill)

    def ink_poly(self, pts, fill, w=OUT, heavy=True):
        """ink under the fill: a thin even rim + the same shape dropped to the lower right (brush weight)"""
        q = [self.P(x, y) for x, y in pts]
        self.g.line(q + [q[0]], fill=INK + (255,), width=max(1, int(w * self.ppm)), joint="curve")
        if heavy:
            self.poly(pts, INK, 0.45 * w, -0.6 * w)
            self.g.line([self.P(x + 0.45 * w, y - 0.6 * w) for x, y in pts] + [self.P(pts[0][0] + 0.45 * w,
                                                                                         pts[0][1] - 0.6 * w)],
                        fill=INK + (255,), width=max(1, int(w * self.ppm)), joint="curve")
        self.poly(pts, fill)

    def ellipse(self, cx, cy, rx, ry, fill):
        a, b = self.P(cx - rx, cy + ry), self.P(cx + rx, cy - ry)
        self.g.ellipse((a[0], a[1], b[0], b[1]), fill=fill + (255,) if len(fill) == 3 else fill)

    def brush(self, p0, p1, w0, wm, w1, col=INK, bend=0.0, n=24):
        """a tapered brush stroke from p0 to p1 (widths at start, ~42 %, end), bent sideways by `bend` m"""
        (x0, y0), (x1, y1) = p0, p1
        dx, dy = x1 - x0, y1 - y0
        L = math.hypot(dx, dy) or 1e-6
        nx, ny = -dy / L, dx / L
        left, right = [], []
        for i in range(n + 1):
            u = i / n
            w = (w0 + (wm - w0) * (u / 0.42)) if u < 0.42 else (wm + (w1 - wm) * ((u - 0.42) / 0.58))
            b = bend * math.sin(math.pi * u)
            cx, cy = x0 + dx * u + nx * b, y0 + dy * u + ny * b
            left.append((cx + nx * w / 2, cy + ny * w / 2))
            right.append((cx - nx * w / 2, cy - ny * w / 2))
        self.poly(left + right[::-1], col)

    def save(self, key):
        CACHE.mkdir(parents=True, exist_ok=True)
        im = self.im.resize((max(1, self.W // SS), max(1, self.H // SS)), Image.LANCZOS)
        p = CACHE / f"{key}.png"
        im.save(p)
        return p


def head_pts(sh, n=72, rx=SK["RX"], ry=SK["RY"]):
    pts = []
    e = 2.0 / sh["sq"]
    for i in range(n):
        a = 2 * math.pi * i / n
        c, s = math.cos(a), math.sin(a)
        x = rx * sh["w"] * math.copysign(abs(c) ** e, c)
        y = ry * sh["h"] * math.copysign(abs(s) ** e, s)
        if y < 0:
            x *= 1 + sh["jaw"] * (-y / ry)
        x += sh["sk"] * y
        pts.append((x, y))
    return pts


def shade_ball(card, pts, light=(-0.35, 0.45)):
    """ball shading: white middle, soft warm-grey falloff to the edge away from the light (and the chin)"""
    mask = Image.new("L", card.im.size, 0)
    ImageDraw.Draw(mask).polygon([card.P(x, y) for x, y in pts], fill=255)
    m = np.asarray(mask, dtype=np.float32) / 255.0
    H, W = m.shape
    xs = (np.arange(W) / card.ppm + card.x0)[None, :]
    ys = (card.y1 - np.arange(H) / card.ppm)[:, None]
    lx, ly = light
    d = np.sqrt(((xs - lx * SK["RX"] * 0.6) / (SK["RX"] * 1.15)) ** 2 + ((ys - ly * SK["RY"] * 0.6) / (SK["RY"] * 1.15)) ** 2)
    k = np.clip((d - 0.55) / 0.5, 0, 1) ** 1.5 * 0.9
    a = np.asarray(card.im, dtype=np.float32).copy()
    face = np.array(FACE, np.float32)
    shade = np.array(SHADE, np.float32)
    col = face[None, None, :] * (1 - k[..., None]) + shade[None, None, :] * k[..., None]
    sel = (m > 0.5) & (np.abs(a[..., :3] - face[None, None, :]).sum(-1) < 6)
    a[..., :3][sel] = col[sel]
    card.im = Image.fromarray(a.astype(np.uint8), "RGBA")
    card.g = ImageDraw.Draw(card.im)


# ---------------------------------------------------------------------------------------------------------------
# heads: front (3/4 resting turn), back, side; expressions
# ---------------------------------------------------------------------------------------------------------------
def paint_head(L, view, expr="neutral", turn=0.22, look_up=0.0):
    sh = L["shape"]
    rx, ry = SK["RX"], SK["RY"]
    c = Card(-rx * 1.5, -ry * 1.35, rx * 1.5, ry * 1.45, ppm=1100)
    pts = head_pts(sh)
    if view == "side":
        pts = [(x * 0.92 - 0.02, y) for x, y in pts]
    c.ink_poly(pts, FACE)
    shade_ball(c, pts)
    hair = hx(L["hair"])
    # hair: a slick helmet with an off-centre part notch; under the boater only a band shows
    hl = []
    if view == "back":
        for i in range(41):
            x = -rx * 1.02 + 2.04 * rx * i / 40
            hl.append((x, -0.38 * ry + 0.08 * ry * (x / rx) ** 2))
        cap = [(x, y) for x, y in pts if y > -0.42 * ry]
        _hair_layer(c, pts, lambda yy, xx: yy > -0.38 * ry + 0.08 * ry * (xx / rx) ** 2, hair)
        # short nape point
        c.poly([(-0.05, -0.38 * ry), (0.05, -0.38 * ry), (0.0, -0.52 * ry)], hair)
    elif view == "side":
        # cap over the crown, sweeping down the back of the skull to a rounded nape (the face looks to +x)
        _hair_layer(c, pts, lambda yy, xx: yy > 0.32 * ry - 0.82 * ry * min(1.0, max(0.0, -xx / rx + 0.05)) ** 1.6,
                    hair)
        c.poly([(-0.035, 0.3 * ry), (0.005, 0.3 * ry), (-0.03, 0.1 * ry)], hair)  # short pointed sideburn
    else:
        tx = turn * 0.16
        _hair_layer(c, pts, lambda yy, xx: yy > 0.36 * ry + 0.12 * ry * ((xx - tx) / rx) ** 2
                    - 0.12 * ry * max(0.0, 1 - abs(xx - (-0.3 * rx + tx)) / (0.07 * rx)), hair)
    if view in ("front", "side"):
        _face(c, view, expr, turn, look_up)
    return c


def _hair_layer(c, pts, inside, col):
    mask = Image.new("L", c.im.size, 0)
    ImageDraw.Draw(mask).polygon([c.P(x, y) for x, y in pts], fill=255)
    m = np.asarray(mask) > 127
    H, W = m.shape
    xs = (np.arange(W) / c.ppm + c.x0)
    ys = (c.y1 - np.arange(H) / c.ppm)
    X, Y = np.meshgrid(xs, ys)
    hv = np.vectorize(inside)(Y[::4, ::4], X[::4, ::4])
    hv = np.repeat(np.repeat(hv, 4, 0), 4, 1)[:H, :W]
    sel = m & hv
    a = np.asarray(c.im).copy()
    a[sel, :3] = col
    # an ink edge along the hairline (2 px dilation of the boundary)
    edge = sel & ~(np.roll(sel, 3, 0) & np.roll(sel, -3, 0) & np.roll(sel, 3, 1) & np.roll(sel, -3, 1))
    edge &= m
    a[edge, :3] = INK
    c.im = Image.fromarray(a, "RGBA")
    c.g = ImageDraw.Draw(c.im)


def _face(c, view, expr, turn, look_up):
    rx, ry = SK["RX"], SK["RY"]
    if view == "side":
        cx, comp, eyes = 0.13 * rx + 0.6 * rx, 0.55, [0.0]
    else:
        cx, comp, eyes = turn * 0.16, 1 - 0.22 * turn / 0.22 * 0.5, [-1, 1]
    up = 0.05 * look_up
    big = expr in ("shock",)
    for s in eyes:
        ex = cx + s * 0.078 * comp
        ey = 0.02 + up
        w, h = (0.024, 0.036) if not big else (0.034, 0.05)
        if view == "side":
            ex = cx + 0.02
        ew = w * comp if view != "side" else w * 0.8
        if not big:  # tall black oval with the top third cut flat by the upper lid, tilted down to the nose
            pts = []
            for i in range(33):
                a = 2 * math.pi * i / 32
                x, y = ex + ew * math.cos(a), ey + h * math.sin(a)
                cut = ey + h * 0.38 + (-s * 0.004) * ((x - ex) / ew)
                pts.append((x, min(y, cut)))
            c.poly(pts, INK)
            c.brush((ex - ew * 1.35, ey + h * 0.4 + s * 0.004), (ex + ew * 1.35, ey + h * 0.4 - s * 0.004),
                    0.007, 0.01, 0.005)
        else:
            c.ellipse(ex, ey, ew, h, INK)
            c.ellipse(ex - w * 0.3, ey + h * 0.35, w * 0.28, h * 0.22, FACE)
        # wedge brows: blunt inner end, tapering out
        inner = (ex - s * 0.03 if view != "side" else ex - 0.02)
        outer = ex + s * 0.07 if view != "side" else ex + 0.05
        by = 0.066 + 0.03 + up + (0.012 if expr in ("worried", "shock") else 0.0)
        tilt_in = -0.008 if expr == "neutral" else 0.014
        if view == "side":
            c.brush((inner, by + tilt_in), (outer, by), 0.026, 0.02, 0.006)
        else:
            c.brush((inner, by + tilt_in), (outer, by), 0.029, 0.021, 0.006)
    my = -0.075 + up * 0.6
    mx = cx + (0.035 if view == "side" else 0.0)
    if expr == "shock":
        c.ellipse(mx, my - 0.01, 0.026, 0.034, INK)
        c.ellipse(mx, my - 0.02, 0.016, 0.016, hx("#a8443a"))
    elif expr == "whisper":
        c.ellipse(mx, my, 0.014, 0.012, INK)
    elif expr == "worried":
        c.brush((mx - 0.026, my - 0.008), (mx + 0.026, my - 0.008), 0.004, 0.011, 0.004, bend=0.012)
    else:
        c.brush((mx - 0.028, my + 0.002), (mx + 0.03, my + 0.008), 0.004, 0.011, 0.004, bend=-0.004)


def paint_boater(L, view):
    straw, band = hx(L["hatCol"]), hx(L["hatBand"])
    c = Card(-0.4, -0.06, 0.4, 0.2, ppm=1100)
    if view == "side":
        c.ink_poly([(-0.36, 0.0), (0.36, 0.02), (0.38, 0.045), (-0.34, 0.03)], straw, w=0.011)
        c.ink_poly([(-0.17, 0.03), (0.17, 0.035), (0.15, 0.15), (-0.15, 0.148)], straw, w=0.012)
    else:
        brim = [(-0.33, 0.03), (-0.2, -0.01), (0.0, -0.022), (0.2, -0.01), (0.33, 0.03), (0.2, 0.025), (0.0, 0.03),
                (-0.2, 0.025)]
        c.ink_poly([(-0.2, 0.02), (0.2, 0.02), (0.17, 0.15), (-0.17, 0.15)], straw, w=0.012)
        c.ink_poly(brim, straw, w=0.011)
    c.poly([(-0.195, 0.03), (0.195, 0.03), (0.19, 0.065), (-0.19, 0.065)] if view != "side" else
           [(-0.165, 0.04), (0.165, 0.045), (0.163, 0.075), (-0.163, 0.07)], band)
    for k in range(5):  # straw weave strokes, thin
        y = 0.085 + 0.013 * k
        c.brush((-0.15, y), (0.15, y), 0.0015, 0.003, 0.0015, col=hx("#c8a858"))
    return c


def sack_pts(top, bot, t, m, my, b, us, ub, hem, lean, fr, bk, N=48):
    """the kit's body silhouette (charparts.ts sackPts) in y-up metres: elliptical shoulders, widest at `my`,
    rounded hem corners; side view bulges at the front (+x) and is flatter at the back"""
    h = top - bot

    def side(sg):
        out = []
        for i in range(N + 1):
            u = i / N
            if u < my:
                w = t + (m - t) * math.sin(u / my * math.pi / 2)
            else:
                w = m + (b - m) * (1 - math.cos((u - my) / (1 - my) * math.pi / 2))
            rs, rb = min(us * h, w), min(ub * h, w)
            if u < us:
                w -= rs * (1 - math.sqrt(max(0.0, 1 - (1 - u / us) ** 2)))
            if u > 1 - ub:
                w -= rb * (1 - math.sqrt(max(0.0, 1 - ((u - 1 + ub) / ub) ** 2)))
            w = max(0.0, w)
            bump = math.sin(math.pi * min(1.0, u / 0.95)) ** 1.5
            w *= (1 + fr * bump) if sg > 0 else (1 - bk * bump)
            out.append((sg * w + lean * (1 - u), top - u * h))
        return out

    R, Lf = side(1), side(-1)[::-1]
    hm = [(R[N][0] + (Lf[0][0] - R[N][0]) * (i / 8), bot - hem * math.sin(math.pi * i / 8)) for i in range(1, 8)]
    return R + hm + Lf


def paint_body(L, view):
    """vest outfit as in the kit: cream shirt, mustard knit vest (V-neck, three buttons), teal bow tie, trousers band
    with a belt; long-capsule silhouette 16 % narrower than the old rig"""
    sh = L["shape"]
    main, second, acc, pants = hx(L["main"]), hx(L["second"]), hx(L["accent"]), hx(L["pants"])
    top, bot = SK["TOP"], -SK["BOT"]
    side, back = view == "side", view == "back"
    wd = 0.84 * L.get("wide", 1.0)
    wt, wb = (0.27 * wd, 0.31 * wd) if side else (0.36 * wd, 0.41 * wd)
    ln = sh["lean"] if view == "front" else (-sh["lean"] if back else 0.012)
    pts = sack_pts(top, bot, wt / 2 * 0.98, wb / 2 * 1.02, 0.58, wb / 2 * 0.9, 0.26, 0.16, 0.004, ln,
                   0.1 if side else 0.0, 0.07 if side else 0.0)
    c = Card(-0.3, bot - 0.06, 0.3, top + 0.06, ppm=900)
    c.ink_poly(pts, second)
    k = Card(c.x0, c.y0, c.x1, c.y1, ppm=900)           # details, clipped to the silhouette
    thin = 0.0075
    if back:
        vest = [(-0.5, top - 0.06), (0.5, top - 0.06), (0.5, 0.075), (-0.5, 0.075)]
    elif side:
        vest = [(-0.5, top - 0.06), (0.06, top - 0.05), (0.13, top - 0.2), (0.5, top - 0.2), (0.5, 0.075), (-0.5, 0.075)]
    else:
        vest = [(-0.5, top - 0.06), (-0.07, top - 0.04), (0.0, top - 0.21), (0.07, top - 0.04), (0.5, top - 0.06),
                (0.5, 0.07), (0.05, 0.07), (0.0, 0.04), (-0.05, 0.07), (-0.5, 0.07)]
    k.ink_poly(vest, main, w=thin, heavy=False)
    x = -0.3
    while x < 0.3:                                       # knit ribbing
        k.poly([(x - 0.0015, top), (x + 0.0015, top), (x + 0.0015, 0.075), (x - 0.0015, 0.075)], INK + (18,))
        x += 0.022
    k.poly([(-0.5, 0.075), (0.5, 0.075), (0.5, bot - 0.1), (-0.5, bot - 0.1)], pants)
    k.poly([(-0.5, 0.079), (0.5, 0.079), (0.5, 0.071), (-0.5, 0.071)], INK)
    k.poly([(-0.5, 0.068), (0.5, 0.068), (0.5, 0.052), (-0.5, 0.052)], hx("#5a3a24"))   # belt
    if not back:
        bx = 0.1 if side else 0.0
        k.poly([(bx - 0.014, 0.069), (bx + 0.014, 0.069), (bx + 0.014, 0.051), (bx - 0.014, 0.051)], hx("#e8c060"))
        bx = 0.115 if side else 0.0
        if not side:
            for y in (top - 0.26, top - 0.33, top - 0.4):
                k.ellipse(0.0, y, 0.013, 0.013, INK)
                k.ellipse(0.0, y, 0.009, 0.009, second)
        y0 = top - 0.045
        for sg in (-1, 1):
            tri = [(bx, y0), (bx + sg * 0.05, y0 + 0.025), (bx + sg * 0.05, y0 - 0.03)]
            k.ink_poly(tri, acc, w=0.006, heavy=False)
        k.ellipse(bx, y0 - 0.002, 0.016, 0.016, INK)
        k.ellipse(bx, y0 - 0.002, 0.012, 0.012, acc)
    mask = Image.new("L", c.im.size, 0)
    ImageDraw.Draw(mask).polygon([c.P(x, y) for x, y in pts], fill=255)
    c.im.paste(k.im, (0, 0), Image.composite(k.im.getchannel("A"), Image.new("L", mask.size, 0), mask))
    # the outline again on top so the clipped details sit inside it
    q = [c.P(x, y) for x, y in pts]
    c.g.line(q + [q[0]], fill=INK + (255,), width=max(1, int(0.6 * OUT * c.ppm)), joint="curve")
    return c


def paint_limb(kind, length, col, band=None):
    w0, w1 = {"leg": (0.032, 0.028), "shin": (0.028, 0.023), "arm": (0.027, 0.023), "fore": (0.023, 0.019)}[kind]
    c = Card(-0.05, -length - 0.03, 0.05, 0.03, ppm=900)
    pts = [(-w0 / 2, 0.012), (w0 / 2, 0.012), (w1 / 2, -length), (-w1 / 2, -length)]
    c.ink_poly(pts, col, w=LIMB_INK, heavy=False)
    if band:
        y = -length + 0.035
        c.ink_poly([(-w1 / 2 - 0.008, y + 0.014), (w1 / 2 + 0.008, y + 0.014), (w1 / 2 + 0.008, y - 0.014),
                    (-w1 / 2 - 0.008, y - 0.014)], band, w=0.006, heavy=False)
    return c


def paint_hand():
    c = Card(-0.05, -0.05, 0.05, 0.05, ppm=1100)
    pts = [(0.031 * math.cos(2 * math.pi * i / 40), 0.033 * math.sin(2 * math.pi * i / 40)) for i in range(40)]
    c.ink_poly(pts, FACE, w=LIMB_INK)
    return c


def paint_shoe(L, view):
    col = hx(L["shoe"])
    c = Card(-0.1, -0.05, 0.13, 0.05, ppm=900)
    if view == "side":
        pts = [(-0.035, 0.012), (0.03, 0.012), (0.085, 0.0), (0.1, -0.012), (0.09, -0.028), (-0.035, -0.028)]
    else:
        pts = [(-0.028, 0.012), (0.028, 0.012), (0.038, -0.028), (-0.038, -0.028)]
    c.ink_poly(pts, col, w=LIMB_INK)
    return c


# ---------------------------------------------------------------------------------------------------------------
# mounting cards in Blender
# ---------------------------------------------------------------------------------------------------------------
_CARD_MESH = {}
_MATS = {}
_FACE_GROUP = {}


def face_group():
    """one shared node group: 'unlit' amount for faces and hands, keyed globally (flicker, night)"""
    if "g" in _FACE_GROUP:
        return _FACE_GROUP["g"]
    g = bpy.data.node_groups.new("FaceLight", "ShaderNodeTree")
    v = g.nodes.new("ShaderNodeValue")
    v.name = "Unlit"
    v.outputs[0].default_value = 1.0
    try:
        g.interface.new_socket("Unlit", in_out="OUTPUT", socket_type="NodeSocketFloat")
    except AttributeError:
        g.outputs.new("NodeSocketFloat", "Unlit")
    out = g.nodes.new("NodeGroupOutput")
    g.links.new(v.outputs[0], out.inputs[0])
    _FACE_GROUP["g"] = g
    return g


def card_material(path, unlit=False):
    key = (str(path), unlit)
    if key in _MATS:
        return _MATS[key]
    m = bpy.data.materials.new(Path(path).stem + ("_u" if unlit else ""))
    m.use_nodes = True
    try:
        m.blend_method = "CLIP"
    except (AttributeError, TypeError):
        pass
    nt = m.node_tree
    for n in list(nt.nodes):
        if n.type != "OUTPUT_MATERIAL":
            nt.nodes.remove(n)
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(path))
    tex.interpolation = "Cubic"
    tex.extension = "CLIP"
    dif = nt.nodes.new("ShaderNodeBsdfDiffuse")
    nt.links.new(tex.outputs["Color"], dif.inputs["Color"])
    surf = dif.outputs[0]
    if unlit:
        em = nt.nodes.new("ShaderNodeEmission")
        nt.links.new(tex.outputs["Color"], em.inputs["Color"])
        grp = nt.nodes.new("ShaderNodeGroup")
        grp.node_tree = face_group()
        mul = nt.nodes.new("ShaderNodeMath")
        mul.operation = "MULTIPLY"
        mul.inputs[1].default_value = 0.8          # faces keep 20 % of the scene light (kit rule)
        nt.links.new(grp.outputs[0], mul.inputs[0])
        mix0 = nt.nodes.new("ShaderNodeMixShader")
        nt.links.new(mul.outputs[0], mix0.inputs[0])
        nt.links.new(dif.outputs[0], mix0.inputs[1])
        nt.links.new(em.outputs[0], mix0.inputs[2])
        surf = mix0.outputs[0]
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(tex.outputs["Alpha"], mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(surf, mix.inputs[2])
    nt.links.new(mix.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    _MATS[key] = m
    return m


def mount(card, key, name, parent, coll, unlit=False, depth=0.0, flip=False):
    """a plane in the local XZ plane (facing -Y), pivot at the card's origin"""
    path = card.save(key)
    me = bpy.data.meshes.new(f"card_{key}")
    x0, x1, y0, y1 = card.x0, card.x1, card.y0, card.y1
    me.from_pydata([(x0, 0, y0), (x1, 0, y0), (x1, 0, y1), (x0, 0, y1)], [], [(0, 1, 2, 3)])
    uv = me.uv_layers.new()
    for i, (u, v) in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))):
        uv.data[i].uv = (u, v)
    me.materials.append(card_material(path, unlit))
    o = bpy.data.objects.new(name, me)
    coll.objects.link(o)
    o.parent = parent
    o.location = (0, depth, 0)
    if flip:
        o.scale = (-1, 1, 1)
    o.visible_shadow = True
    return o


def _empty(name, loc, parent, coll):
    e = bpy.data.objects.new(name, None)
    coll.objects.link(e)
    e.parent = parent
    e.location = loc
    e.empty_display_size = 0.05
    return e


def puppet(name, L, view, coll, exprs=("neutral",), looks=(0.0,), key_prefix=None, wrist_band=True):
    """one view of a cut-out character; returns a dict of pivots. Front faces -Y; side faces +X."""
    kp = key_prefix or f"ym_{view}"
    root = _empty(f"{name}", (0, 0, 0), None, coll)
    hip_h = SK["T"] + SK["S"] + SK["FH"]
    body = _empty(f"{name}_body", (0, 0, hip_h), root, coll)
    P = {"root": root, "body": body, "view": view, "name": name, "faces": {}}
    side = view == "side"
    # depth order (local -Y is toward the viewer): far arm/leg behind, near in front
    dz = {"far": 0.02, "body": 0.0, "head": -0.012, "hat": -0.016, "near": -0.024}
    pants, limb = hx(L["pants"]), LIMB
    band = hx(L["band"]) if wrist_band else None
    hand_c = paint_hand()
    for s, sidek in ((-1, "a"), (1, "b")):
        layer = ("far" if s < 0 else "near") if side else "near"
        hxp = 0.0 if side else s * SK["HX"]
        hp = _empty(f"{name}_hip{sidek}", (hxp, dz[layer] + 0.004 * s, 0), body, coll)
        mount(paint_limb("leg", SK["T"], pants), f"{kp}_thigh", f"{name}_thigh{sidek}", hp, coll)
        kn = _empty(f"{name}_knee{sidek}", (0, 0, -SK["T"]), hp, coll)
        mount(paint_limb("shin", SK["S"], pants), f"{kp}_shin", f"{name}_shin{sidek}", kn, coll)
        ft = _empty(f"{name}_foot{sidek}", (0, -0.001, -SK["S"] - SK["FH"] + 0.012), kn, coll)
        mount(paint_shoe(L, "side" if side else "front"), f"{kp}_shoe", f"{name}_shoe{sidek}", ft, coll)
        sx = 0.0 if side else s * SK["SX"]
        sh = _empty(f"{name}_sh{sidek}", (sx, dz[layer] - 0.006 * (s if side else 0), SK["SY"]), body, coll)
        mount(paint_limb("arm", SK["UA"], limb), f"{kp}_upper", f"{name}_ua{sidek}", sh, coll)
        el = _empty(f"{name}_el{sidek}", (0, 0, -SK["UA"]), sh, coll)
        b = band if (sidek == "b") else None
        mount(paint_limb("fore", SK["FA"], limb, b), f"{kp}_fore{'_band' if b else ''}", f"{name}_fa{sidek}", el,
              coll)
        hd = _empty(f"{name}_hand{sidek}", (0, -0.004, -SK["FA"] - 0.01), el, coll)
        mount(hand_c, f"{kp}_hand", f"{name}_handc{sidek}", hd, coll, unlit=True)
        P[f"hip{sidek}"], P[f"knee{sidek}"], P[f"sh{sidek}"], P[f"el{sidek}"], P[f"hand{sidek}"] = hp, kn, sh, el, hd
    mount(paint_body(L, view), f"{kp}_body", f"{name}_torso", body, coll, depth=dz["body"])
    head = _empty(f"{name}_head", (0, dz["head"], SK["NECK"] + SK["HC"]), body, coll)
    P["head"] = head
    for ex in exprs:
        for lu in looks:
            card = paint_head(L, view, ex, look_up=lu)
            o = mount(card, f"{kp}_head_{ex}_{lu:.1f}", f"{name}_face_{ex}_{lu:.1f}", head, coll, unlit=True)
            P["faces"][(ex, lu)] = o
    hat = _empty(f"{name}_hatp", (0.0 if side else 0.01, -0.004, SK["RY"] * 0.68), head, coll)
    hat.rotation_euler = (0, -L["shape"]["tilt"] if view == "front" else (0.07 if side else L["shape"]["tilt"]), 0)
    mount(paint_boater(L, "side" if side else "front"), f"{kp}_hat", f"{name}_hat", hat, coll)
    P["hat"] = hat
    return P


def pose2d(K, P, t=None, **j):
    """joint angles (rad, in the card plane, + = counter-clockwise seen from the front)"""
    for k, v in j.items():
        K(P[k], "rotation_euler", (0, v, 0))
