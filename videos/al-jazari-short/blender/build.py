"""Build and render the Al-Jazari musical boat Short in Blender (Cycles, CPU), driven by plan.json.

Every frame is a pure function of (setup, time): the script computes the state of the camera, lights, sky and every
moving part for each output frame and writes it as keyframes, so Cycles motion blur sees the real motion.
Run with Blender's Python module (pip install bpy) from the project folder:

    python blender/build.py --out out/frames                    # full render, 1080x1920, resumable
    python blender/build.py --out out/look --scale 25 --frames 30,200,600 --samples 8   # quick stills
    python blender/build.py --save out/scene.blend --no-render  # inspect the scene in Blender

Main frames go to OUT/main/####.png (frame 1 = t 0). Transition handles (the outgoing setup continued past its end,
for dissolves) go to OUT/handles/<setup>_##.png. blender/post.py blends them, burns in captions and encodes.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Euler, Matrix, Vector

ROOT = Path(__file__).resolve().parent.parent
FPS = 30
# transition into each setup: frames of overlap with the outgoing setup (post.py crossfades them)
XFADE = {"OPEN": 0, "DISSOLVE": 12, "PUSH-THROUGH": 6, "MACRO-THROUGH": 6, "WHIP": 4, "ORBIT": 4, "PUNCH-IN": 3}

# ================================================================================================================
# small math
# ================================================================================================================
V = lambda *a: Vector(a if len(a) == 3 else a[0])
clamp = lambda v, a=0.0, b=1.0: min(b, max(a, v))
ease = lambda u: 4 * u * u * u if u < 0.5 else 1 - (-2 * u + 2) ** 3 / 2
ease_out = lambda u: 1 - (1 - clamp(u)) ** 3
smooth = lambda a, b, x: (lambda u: u * u * (3 - 2 * u))(clamp((x - a) / (b - a))) if b != a else float(x >= a)


def rot_z(v, a):
    c, s = math.cos(a), math.sin(a)
    return Vector((v.x * c - v.y * s, v.x * s + v.y * c, v.z))


def lin(c):
    """sRGB 0-1 triple -> linear RGBA"""
    f = lambda x: x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4
    return (f(c[0]), f(c[1]), f(c[2]), 1.0)


def C(c):
    """any color spec -> linear RGBA: '#hex', an sRGB triple, or linear RGBA (4 values)"""
    if c is None:
        return None
    if isinstance(c, str):
        return hexc(c)
    return tuple(c) if len(c) == 4 else lin(c)


def hexc(h):
    h = h.lstrip("#")
    return lin(tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)))


# ================================================================================================================
# the beat camera rig (a port of src/inkbeat/core/rig.ts to Blender's Z-up world)
# ================================================================================================================
DRIFT, ARC = 0.03, 3.0


class Cam:
    def __init__(self, pos, look, fov, roll=0.0):
        self.pos, self.look, self.fov, self.roll = Vector(pos), Vector(look), fov, roll

    def copy(self):
        return Cam(self.pos.copy(), self.look.copy(), self.fov, self.roll)


def aim(frm, subj, fov, face=0.4):
    """a lens at `frm` with `subj` at `face` (fraction from the top of the frame)"""
    frm, subj = Vector(frm), Vector(subj)
    d = (subj - frm).length
    drop = math.tan(math.radians((0.5 - face) * fov)) * d
    return Cam(frm, subj - Vector((0, 0, drop)), fov)


def panned(c, deg):
    c = c.copy()
    c.look = c.pos + rot_z(c.look - c.pos, math.radians(deg))
    return c


def move_at(m, p0, u, prm):
    if "to" in prm:
        to = prm["to"]
        return Cam(p0.pos.lerp(to.pos, u), p0.look.lerp(to.look, u), p0.fov + (to.fov - p0.fov) * u, p0.roll * (1 - u))
    d = p0.look - p0.pos
    dist = d.length or 1.0
    p = p0.copy()
    if m in ("PUSH", "MACRO", "PULL", "PUNCH"):
        f = prm.get("frac", {"PUSH": 0.12, "MACRO": 0.3, "PULL": -0.16, "PUNCH": 0.08}[m])
        p.pos = p0.pos + d * (f * u)
    elif m in ("ORBIT_L", "ORBIT_R"):
        a = math.radians(prm.get("deg", 18)) * (1 if m == "ORBIT_L" else -1) * u
        p.pos = p0.look + rot_z(p0.pos - p0.look, a)
        p.roll = p0.roll + (-1 if m == "ORBIT_L" else 1) * math.radians(2.0) * math.sin(math.pi * u)
    elif m in ("CRANE_UP", "CRANE_DOWN"):
        h = prm.get("up", 0.25 * dist) * (1 if m == "CRANE_UP" else -1) * u
        p.pos = p0.pos + Vector((0, 0, h))
        p.look = p0.look + Vector((0, 0, h * prm.get("tilt", 0.55)))
    elif m in ("DOLLY_L", "DOLLY_R"):
        right = Vector((d.y, -d.x, 0))
        right = right.normalized() if right.length > 1e-6 else Vector((1, 0, 0))
        s = prm.get("side", 0.25 * dist) * (1 if m == "DOLLY_R" else -1) * u
        p.pos, p.look = p0.pos + right * s, p0.look + right * s
    elif m in ("TILT_UP", "TILT_DOWN"):
        a = math.radians(prm.get("deg", 14)) * (1 if m == "TILT_UP" else -1) * u
        h = math.hypot(d.x, d.y) or 1e-6
        el = math.atan2(d.z, h) + a
        p.look = p0.pos + Vector((d.x / h * math.cos(el) * dist, d.y / h * math.cos(el) * dist, math.sin(el) * dist))
    elif m == "WHIP":
        p.look = p0.pos + rot_z(d, -math.radians(prm.get("pan", 25)) * u)
    return p


def drift(p, dt):
    if dt <= 0:
        return p
    d = p.look - p.pos
    dist = d.length
    k = min(0.3, DRIFT * dt)
    pushed = p.pos + d * (k * min(dist, 30) / max(dist, 1e-3))
    q = p.copy()
    q.pos = p.look + rot_z(pushed - p.look, math.radians(ARC) * min(dt, 4))
    return q


def pose_at(base, beats, t0, t):
    p, cur = base.copy(), t0
    for b in beats:
        prm = b.get("prm", {})
        if t < b["t"]:
            return drift(p, t - cur)
        p = drift(p, b["t"] - cur)
        dur = prm.get("dur", b["dur"])
        u = clamp((t - b["t"]) / dur)
        e = ease_out(u) if b["move"] == "PUNCH" and "to" not in prm else ease(u)
        if u < 1:
            return move_at(b["move"], p, e, prm)
        p = move_at(b["move"], p, 1, prm)
        cur = b["t"] + dur
    return drift(p, t - cur)


# ================================================================================================================
# scene helpers
# ================================================================================================================
COLLS = {}


def coll(name):
    if name not in COLLS:
        c = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(c)
        COLLS[name] = c
    return COLLS[name]


CUR = {"coll": None}


def put(o, parent=None, c=None):
    for uc in list(o.users_collection):
        uc.objects.unlink(o)
    (c or CUR["coll"]).objects.link(o)
    if parent is not None:
        o.parent = parent
    return o


MESH_CACHE = {}


def base_mesh(kind, v=24, r1=1.0, r2=0.0):
    key = (kind, v, r1, r2)
    if key in MESH_CACHE:
        return MESH_CACHE[key]
    import bmesh
    bm = bmesh.new()
    if kind == "box":
        bmesh.ops.create_cube(bm, size=1.0)
    elif kind == "sphere":
        bmesh.ops.create_uvsphere(bm, u_segments=v, v_segments=max(8, v // 2), radius=0.5)
    elif kind == "cyl":
        bmesh.ops.create_cone(bm, cap_ends=True, segments=v, radius1=0.5, radius2=0.5, depth=1.0)
    elif kind == "cone":
        bmesh.ops.create_cone(bm, cap_ends=True, segments=v, radius1=0.5 * r1, radius2=0.5 * r2, depth=1.0)
    elif kind == "plane":
        bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=0.5)
    elif kind == "torus":
        # major radius 0.5, minor radius r1 (relative)
        import bmesh as _b
        verts = []
        seg, ring = v, 12
        for i in range(seg):
            a = 2 * math.pi * i / seg
            row = []
            for j in range(ring):
                b = 2 * math.pi * j / ring
                rr = 0.5 + r1 * math.cos(b)
                row.append(bm.verts.new((rr * math.cos(a), rr * math.sin(a), r1 * math.sin(b))))
            verts.append(row)
        for i in range(seg):
            for j in range(ring):
                bm.faces.new((verts[i][j], verts[(i + 1) % seg][j], verts[(i + 1) % seg][(j + 1) % ring],
                              verts[i][(j + 1) % ring]))
    me = bpy.data.meshes.new(f"{kind}_{v}_{r1}_{r2}")
    bm.to_mesh(me)
    bm.free()
    if kind == "plane":
        uv = me.uv_layers.new()
        for loop in me.loops:
            co = me.vertices[loop.vertex_index].co
            uv.data[loop.index].uv = (co.x + 0.5, co.y + 0.5)
    if kind in ("sphere", "cyl", "cone", "torus"):
        for poly in me.polygons:
            poly.use_smooth = True
        if kind in ("cyl", "cone"):
            # flat caps
            for poly in me.polygons:
                if abs(poly.normal.z) > 0.99:
                    poly.use_smooth = False
    MESH_CACHE[key] = me
    return me


def prim(kind, name, loc=(0, 0, 0), size=(1, 1, 1), rot=(0, 0, 0), mat=None, parent=None, c=None, v=24, r1=1.0,
         r2=0.0):
    me = base_mesh(kind, v, r1, r2)
    o = bpy.data.objects.new(name, me)
    put(o, parent, c)
    o.location = loc
    o.scale = size if hasattr(size, "__len__") else (size, size, size)
    o.rotation_euler = rot
    if mat is not None:
        if len(o.data.materials) == 0:
            o.data.materials.append(None)  # shared meshes: the material lives on the object
        o.material_slots[0].link = "OBJECT"
        o.material_slots[0].material = mat
    return o


def empty(name, loc=(0, 0, 0), rot=(0, 0, 0), parent=None, c=None):
    o = bpy.data.objects.new(name, None)
    o.empty_display_size = 0.1
    put(o, parent, c)
    o.location, o.rotation_euler = loc, rot
    return o


def between(name, a, b, r, mat, parent=None, v=16):
    """a cylinder from a to b (local coords of parent)"""
    a, b = Vector(a), Vector(b)
    d = b - a
    o = prim("cyl", name, (a + b) / 2, (2 * r, 2 * r, d.length), mat=mat, parent=parent, v=v)
    o.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    return o


# ---- materials ----------------------------------------------------------------------------------------------
MATS = {}


def _principled(m):
    nt = m.node_tree
    return nt.nodes.get("Principled BSDF")


def paint(name, color, var=0.10, scale=6.0, rough=0.75, space="object", kind="noise", c2=None, plane="xy",
          brick=(0.5, 0.25), mortar=None, metal=0.0, spec=0.25, emit=0.0):
    """a painted toon-ish material: flat color broken up by a quiet hand-painted variation"""
    if name in MATS:
        return MATS[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = _principled(m)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = spec
    col = C(color)
    if emit:
        bsdf.inputs["Emission Color"].default_value = col
        bsdf.inputs["Emission Strength"].default_value = emit
    tc = nt.nodes.new("ShaderNodeTexCoord")
    if space == "world":
        geo = nt.nodes.new("ShaderNodeNewGeometry")
        src = geo.outputs["Position"]
    else:
        src = tc.outputs["Object"]
    vec = src
    if kind in ("brick", "planks") and plane != "xy":
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(src, sep.inputs[0])
        comb = nt.nodes.new("ShaderNodeCombineXYZ")
        a, b = {"xz": ("X", "Z"), "yz": ("Y", "Z")}[plane]
        nt.links.new(sep.outputs[a], comb.inputs[0])
        nt.links.new(sep.outputs[b], comb.inputs[1])
        vec = comb.outputs[0]
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = 3.0
    nt.links.new(src, noise.inputs["Vector"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    lo = tuple(max(0.0, x * (1 - var)) for x in col[:3]) + (1,)
    hi = tuple(min(1.0, x * (1 + var)) for x in col[:3]) + (1,)
    ramp.color_ramp.elements[0].color = lo
    ramp.color_ramp.elements[1].color = hi
    ramp.color_ramp.elements[0].position = 0.35
    ramp.color_ramp.elements[1].position = 0.65
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    out = ramp.outputs["Color"]
    if kind in ("brick", "planks"):
        br = nt.nodes.new("ShaderNodeTexBrick")
        br.inputs["Scale"].default_value = 1.0
        br.inputs["Brick Width"].default_value = brick[0]
        br.inputs["Row Height"].default_value = brick[1]
        br.inputs["Mortar Size"].default_value = 0.012 if kind == "brick" else 0.006
        br.offset = 0.5 if kind == "brick" else 0.37
        nt.links.new(vec, br.inputs["Vector"])
        nt.links.new(out, br.inputs["Color1"])
        c2l = C(c2)
        mix2 = nt.nodes.new("ShaderNodeMix")
        mix2.data_type = "RGBA"
        mix2.inputs["Factor"].default_value = 0.5
        nt.links.new(out, mix2.inputs["A"])
        mix2.inputs["B"].default_value = c2l or tuple(x * 0.82 for x in col[:3]) + (1,)
        nt.links.new(mix2.outputs["Result"], br.inputs["Color2"])
        mc = C(mortar)
        br.inputs["Mortar"].default_value = mc or tuple(x * 0.55 for x in col[:3]) + (1,)
        out = br.outputs["Color"]
    nt.links.new(out, bsdf.inputs["Base Color"])
    MATS[name] = m
    return m


def flat_emit(name, color, strength=1.0):
    """unlit color (tags, flames, sky cards): the light cannot wash it out"""
    if name in MATS:
        return MATS[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        if n.type != "OUTPUT_MATERIAL":
            nt.nodes.remove(n)
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = C(color)
    em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    MATS[name] = m
    return m


def water_mat(name, color, emit=0.0):
    if name in MATS:
        return MATS[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = _principled(m)
    b.inputs["Base Color"].default_value = lin(color)
    b.inputs["Roughness"].default_value = 0.12
    if "Specular IOR Level" in b.inputs:
        b.inputs["Specular IOR Level"].default_value = 0.6
    if emit:
        b.inputs["Emission Color"].default_value = lin(color)
        b.inputs["Emission Strength"].default_value = emit
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.name = "WaveNoise"
    noise.noise_dimensions = "4D"
    noise.inputs["Scale"].default_value = 2.5
    noise.inputs["Detail"].default_value = 2.0
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.25
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], b.inputs["Normal"])
    MATS[name] = m
    return m


FONT = {}


def text(name, body, size, mat, loc, rot=(math.radians(90), 0, 0), parent=None, extrude=0.004, bold=True):
    if "x" not in FONT:
        FONT["x"] = bpy.data.fonts.load(str(ROOT / "public/fonts/Poppins-ExtraBold.ttf"))
    cu = bpy.data.curves.new(name, "FONT")
    cu.body, cu.font, cu.size = body, FONT["x"], size
    cu.align_x, cu.align_y = "CENTER", "CENTER"
    cu.extrude = extrude
    o = bpy.data.objects.new(name, cu)
    put(o, parent)
    o.location, o.rotation_euler = loc, rot
    o.data.materials.append(mat)
    return o


# ================================================================================================================
# characters: one family (big egg heads, robes or modern clothes, two-bone arms), drawn with primitives
# ================================================================================================================
SKIN = {"a": hexc("#c98b62"), "b": hexc("#a86b48"), "c": hexc("#e2b08c"), "doll": hexc("#f1dcc6")}
INK_DARK = hexc("#1d1016")


def figure(name, loc, yaw, H=1.7, kind="robe", skin="a", main="#2e6f8e", accent="#e2b04a", hat=None, hair=None,
           beard=None, glasses=False, mech=False, seated=False, chars=None):
    CUR_SAVE = CUR["coll"]
    CUR["coll"] = chars or CUR["coll"]
    root = empty(name, loc, (0, 0, yaw))
    P = {"root": root, "H": H, "mech": mech, "seated": seated, "name": name}
    sk = paint(f"skin_{skin}", SKIN[skin], var=0.05, rough=0.6, spec=0.3)
    m_main = paint(f"cloth_{main}", hexc(main), var=0.12, scale=9)
    m_acc = paint(f"acc_{accent}", hexc(accent), var=0.08, metal=0.5 if mech else 0.0, rough=0.4 if mech else 0.7)
    dark = paint("ink_dark", INK_DARK, var=0.0, rough=0.4)
    white = flat_emit("eye_white", (0.98, 0.97, 0.95), 1.0)
    base_z = 0.0
    if mech:
        prim("cyl", f"{name}_pedestal", (0, 0, 0.04), (0.42 * H, 0.42 * H, 0.08), mat=m_acc, parent=root)
        base_z = 0.08
    hip = base_z + (0.24 * H if seated else 0.0)
    body = empty(f"{name}_body", (0, 0, hip), parent=root)
    P["body"] = body
    # lower body
    if kind == "robe" and not seated:
        prim("cone", f"{name}_robe", (0, 0, 0.36 * H), (0.42 * H, 0.36 * H, 0.72 * H), mat=m_main, parent=body,
             r1=1.0, r2=0.62)
    elif seated:
        prim("cone", f"{name}_robe", (0, 0, 0.22 * H), (0.36 * H, 0.32 * H, 0.44 * H), mat=m_main, parent=body,
             r1=1.0, r2=0.70)
        for s in (-1, 1):  # folded legs forward
            prim("cyl", f"{name}_thigh{s}", (s * 0.08 * H, -0.12 * H, 0.04 * H), (0.11 * H, 0.11 * H, 0.26 * H),
                 (math.radians(90), 0, 0), mat=m_main, parent=body)
            prim("sphere", f"{name}_knee{s}", (s * 0.08 * H, -0.25 * H, 0.04 * H), (0.11 * H, 0.11 * H, 0.11 * H),
                 mat=m_main, parent=body)
    else:  # modern: legs + torso
        pants = paint("pants", hexc("#3b3f55"), var=0.08)
        for s in (-1, 1):
            prim("cyl", f"{name}_leg{s}", (s * 0.055 * H, 0, 0.22 * H), (0.085 * H, 0.085 * H, 0.44 * H),
                 mat=pants, parent=body)
            prim("box", f"{name}_shoe{s}", (s * 0.055 * H, -0.03 * H, 0.02 * H), (0.08 * H, 0.15 * H, 0.04 * H),
                 mat=dark, parent=body)
        prim("cone", f"{name}_torso", (0, 0, 0.58 * H), (0.30 * H, 0.22 * H, 0.32 * H), mat=m_main, parent=body,
             r1=0.85, r2=1.0)
    if kind == "robe":
        prim("cone", f"{name}_chest", (0, 0, (0.20 if seated else 0.62) * H), (0.30 * H, 0.24 * H, 0.28 * H),
             mat=m_main, parent=body, r1=1.0, r2=0.95)
        prim("torus", f"{name}_belt", (0, 0, (0.10 if seated else 0.50) * H), (0.33 * H, 0.27 * H, 0.3 * H),
             mat=m_acc, parent=body, r1=0.12)
    top = (0.34 if seated else 0.74) * H
    if mech:
        prim("torus", f"{name}_collar", (0, 0, top + 0.01 * H), (0.22 * H, 0.2 * H, 0.25 * H), mat=m_acc,
             parent=body, r1=0.15)
    prim("cyl", f"{name}_neck", (0, 0, top + 0.03 * H), (0.07 * H, 0.07 * H, 0.08 * H), mat=sk if not mech else m_acc,
         parent=body)
    head = empty(f"{name}_head", (0, 0, top + 0.16 * H), parent=body)
    P["head"] = head
    hr = 0.125 * H
    face = sk if not mech else paint("doll_face", SKIN["doll"], var=0.03, rough=0.5)
    prim("sphere", f"{name}_skull", (0, 0, 0), (2 * hr * 0.95, 2 * hr * 0.92, 2 * hr * 1.05), mat=face, parent=head)
    for s in (-1, 1):
        prim("sphere", f"{name}_ear{s}", (s * hr * 0.92, 0.02 * H, -0.01 * H), (0.05 * H, 0.03 * H, 0.06 * H),
             mat=face, parent=head)
        ex, ey, ez = s * 0.36 * hr, -0.86 * hr, 0.08 * hr
        eye = prim("sphere", f"{name}_eye{s}", (ex, ey, ez), (0.17 * hr, 0.1 * hr, 0.24 * hr), mat=dark, parent=head,
                   v=12)
        P.setdefault("eyes", []).append(eye)
        if not mech:
            prim("sphere", f"{name}_glint{s}", (ex + 0.03 * hr, ey - 0.045 * hr, ez + 0.06 * hr),
                 (0.06 * hr, 0.03 * hr, 0.06 * hr), mat=white, parent=head, v=8)
            prim("box", f"{name}_brow{s}", (ex, -0.8 * hr, 0.38 * hr), (0.24 * hr, 0.05 * hr, 0.05 * hr),
                 (0, s * 0.12, 0), mat=paint(f"hair_{hair or 'dark'}", hexc(hair or "#2a1a14"), var=0.05),
                 parent=head)
        else:
            prim("sphere", f"{name}_cheek{s}", (s * 0.55 * hr, -0.72 * hr, -0.22 * hr), (0.2 * hr, 0.06 * hr, 0.14 * hr),
                 mat=paint("rosy", hexc("#e4787a"), var=0.0), parent=head, v=10)
    prim("sphere", f"{name}_nose", (0, -0.98 * hr, -0.1 * hr), (0.16 * hr, 0.14 * hr, 0.16 * hr), mat=face,
         parent=head, v=12)
    prim("sphere", f"{name}_mouth", (0, -0.9 * hr, -0.42 * hr), (0.3 * hr, 0.07 * hr, 0.08 * hr),
         mat=paint("mouth", hexc("#6b2a2e"), var=0.0), parent=head, v=12)
    if hat == "turban":
        cloth = paint("turban", hexc("#efe6d2"), var=0.08, scale=14)
        prim("torus", f"{name}_turban", (0, 0.02 * hr, 0.55 * hr), (2.05 * hr, 2.0 * hr, 1.7 * hr), mat=cloth,
             parent=head, r1=0.2)
        prim("sphere", f"{name}_turbantop", (0, 0.04 * hr, 0.75 * hr), (1.75 * hr, 1.75 * hr, 1.1 * hr), mat=cloth,
             parent=head)
    elif hat == "fez":
        prim("cone", f"{name}_fez", (0, 0, 0.88 * hr), (1.2 * hr, 1.2 * hr, 0.7 * hr), mat=m_acc if mech else
             paint("fez", hexc("#b8323a")), parent=head, r1=1.0, r2=0.8)
    if hair:
        hm = paint(f"hair_{hair}", hexc(hair), var=0.06, scale=18)
        prim("sphere", f"{name}_hair", (0, 0.12 * hr, 0.22 * hr), (2.02 * hr, 1.95 * hr, 1.85 * hr), mat=hm,
             parent=head)
    if beard:
        bm = paint(f"hair_{beard}", hexc(beard), var=0.06, scale=18)
        prim("sphere", f"{name}_beard", (0, -0.62 * hr, -0.62 * hr), (1.25 * hr, 0.8 * hr, 1.05 * hr), mat=bm,
             parent=head)
    if glasses:
        for s in (-1, 1):
            prim("torus", f"{name}_lens{s}", (s * 0.36 * hr, -0.95 * hr, 0.08 * hr), (0.5 * hr, 0.5 * hr, 0.5 * hr),
                 (math.radians(90), 0, 0), mat=dark, parent=head, r1=0.1, v=16)
    # arms
    sleeve = m_main
    for s, side in ((-1, "a"), (1, "b")):
        sh = empty(f"{name}_sh{side}", (s * 0.17 * H, 0, top - 0.035 * H), (0, -s * 0.12, 0), parent=body)
        ua, fa = 0.21 * H, 0.2 * H
        prim("cyl", f"{name}_ua{side}", (0, 0, -ua / 2), (0.085 * H, 0.085 * H, ua), mat=sleeve, parent=sh, v=14)
        prim("sphere", f"{name}_shb{side}", (0, 0, 0), (0.1 * H, 0.1 * H, 0.1 * H), mat=m_acc if mech else sleeve,
             parent=sh, v=14)
        el = empty(f"{name}_el{side}", (0, 0, -ua), parent=sh)
        if mech:
            prim("sphere", f"{name}_elb{side}", (0, 0, 0), (0.085 * H, 0.085 * H, 0.085 * H), mat=m_acc, parent=el,
                 v=14)
        prim("cyl", f"{name}_fa{side}", (0, 0, -fa / 2), (0.072 * H, 0.072 * H, fa), mat=sleeve if not mech else face,
             parent=el, v=14)
        hand = empty(f"{name}_hand{side}", (0, 0, -fa), parent=el)
        prim("sphere", f"{name}_handb{side}", (0, 0, -0.015 * H), (0.075 * H, 0.06 * H, 0.085 * H), mat=face if mech
             else sk, parent=hand, v=14)
        P[f"sh{side}"], P[f"el{side}"], P[f"hand{side}"] = sh, el, hand
    CUR["coll"] = CUR_SAVE
    return P


def arm(K, P, side, sx, sy, sz, ex):
    """shoulder rotations (x: back(+)/forward(-), y: out, z: twist) and elbow bend (x, forward is -)"""
    s = -1 if side == "a" else 1
    K(P[f"sh{side}"], "rotation_euler", (sx, -s * sy, sz))
    K(P[f"el{side}"], "rotation_euler", (ex, 0, 0))


def blink(K, P, t, seed):
    period = 3.1 + (seed % 7) * 0.37
    ph = (t + seed * 0.71) % period
    k = 0.12 if ph < 0.12 else 1.0
    for e in P["eyes"]:
        K(e, "scale", (e["s0"][0], e["s0"][1], e["s0"][2] * k))


def breathe(K, P, t, seed):
    b = 1 + 0.012 * math.sin(2 * math.pi * (0.27 * t + seed * 0.13))
    K(P["body"], "scale", (1, 1, b))


# ================================================================================================================
# sets
# ================================================================================================================
X_STUDY, X_CUT, X_PEGS, X_ARCH = 100.0, 200.0, 300.0, 400.0
W = {}  # handles of things that move


def build_pool():
    CUR["coll"] = coll("POOL")
    chars = coll("CHARS")
    stone = paint("stone_tiles", hexc("#d8c3a0"), kind="brick", brick=(0.9, 0.9), space="world", var=0.08,
                  mortar="#a8906c", c2="#cdb48e")
    stone_v = paint("stone_wall", hexc("#e6cfa6"), kind="brick", brick=(0.8, 0.4), space="world", plane="xz",
                    var=0.08, mortar="#b89a72", c2="#dcc29a")
    plaster = paint("plaster_pink", hexc("#e8b8a0"), var=0.08, scale=3)
    teal = paint("tile_teal", hexc("#2a8a8c"), var=0.12, scale=12)
    gold = paint("gold", hexc("#e0b040"), var=0.06, metal=0.6, rough=0.35)
    wood = paint("wood_red", hexc("#9a3d2a"), kind="planks", brick=(1.6, 0.12), space="object", plane="xz", var=0.1)
    wood_dk = paint("wood_dark", hexc("#5a2c1e"), var=0.1)
    # pool water, bottom, rims
    w = prim("plane", "pool_water", (0, 1.0, 0.0), (20, 15.4, 1), mat=water_mat("water", (0.05, 0.30, 0.45)),
             c=coll("NOINK"))
    W["water_mats"] = [MATS["water"]]
    prim("box", "pool_bottom", (0, 1.0, -0.9), (20.4, 15.8, 0.2), mat=teal)
    for nm, l, s in (("rim_f", (0, -13.6, 0.05), (60, 14, 0.5)), ("rim_b", (0, 15.6, 0.05), (60, 14, 0.5)),
                     ("rim_l", (-20.0, 1.0, 0.05), (20, 15.4, 0.5)), ("rim_r", (20.0, 1.0, 0.05), (20, 15.4, 0.5))):
        prim("box", nm, l, s, mat=stone)
    for nm, l, s in (("edge_f", (0, -6.75, 0.36), (21, 0.5, 0.12)), ("edge_b", (0, 8.75, 0.36), (21, 0.5, 0.12)),
                     ("edge_l", (-10.25, 1.0, 0.36), (0.5, 16, 0.12)), ("edge_r", (10.25, 1.0, 0.36), (0.5, 16, 0.12))):
        prim("box", nm, l, s, mat=paint("edge_stone", hexc("#f1e2c4"), var=0.05))
    # palace wall with arches, towers, domes
    prim("box", "palace_wall", (0, 13.5, 3.3), (34, 1.2, 6.5), mat=stone_v)
    prim("box", "palace_cornice", (0, 12.85, 6.65), (34.5, 0.3, 0.35), mat=gold)
    for i, x in enumerate(range(-12, 13, 4)):
        prim("box", f"arch_{i}", (x, 12.86, 2.0), (2.1, 0.12, 3.0), mat=paint("arch_shadow", hexc("#3a2448"), var=0.0))
        prim("cyl", f"archtop_{i}", (x, 12.86, 3.5), (2.1, 2.1, 0.12), (math.radians(90), 0, 0),
             mat=MATS["arch_shadow"])
        prim("box", f"archtrim_{i}", (x, 12.82, 0.6), (2.5, 0.12, 0.2), mat=teal)
    for x in (-15.5, 15.5):
        prim("cyl", f"tower_{x}", (x, 13.6, 4.5), (2.4, 2.4, 9), mat=plaster)
        prim("cone", f"towertop_{x}", (x, 13.6, 9.7), (2.8, 2.8, 1.6), mat=teal, r1=1.0, r2=0.0)
    for x, r in ((-6, 5.5), (6, 5.5), (0, 7.5)):
        prim("sphere", f"dome_{x}", (x, 16.5, 6.6), (r, r, r * 0.9), mat=teal if x else gold)
    # colonnades
    for side in (-1, 1):
        for i, y in enumerate(range(-5, 12, 3)):
            prim("cyl", f"col_{side}_{i}", (side * 12.5, y, 2.0), (0.5, 0.5, 4.0), mat=plaster)
            prim("box", f"cap_{side}_{i}", (side * 12.5, y, 4.05), (0.8, 0.8, 0.2), mat=gold)
        prim("box", f"beam_{side}", (side * 12.5, 3.5, 4.35), (1.2, 18, 0.45), mat=stone_v)
    # palms
    leaf = paint("palm_leaf", hexc("#2f7a3a"), var=0.15)
    trunk = paint("palm_trunk", hexc("#8a6040"), kind="brick", brick=(1.0, 0.18), plane="xz", var=0.1)
    for i, (x, y) in enumerate(((-11.0, 10.5), (11.5, 10.0), (-13.5, -2.0), (14.0, 4.0))):
        prim("cyl", f"palm_{i}", (x, y, 3.0), (0.45, 0.45, 6.0), mat=trunk, v=12)
        for k in range(7):
            a = 2 * math.pi * k / 7 + i
            prim("cone", f"frond_{i}_{k}", (x + 1.2 * math.cos(a), y + 1.2 * math.sin(a), 5.8), (0.8, 0.8, 3.0),
                 (math.radians(70), 0, a + math.pi / 2), mat=leaf, r1=1.0, r2=0.0, v=6)
    # lamps on the rim (one shared light datablock, keyed by mood)
    lamp_d = bpy.data.lights.new("pool_lamp", "POINT")
    lamp_d.color, lamp_d.shadow_soft_size = (1.0, 0.62, 0.32), 0.15
    W["pool_lamp"] = lamp_d
    flame = flat_emit("lantern_glow", (1.0, 0.72, 0.38), 1.2)
    for i, (x, y) in enumerate(((-8, -7.2), (-3, -7.2), (3.5, -7.2), (8, -7.2), (-10.8, 2), (10.8, 2), (-10.8, 7.5),
                                (10.8, 7.5))):
        prim("cyl", f"lamppost_{i}", (x, y, 0.95), (0.14, 0.14, 1.3), mat=wood_dk, v=10)
        prim("box", f"lantern_{i}", (x, y, 1.75), (0.32, 0.32, 0.4), mat=gold)
        prim("sphere", f"lanternglow_{i}", (x, y - 0.17 if y < 0 else y, 1.75), (0.22, 0.22, 0.3), mat=flame,
             c=coll("NOINK"))
        lo = bpy.data.objects.new(f"lamplight_{i}", lamp_d)
        put(lo)
        lo.location = (x, y + (0.5 if y < 0 else -0.5), 1.9)
    # rugs, cushions, trays and cups on the near rim; three guests
    rug = paint("rug", hexc("#a8322e"), kind="brick", brick=(0.3, 0.3), space="object", var=0.12, c2="#c8862a",
                mortar="#3a1d2e")
    for i, x in enumerate((-6.0, 5.6)):
        prim("box", f"rug_{i}", (x, -8.3, 0.31), (3.4, 2.0, 0.02), mat=rug)
    cush = [paint("cush_a", hexc("#3062a8")), paint("cush_b", hexc("#d88a2c")), paint("cush_c", hexc("#7a3a8a"))]
    gl = [("guest_a", (-6.6, -8.2), "#3a7a4a", "c", "turban", None, "#3a2a20"),
          ("guest_b", (-5.2, -8.0), "#8a3a5a", "b", "fez", None, None),
          ("guest_c", (5.2, -8.1), "#c07a2a", "a", "turban", None, "#e8e0d0")]
    W["guests"] = []
    for i, (nm, (x, y), col, sk, hat, hair, beard) in enumerate(gl):
        prim("box", f"cushion_{i}", (x, y, 0.4), (0.9, 0.8, 0.18), mat=cush[i % 3])
        g = figure(nm, (x, y, 0.49), math.radians(180 + (12 if x < 0 else -12)), H=1.6, main=col, skin=sk, hat=hat,
                   hair=hair, beard=beard, seated=True, chars=chars)
        W["guests"].append(g)
    for i, (x, y) in enumerate(((-5.9, -7.4), (4.4, -7.5))):
        prim("cyl", f"tray_{i}", (x, y, 0.36), (0.9, 0.9, 0.04), mat=gold)
        for k in range(3):
            prim("cyl", f"cup_{i}_{k}", (x - 0.25 + 0.25 * k, y + 0.05 * k, 0.45), (0.12, 0.12, 0.16), mat=gold, v=12)
        prim("sphere", f"fruit_{i}", (x + 0.15, y - 0.2, 0.44), (0.35, 0.35, 0.2), mat=paint("fruit", hexc("#d8502a")))
    # fountain basin in the pool, right of the boat (decor, not a claim)
    prim("cyl", "fountain_ped", (3.4, 4.2, 0.5), (0.5, 0.5, 1.0), mat=stone_v)
    prim("cyl", "fountain_basin", (3.4, 4.2, 1.05), (1.5, 1.5, 0.22), mat=paint("basin", hexc("#f0dcb8")), v=28)
    prim("cone", "fountain_top", (3.4, 4.2, 1.45), (0.35, 0.35, 0.6), mat=gold, r1=1.0, r2=0.3)
    fw = water_mat("fall_water", (0.55, 0.82, 0.95), emit=0.25)
    W["water_mats"].append(fw)
    for k in range(10):
        a = 2 * math.pi * k / 10
        prim("cyl", f"fall_{k}", (3.4 + 0.72 * math.cos(a), 4.2 + 0.72 * math.sin(a), 0.55), (0.08, 0.08, 0.95),
             mat=fw, c=coll("NOINK"), v=8)
    # the boat
    boat = empty("boat", (0, 2.0, 0))
    W["boat"] = boat
    CUR["coll"] = coll("POOL")
    hull = paint("hull", hexc("#b0482c"), kind="planks", brick=(1.4, 0.1), plane="xz", var=0.1, c2="#963a24",
                 mortar="#5a2216")
    prim("sphere", "hull", (0, 0, 0.12), (5.2, 1.9, 1.0), mat=hull, parent=boat, v=32)
    prim("box", "deck", (0, 0, 0.47), (4.4, 1.45, 0.1), mat=paint("deck", hexc("#d9a35e"), kind="planks",
                                                                     brick=(0.8, 0.12), var=0.1), parent=boat)
    prim("torus", "trim", (0, 0, 0.42), (5.0, 1.75, 1.0), mat=gold, parent=boat, r1=0.03, v=48)
    for s in (-1, 1):
        prim("cone", f"prow{s}", (s * 2.55, 0, 0.75), (0.7, 0.7, 1.4), (0, s * math.radians(-28), 0), mat=hull,
             parent=boat, r1=1.0, r2=0.2)
        prim("sphere", f"finial{s}", (s * 2.9, 0, 1.45), (0.22, 0.22, 0.22), mat=gold, parent=boat)
    for i, (x, y) in enumerate(((-2.0, -0.6), (2.0, -0.6), (-2.0, 0.6), (2.0, 0.6))):
        prim("cyl", f"canopy_post_{i}", (x, y, 1.6), (0.08, 0.08, 2.3), mat=gold, parent=boat, v=10)
    prim("box", "canopy", (0, 0, 2.78), (4.4, 1.55, 0.08), mat=paint("canopy", hexc("#f2e6c8"), var=0.06),
         parent=boat)
    prim("cone", "canopy_roof", (0, 0, 3.05), (6.4, 2.3, 0.5), (0, 0, math.radians(45)), mat=paint(
        "canopy_roof", hexc("#2a7a8a"), kind="brick", brick=(0.2, 0.2), var=0.1, c2="#e0b040"), parent=boat,
         r1=1.0, r2=0.0, v=4)
    for k in range(15):
        prim("sphere", f"fringe_{k}", (-2.1 + 0.3 * k, -0.8, 2.68), (0.1, 0.1, 0.14), mat=gold, parent=boat, v=10)
    # tag: 800 YEARS on a plate on the hull side near the stern
    plate = prim("box", "stern_plate", (-1.55, -0.86, 0.32), (1.25, 0.05, 0.34), (0, 0, 0),
                 mat=paint("plate_dark", hexc("#2a1a22"), var=0.0), parent=boat)
    W["tag_800"] = [plate, text("tag_800", "800 YEARS", 0.19, flat_emit("tag_cream", hexc("#fff2d0"), 1.0),
                                (-1.55, -0.89, 0.32), parent=boat)]
    # four automaton musicians on the deck, facing the guests
    musicians = []
    specs = [("harpist", -1.5, "#2e6f8e"), ("flutist", -0.5, "#7a2f5a"), ("drummer1", 0.5, "#2f7a4a"),
             ("drummer2", 1.5, "#b0662a")]
    for nm, x, col in specs:
        P = figure(nm, (x, 0.0, 0.52), math.radians(180), H=1.15, main=col, accent="#e0b040", hat="fez", mech=True,
                   chars=chars)
        P["root"].parent = boat
        musicians.append(P)
    W["musicians"] = musicians
    # instruments
    hp = musicians[0]
    harp = empty("harp", (-0.18, -0.32, 0.55), (0, 0, 0), parent=hp["root"])
    between("harp_a", (0, 0, 0), (0, 0, 0.55), 0.025, gold, parent=harp)
    between("harp_b", (0, 0, 0.55), (0.32, 0, 0.15), 0.025, gold, parent=harp)
    between("harp_c", (0, 0, 0), (0.32, 0, 0.15), 0.025, gold, parent=harp)
    for k in range(4):
        z = 0.08 + 0.1 * k
        between(f"harp_s{k}", (0.0, 0, z + 0.02), (0.3 * (1 - (z - 0.05) / 0.6), 0, 0.15 + 0.0 * k), 0.004,
                paint("string", hexc("#f4f0e0")), parent=harp, v=6)
    fl = musicians[1]
    between("flute", (-0.25, -0.18, 0.95 * 1.15 - 0.02), (0.22, -0.2, 0.95 * 1.15 - 0.02), 0.022,
            paint("flute_wood", hexc("#e0b878")), parent=fl["root"], v=10)
    drum_m = paint("drum", hexc("#c84a3a"), var=0.08)
    skin_m = paint("drum_skin", hexc("#f3e4c4"), var=0.05)
    for P in musicians[2:]:
        prim("cyl", f"{P['name']}_drum", (0, -0.36, 0.5), (0.44, 0.44, 0.34), mat=drum_m, parent=P["root"])
        prim("cyl", f"{P['name']}_drumskin", (0, -0.36, 0.675), (0.42, 0.42, 0.01), mat=skin_m, parent=P["root"])
        for side in ("a", "b"):
            between(f"{P['name']}_stick{side}", (0, 0, 0), (0, -0.05, -0.22), 0.012, wood_dk, parent=P[f"hand{side}"],
                    v=6)


def build_study():
    CUR["coll"] = coll("STUDY")
    chars = coll("CHARS")
    X = X_STUDY
    floor = paint("floor_planks", hexc("#a9744a"), kind="planks", brick=(1.2, 0.18), space="world", var=0.1,
                  c2="#93613c", mortar="#5a3a24")
    wall = paint("study_wall", hexc("#e9d2ac"), kind="brick", brick=(0.6, 0.3), space="world", plane="xz",
                 var=0.06, mortar="#cdb48a", c2="#e2c9a0")
    wall2 = paint("study_wall_side", hexc("#e2c59a"), kind="brick", brick=(0.6, 0.3), space="world", plane="yz",
                  var=0.06, mortar="#c8ac82", c2="#dcc092")
    wood = paint("study_wood", hexc("#7a4a2a"), kind="planks", brick=(0.9, 0.12), var=0.1, plane="xz")
    gold = MATS["gold"]
    prim("box", "study_floor", (X, 1.0, -0.05), (10, 10, 0.1), mat=floor)
    prim("box", "study_back", (X, 4.2, 2.2), (10, 0.3, 4.6), mat=wall)
    prim("box", "study_left", (X - 3.6, 1.0, 2.2), (0.3, 10, 4.6), mat=wall2)
    prim("box", "study_right", (X + 3.6, 1.0, 2.2), (0.3, 10, 4.6), mat=wall2)
    prim("box", "study_ceiling", (X, 1.0, 4.5), (10, 10, 0.2), mat=wall)
    # window on the back wall (an evening sky card) with a lattice
    prim("plane", "study_window", (X + 1.6, 4.04, 2.2), (1.4, 1.6, 1), (math.radians(90), 0, 0),
         mat=flat_emit("window_sky", hexc("#3a4a9a"), 1.0), c=coll("NOINK"))
    for k in range(4):
        prim("box", f"lattice_v{k}", (X + 1.6 - 0.7 + 0.466 * k, 4.0, 2.2), (0.05, 0.05, 1.6), mat=wood)
        prim("box", f"lattice_h{k}", (X + 1.6, 4.0, 1.4 + 0.533 * k), (1.4, 0.05, 0.05), mat=wood)
    wl = bpy.data.lights.new("study_window_light", "AREA")
    wl.size, wl.energy, wl.color = 1.5, 60, (0.55, 0.65, 1.0)
    o = bpy.data.objects.new("study_window_light", wl)
    put(o)
    o.location, o.rotation_euler = (X + 1.6, 3.6, 2.4), (math.radians(-80), 0, 0)
    # desk and stool
    prim("box", "desk_top", (X, 1.5, 0.78), (2.4, 1.1, 0.08), mat=wood)
    for sx in (-1, 1):
        for sy in (-1, 1):
            prim("box", f"desk_leg{sx}{sy}", (X + sx * 1.1, 1.5 + sy * 0.45, 0.37), (0.08, 0.08, 0.74), mat=wood)
    prim("cyl", "stool", (X, 2.4, 0.25), (0.6, 0.6, 0.5), mat=paint("stool", hexc("#5a3422")))
    # al-Jazari, seated, writing
    aj = figure("aljazari", (X, 2.35, 0.5), math.radians(180 - 8), H=1.7, main="#2a4f8a", accent="#d8a840",
                hat="turban", beard="#2a1c16", seated=True, skin="a", chars=chars)
    W["aljazari"] = aj
    # open book with the boat drawing, reed pen, ink pot, lamp
    page_m = page_material()
    for s in (-1, 1):
        prim("plane", f"page{s}", (X + 0.1 + s * 0.26, 1.3, 0.83), (0.5, 0.38, 1), (0, s * math.radians(-6), 0),
             mat=page_m if s == 1 else paint("page_text", hexc("#f2e6c8"), var=0.05), c=coll("NOINK") if s == 1 else None)
    prim("box", "book_cover", (X + 0.1, 1.3, 0.81), (1.08, 0.44, 0.02), mat=paint("leather", hexc("#6a2a24")))
    # the bound book on a stand, cover to camera: the 1206 tag
    stand = empty("bookstand", (X - 0.82, 1.2, 0.82), (math.radians(-20), 0, math.radians(8)))
    prim("box", "boundbook", (0, 0, 0.3), (0.46, 0.08, 0.6), mat=paint("leather_b", hexc("#7a2e22"), var=0.1),
         parent=stand)
    prim("box", "boundbook_inlay", (0, -0.045, 0.3), (0.38, 0.01, 0.52), mat=paint("inlay", hexc("#3a1a1a")),
         parent=stand)
    W["tag_1206"] = [text("tag_1206", "1206", 0.16, flat_emit("tag_gold", hexc("#ffd770"), 1.0), (0, -0.055, 0.34),
                          parent=stand)]
    prim("box", "stand_back", (0, 0.08, 0.2), (0.4, 0.04, 0.4), mat=wood, parent=stand)
    prim("cyl", "inkpot", (X + 0.85, 1.25, 0.88), (0.14, 0.14, 0.14), mat=paint("inkpot", hexc("#2a3a5a")))
    between("reed_pen", (X + 0.6, 1.15, 0.84), (X + 0.95, 1.45, 0.9), 0.008, paint("reed", hexc("#d8b070")))
    prim("sphere", "oil_lamp", (X + 0.85, 1.75, 0.86), (0.3, 0.18, 0.12), mat=gold)
    prim("cone", "oil_flame", (X + 0.98, 1.75, 0.97), (0.05, 0.05, 0.12), mat=flat_emit("flame", (1.0, 0.75, 0.3), 1.2),
         c=coll("NOINK"), r1=1.0, r2=0.0)
    ll = bpy.data.lights.new("study_lamp", "POINT")
    ll.energy, ll.color, ll.shadow_soft_size = 70, (1.0, 0.62, 0.3), 0.08
    o = bpy.data.objects.new("study_lamp", ll)
    put(o)
    o.location = (X + 0.95, 1.6, 1.15)
    fill = bpy.data.lights.new("study_fill", "AREA")
    fill.size, fill.energy, fill.color = 3.0, 220, (1.0, 0.82, 0.62)
    o = bpy.data.objects.new("study_fill", fill)
    put(o)
    o.location, o.rotation_euler = (X - 1.2, -2.0, 3.2), (math.radians(50), 0, math.radians(-25))
    # shelves with scrolls, jars, a gear model and a small water clock
    for k in range(3):
        z = 1.3 + 0.65 * k
        prim("box", f"shelf_{k}", (X - 3.25, 2.4, z), (0.4, 2.6, 0.06), mat=wood)
        for j in range(5):
            y = 1.4 + 0.45 * j
            if (j + k) % 3 == 0:
                prim("cyl", f"jar_{k}_{j}", (X - 3.25, y, z + 0.16), (0.2, 0.2, 0.28),
                     mat=paint(f"jar{(j + k) % 2}", hexc(["#2a7a8a", "#c8762a"][(j + k) % 2])))
            else:
                prim("cyl", f"scroll_{k}_{j}", (X - 3.2, y, z + 0.1), (0.14, 0.14, 0.4), (0, math.radians(90), 0),
                     mat=paint("scroll", hexc("#efe0bc")))
    gear(f"gear_model", (X - 2.4, 3.9, 1.6), 0.45, gold)
    prim("cyl", "waterclock", (X + 2.6, 3.7, 0.9), (0.6, 0.6, 1.8), mat=paint("clock_brass", hexc("#c89a40"),
                                                                                metal=0.4, rough=0.4))
    prim("sphere", "waterclock_top", (X + 2.6, 3.7, 1.95), (0.6, 0.6, 0.6), mat=MATS["tile_teal"])
    prim("box", "study_rug", (X, 1.2, 0.01), (4.0, 3.0, 0.02), mat=MATS["rug"])
    prim("box", "chest", (X - 2.4, 0.2, 0.3), (0.9, 0.6, 0.6), mat=wood)
    prim("box", "chest_band", (X - 2.4, 0.2, 0.45), (0.92, 0.62, 0.06), mat=gold)
    prim("cyl", "hanging_lantern", (X - 0.9, 0.6, 3.3), (0.3, 0.3, 0.45), mat=gold, v=8)
    between("lantern_chain", (X - 0.9, 0.6, 3.5), (X - 0.9, 0.6, 4.4), 0.01, gold, v=6)
    prim("cyl", "compass_a", (X + 0.55, 1.65, 0.83), (0.3, 0.3, 0.01), mat=paint("brass", hexc("#d0a040"), metal=0.5,
                                                                                  rough=0.3))


def page_material():
    """the page with a sepia line drawing of the boat (drawn with PIL, deterministic)"""
    from PIL import Image, ImageDraw
    path = Path(bpy.app.tempdir or "/tmp") / "boat_drawing.png"
    W_, H_ = 1000, 760
    im = Image.new("RGB", (W_, H_), (242, 230, 200))
    d = ImageDraw.Draw(im)
    ink = (92, 52, 30)
    d.rectangle((30, 30, W_ - 30, H_ - 30), outline=(170, 60, 40), width=8)
    d.arc((140, 340, 860, 620), 0, 180, fill=ink, width=10)            # hull
    d.line((150, 480, 850, 480), fill=ink, width=8)                     # deck
    d.line((120, 470, 70, 380), fill=ink, width=8)
    d.line((880, 470, 930, 380), fill=ink, width=8)
    for x in (220, 780):
        d.line((x, 480, x, 200), fill=ink, width=7)                     # canopy posts
    d.polygon(((180, 200), (820, 200), (500, 110)), outline=ink, width=8)
    for i, x in enumerate((300, 420, 580, 700)):                        # four musicians
        d.ellipse((x - 28, 330, x + 28, 386), outline=ink, width=7)
        d.line((x, 386, x, 470), fill=ink, width=7)
        d.line((x - 40, 420, x + 40, 420), fill=ink, width=6)
        if i >= 2:
            d.ellipse((x - 34, 432, x + 34, 470), outline=(170, 60, 40), width=6)
    for k in range(4):                                                  # water
        y = 640 + 22 * k
        d.line([(60 + 40 * j, y + (8 if j % 2 else -8)) for j in range(23)], fill=(60, 90, 130), width=5)
    im.save(path)
    m = bpy.data.materials.new("page_drawing")
    m.use_nodes = True
    nt = m.node_tree
    b = _principled(m)
    b.inputs["Roughness"].default_value = 0.8
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(path))
    tex.image.pack()
    nt.links.new(tex.outputs["Color"], b.inputs["Base Color"])
    MATS["page_drawing"] = m
    return m


def gear(name, loc, r, mat, axis="y", teeth=12, parent=None):
    g = empty(name, loc, (math.radians(90), 0, 0) if axis == "y" else ((0, math.radians(90), 0) if axis == "x"
                                                                         else (0, 0, 0)), parent=parent)
    prim("cyl", f"{name}_disc", (0, 0, 0), (2 * r, 2 * r, 0.12 * r + 0.04), mat=mat, parent=g, v=24)
    for k in range(teeth):
        a = 2 * math.pi * k / teeth
        prim("box", f"{name}_t{k}", (math.cos(a) * r, math.sin(a) * r, 0), (0.22 * r, 0.22 * r, 0.12 * r + 0.04),
             (0, 0, a), mat=mat, parent=g)
    prim("cyl", f"{name}_hub", (0, 0, 0), (0.3 * r, 0.3 * r, 0.3 * r + 0.06), mat=MATS.get("ink_dark") or mat,
         parent=g, v=12)
    return g


def build_cutaway():
    CUR["coll"] = coll("CUTAWAY")
    chars = coll("CHARS")
    X = X_CUT
    hull_in = paint("hull_inside", hexc("#6a3a26"), kind="planks", brick=(1.3, 0.22), space="world", plane="xz",
                    var=0.1, c2="#5a3020", mortar="#2a140c")
    beam = paint("beam", hexc("#8a5a34"), var=0.1)
    gold = MATS["gold"]
    iron = paint("iron", hexc("#4a5060"), var=0.08, metal=0.5, rough=0.45)
    wat = water_mat("water_mech", (0.18, 0.55, 0.85), emit=0.15)
    W["water_mats"].append(wat)
    # the hull cut open: back planks, floor, ribs, deck above
    prim("box", "cut_back", (X + 0.2, 1.6, 2.0), (6.0, 0.2, 5.2), mat=hull_in)
    prim("box", "cut_floor", (X + 0.2, 0.6, -0.15), (6.0, 2.6, 0.3), mat=hull_in)
    for k, x in enumerate((-2.2, 0.0 - 0.6, 1.2, 2.6)):
        prim("box", f"rib_{k}", (X + x, 1.4, 2.0), (0.18, 0.25, 4.8), mat=beam)
    prim("box", "cut_deck", (X + 0.2, 0.7, 4.05), (5.0, 1.8, 0.14), mat=paint("deck_cut", hexc("#d9a35e"),
                                                                               kind="planks", brick=(0.8, 0.12)))
    prim("box", "deck_edge", (X + 0.2, -0.2, 3.95), (5.0, 0.06, 0.3), mat=gold)
    # mini musicians on the deck
    W["mini"] = []
    cols = ["#2e6f8e", "#7a2f5a", "#2f7a4a", "#b0662a"]
    for i, x in enumerate((-0.85, -0.15, 0.55, 1.25)):
        P = figure(f"mini{i}", (X + x, 0.7, 4.12), math.radians(180), H=0.55, main=cols[i], hat="fez", mech=True,
                   chars=chars)
        W["mini"].append(P)
        if i >= 2:
            prim("cyl", f"mini_drum{i}", (X + x, 0.52, 4.38), (0.22, 0.22, 0.16), mat=MATS["drum"])
    # tank (cut open: no front wall), its water, the spout
    tank = paint("tank_copper", hexc("#c07040"), var=0.08, metal=0.4, rough=0.4)
    tx, tz = X - 0.6, 3.0
    prim("box", "tank_back", (tx, 1.0, tz), (1.0, 0.06, 0.9), mat=tank)
    prim("box", "tank_bottom", (tx, 0.6, tz - 0.45), (1.0, 0.8, 0.06), mat=tank)
    for s in (-1, 1):
        prim("box", f"tank_side{s}", (tx + s * 0.5, 0.6, tz), (0.06, 0.8, 0.9), mat=tank)
    prim("box", "tank_rim", (tx, 0.2, tz + 0.45), (1.06, 0.06, 0.06), mat=tank)
    prim("box", "tank_rim_b", (tx, 0.2, tz - 0.45), (1.06, 0.06, 0.06), mat=tank)
    W["tank_water"] = prim("box", "tank_water", (tx, 0.62, tz - 0.42), (0.92, 0.72, 1.0), mat=wat)
    W["tank_water_base"] = (tz - 0.42)
    between("spout", (tx + 0.5, 0.6, tz - 0.38), (tx + 0.78, 0.6, tz - 0.44), 0.035, iron, v=10)
    W["drops"] = [prim("sphere", f"drop{k}", (tx + 0.8, 0.6, tz - 0.5), (0.05, 0.05, 0.07), mat=wat, v=10,
                       c=coll("NOINK")) for k in range(4)]
    W["drop_x"], W["drop_z0"] = tx + 0.8, tz - 0.5
    # tipping bucket on a pivot (axis along y)
    bx, bz = X + 0.15, 2.0
    piv = empty("bucket_pivot", (bx, 0.6, bz))
    W["bucket"] = piv
    bucket = paint("bucket_wood", hexc("#b88a4a"), kind="planks", brick=(0.5, 0.1), plane="xz", var=0.1)
    prim("box", "bucket_bottom", (0, 0, -0.42), (0.56, 0.46, 0.05), mat=bucket, parent=piv)
    prim("box", "bucket_back", (0, 0.21, -0.2), (0.56, 0.04, 0.46), mat=bucket, parent=piv)
    prim("box", "bucket_front", (0, -0.21, -0.2), (0.56, 0.04, 0.46), mat=bucket, parent=piv)
    for s in (-1, 1):
        prim("box", f"bucket_side{s}", (s * 0.28, 0, -0.2), (0.04, 0.46, 0.46), mat=bucket, parent=piv)
    prim("box", "bucket_band", (0, -0.235, -0.2), (0.6, 0.01, 0.06), mat=iron, parent=piv)
    W["bucket_water"] = prim("box", "bucket_water", (0, 0, -0.4), (0.5, 0.4, 1.0), mat=wat, parent=piv)
    between("bucket_axle", (bx, 0.1, bz), (bx, 1.5, bz), 0.025, iron, v=10)
    prim("box", "bucket_post", (bx, 1.45, bz - 0.9), (0.12, 0.12, 1.9), mat=beam)
    W["tag_half"] = [prim("box", "half_plate", (0, -0.245, -0.2), (0.5, 0.012, 0.22), mat=MATS["plate_dark"],
                          parent=piv),
                     text("tag_half", "½ HOUR", 0.11, MATS["tag_cream"], (0, -0.255, -0.2), parent=piv)]
    # rushing water from the bucket lip onto the wheel
    W["rush"] = prim("cyl", "rush", (0, 0, 0), (0.12, 0.08, 1.0), mat=wat, c=coll("NOINK"), v=10)
    # scoop wheel (axis along y), its shafts and gears
    wx, wz = X + 0.4, 0.85
    wheel = empty("wheel", (wx, 0.6, wz))
    W["wheel"] = wheel
    prim("cyl", "wheel_rim", (0, 0, 0), (1.25, 0.08, 1.25), (math.radians(90), 0, 0), mat=beam, parent=wheel, v=32)
    prim("cyl", "wheel_hub", (0, 0, 0), (0.22, 0.5, 0.22), (math.radians(90), 0, 0), mat=iron, parent=wheel)
    for k in range(8):
        a = 2 * math.pi * k / 8
        between(f"spoke{k}", (0, 0, 0), (0.6 * math.cos(a), 0, 0.6 * math.sin(a)), 0.03, beam, parent=wheel, v=8)
        sc = empty(f"scoop{k}", (0.66 * math.cos(a), 0, 0.66 * math.sin(a)), (0, -a, 0), parent=wheel)
        prim("box", f"scoop{k}_b", (0, 0, 0), (0.06, 0.34, 0.22), mat=bucket, parent=sc)
        prim("box", f"scoop{k}_c", (0.08, 0, -0.1), (0.2, 0.34, 0.04), mat=bucket, parent=sc)
    prim("box", "sump", (wx, 0.6, 0.05), (1.6, 1.0, 0.25), mat=wat)
    prim("box", "sump_wall", (wx, 0.08, 0.05), (1.7, 0.06, 0.32), mat=beam)
    hs = empty("hshaft", (0, 0, 0))
    W["hshaft"] = hs
    between("hshaft_rod", (wx, 0.25, wz), (X - 1.55, 0.25, wz), 0.045, iron, v=12)
    W["gear_a"] = gear("gear_a", (X - 1.55, 0.25, wz), 0.28, gold, axis="x")
    W["gear_b"] = gear("gear_b", (X - 1.55, 0.25, wz + 0.36), 0.28, gold, axis="z")
    between("vshaft", (X - 1.55, 0.25, wz + 0.36), (X - 1.55, 0.25, 4.0), 0.045, iron, v=12)
    W["vshaft_marks"] = []
    for k, z in enumerate((1.8, 2.6, 3.4)):
        W["vshaft_marks"].append(prim("box", f"vmark{k}", (X - 1.55, 0.25, z), (0.14, 0.14, 0.05), mat=gold))
    # props: barrels, rope coil, pulley, lantern
    for k, (x, y) in enumerate(((X + 2.2, 0.9), (X + 2.6, 0.3))):
        prim("cyl", f"barrel{k}", (x, y, 0.45), (0.7, 0.7, 0.9), mat=paint("barrel", hexc("#9a6a3a"), kind="planks",
                                                                             brick=(0.15, 2.0), plane="xz"))
        prim("torus", f"barrel_band{k}", (x, y, 0.65), (0.72, 0.72, 1), mat=iron, r1=0.05)
    prim("torus", "rope", (X - 2.3, 0.7, 0.08), (0.8, 0.8, 1.2), mat=paint("rope", hexc("#c8a060"), scale=30),
         r1=0.12)
    prim("cyl", "pulley", (X + 1.7, 1.3, 3.4), (0.4, 0.1, 0.4), (math.radians(90), 0, 0), mat=beam)
    prim("box", "cut_lantern", (X + 2.4, 1.3, 2.8), (0.25, 0.25, 0.35), mat=gold)
    prim("sphere", "cut_lantern_glow", (X + 2.4, 1.16, 2.8), (0.18, 0.1, 0.24), mat=MATS["lantern_glow"],
         c=coll("NOINK"))
    for nm, loc, rot, size, en, col in (
            ("cut_key", (X - 2.5, -3.5, 5.0), (math.radians(55), 0, math.radians(-30)), 4.0, 900, (0.75, 0.85, 1.0)),
            ("cut_warm", (X + 2.6, -0.6, 2.6), (math.radians(80), 0, math.radians(60)), 1.0, 120, (1.0, 0.6, 0.3))):
        ld = bpy.data.lights.new(nm, "AREA")
        ld.size, ld.energy, ld.color = size, en, col
        o = bpy.data.objects.new(nm, ld)
        put(o)
        o.location, o.rotation_euler = loc, rot


def build_pegs():
    CUR["coll"] = coll("PEGS")
    chars = coll("CHARS")
    X = X_PEGS
    gold, iron, beam = MATS["gold"], MATS["iron"], MATS["beam"]
    prim("box", "pegs_wall", (X, 2.4, 2.0), (8, 0.2, 5), mat=paint("workshop_wall", hexc("#3e5a7a"), kind="brick",
                                                                    brick=(0.5, 0.25), space="world", plane="xz",
                                                                    var=0.06, mortar="#2e4460", c2="#45628a"))
    prim("box", "pegs_floor", (X, 0.5, -0.05), (8, 6, 0.1), mat=MATS["floor_planks"])
    prim("box", "pegs_table", (X, 0.7, 0.42), (2.6, 1.6, 0.08), mat=paint("table_wood", hexc("#9a6238"),
                                                                           kind="planks", brick=(1.0, 0.15)))
    for sx in (-1, 1):
        for sy in (-1, 1):
            prim("box", f"ptable_leg{sx}{sy}", (X + sx * 1.2, 0.7 + sy * 0.7, 0.19), (0.08, 0.08, 0.38), mat=beam)
        prim("box", f"bearing{sx}", (X + sx * 0.55, 0.6, 0.66), (0.1, 0.25, 0.42), mat=beam)
    drum = empty("pegdrum", (X, 0.6, 0.9), (0, 0, 0))
    W["pegdrum"] = drum
    prim("cyl", "pegdrum_body", (0, 0, 0), (0.6, 0.6, 1.0), (0, math.radians(90), 0),
         mat=paint("pegdrum_wood", hexc("#c89a5a"), kind="planks", brick=(0.1, 0.6), plane="yz", var=0.1),
         parent=drum, v=32)
    for k in range(12):  # decorative ring of holes
        a = 2 * math.pi * k / 12
        prim("sphere", f"hole{k}", (-0.2, 0.3 * math.cos(a), 0.3 * math.sin(a)), (0.04, 0.04, 0.04), mat=MATS["ink_dark"],
             parent=drum, v=8)
    W["pegs"] = []
    for k in range(6):
        pg = empty(f"peg{k}", (0.15, 0, 0), parent=drum)
        prim("cyl", f"peg{k}_rod", (0, 0, 0.34), (0.07, 0.07, 0.12), mat=MATS["drum"], parent=pg, v=10)
        W["pegs"].append(pg)
    between("pegdrum_axle", (X - 0.65, 0.6, 0.9), (X + 0.65, 0.6, 0.9), 0.03, iron, v=10)
    # lever riding on the pegs, a push rod up to the drummer's arm
    lv = empty("lever", (X + 0.15, 1.3, 1.32))
    W["lever"] = lv
    between("lever_arm", (0, 0, 0), (0, -0.72, 0), 0.03, iron, parent=lv, v=10)
    prim("sphere", "lever_tip", (0, -0.72, -0.04), (0.08, 0.08, 0.08), mat=gold, parent=lv)
    prim("box", "lever_post", (X + 0.15, 1.3, 0.85), (0.1, 0.1, 0.9), mat=beam)
    W["rod"] = prim("cyl", "pushrod", (0, 0, 0), (0.04, 0.04, 1.0), mat=iron, v=8)
    prim("box", "upper_platform", (X + 0.15, 0.85, 1.85), (1.4, 1.0, 0.08), mat=paint("platform", hexc("#7a4a2a")))
    for sx in (-1, 1):
        prim("box", f"platform_post{sx}", (X + 0.15 + sx * 0.65, 1.3, 1.15), (0.08, 0.08, 1.4), mat=beam)
    P = figure("pegdrummer", (X + 0.15, 0.95, 1.89), math.radians(180), H=1.0, main="#2f7a4a", hat="fez", mech=True,
               chars=chars)
    W["pegdrummer"] = P
    prim("cyl", "peg_drum_instr", (X + 0.15, 0.62, 2.3), (0.38, 0.38, 0.3), mat=MATS["drum"])
    prim("cyl", "peg_drum_skin", (X + 0.15, 0.62, 2.455), (0.36, 0.36, 0.01), mat=MATS["drum_skin"])
    for side in ("a", "b"):
        between(f"pegstick{side}", (0, 0, 0), (0, -0.05, -0.2), 0.01, MATS["wood_dark"], parent=P[f"hand{side}"], v=6)
    # the MODERN MODEL plaque on the table, front left
    pl = empty("plaque", (X - 0.75, 0.05, 0.62), (math.radians(-10), 0, math.radians(12)))
    prim("box", "plaque_board", (0, 0, 0), (0.78, 0.04, 0.24), mat=MATS["plate_dark"], parent=pl)
    prim("box", "plaque_foot", (0, 0.06, -0.15), (0.3, 0.12, 0.06), mat=beam, parent=pl)
    W["tag_model"] = [text("tag_model", "MODERN MODEL", 0.085, MATS["tag_cream"], (0, -0.025, 0), parent=pl)]
    # tools and spare parts
    prim("box", "peg_box", (X + 0.9, 0.2, 0.52), (0.4, 0.3, 0.12), mat=MATS["study_wood"])
    for k in range(5):
        prim("cyl", f"spare_peg{k}", (X + 0.78 + 0.06 * k, 0.2, 0.6), (0.05, 0.05, 0.1), mat=MATS["drum"], v=8)
    between("ruler", (X - 1.1, 0.9, 0.47), (X - 0.4, 1.2, 0.47), 0.02, paint("ruler", hexc("#e8d090")), v=4)
    gear("spare_gear", (X + 1.0, 1.2, 0.5), 0.18, gold, axis="z")
    prim("cyl", "mallet_head", (X - 1.0, 0.35, 0.52), (0.12, 0.12, 0.25), (0, math.radians(90), 0), mat=beam)
    between("mallet_handle", (X - 1.0, 0.35, 0.52), (X - 1.0, -0.05, 0.5), 0.015, MATS["wood_dark"], v=6)
    for nm, loc, rot, size, en, col in (
            ("peg_key", (X + 2.0, -2.4, 3.2), (math.radians(55), 0, math.radians(35)), 3.0, 500, (0.9, 0.92, 1.0)),
            ("peg_warm", (X - 1.8, -0.4, 1.6), (math.radians(80), 0, math.radians(-65)), 1.0, 90, (1.0, 0.62, 0.3))):
        ld = bpy.data.lights.new(nm, "AREA")
        ld.size, ld.energy, ld.color = size, en, col
        o = bpy.data.objects.new(nm, ld)
        put(o)
        o.location, o.rotation_euler = loc, rot


def build_archive():
    CUR["coll"] = coll("ARCHIVE")
    chars = coll("CHARS")
    X = X_ARCH
    prim("box", "arch_floor", (X, 1.0, -0.05), (10, 10, 0.1), mat=MATS["floor_planks"])
    prim("box", "arch_back", (X, 3.6, 2.2), (10, 0.3, 4.6), mat=paint("arch_wall", hexc("#d9d2c0"), var=0.05))
    prim("box", "arch_ceiling", (X, 1.0, 4.4), (10, 10, 0.2), mat=MATS["arch_wall"])
    for s in (-1, 1):
        prim("box", f"arch_side{s}", (X + s * 4.0, 1.0, 2.2), (0.3, 10, 4.6), mat=MATS["arch_wall"])
    spines = ["#a83a32", "#2a5a8a", "#d8a040", "#3a7a4a", "#6a3a7a", "#e0d0b0"]
    shelf = paint("shelf_white", hexc("#5a3a2a"))
    for k in range(4):
        z = 0.5 + 0.85 * k
        prim("box", f"bookshelf_{k}", (X, 3.3, z), (6.0, 0.45, 0.05), mat=shelf)
        x = X - 2.9
        j = 0
        while x < X + 2.9:
            w = 0.08 + 0.04 * ((j * 7 + k * 3) % 4)
            h = 0.5 + 0.08 * ((j * 5 + k) % 3)
            prim("box", f"spine_{k}_{j}", (x + w / 2, 3.25, z + h / 2 + 0.025), (w, 0.3, h),
                 mat=paint(f"spine{(j + k) % 6}", hexc(spines[(j + k) % 6]), var=0.05))
            x += w + 0.01
            j += 1
    prim("box", "arch_table", (X, 1.2, 0.76), (2.2, 1.1, 0.06), mat=MATS["table_wood"])
    for sx in (-1, 1):
        for sy in (-1, 1):
            prim("box", f"atable_leg{sx}{sy}", (X + sx * 1.0, 1.2 + sy * 0.45, 0.37), (0.07, 0.07, 0.74),
                 mat=MATS["wood_dark"])
    for s in (-1, 1):
        prim("plane", f"apage{s}", (X + s * 0.26, 1.15, 0.8), (0.5, 0.38, 1), (0, s * math.radians(-6), 0),
             mat=MATS["page_drawing"] if s == 1 else MATS["page_text"], c=coll("NOINK") if s == 1 else None)
    prim("box", "abook_cover", (X, 1.15, 0.785), (1.08, 0.44, 0.02), mat=MATS["leather"])
    prim("cyl", "desk_lamp_base", (X + 0.85, 1.4, 0.82), (0.2, 0.2, 0.04), mat=paint("lamp_green", hexc("#2a6a4a")))
    between("desk_lamp_arm", (X + 0.85, 1.4, 0.82), (X + 0.7, 1.3, 1.25), 0.015, MATS["gold"], v=6)
    prim("cone", "desk_lamp_shade", (X + 0.65, 1.25, 1.25), (0.3, 0.3, 0.18), (math.radians(30), 0, 0),
         mat=MATS["lamp_green"], r1=1.0, r2=0.4)
    for k in range(3):
        prim("box", f"note_{k}", (X - 0.75 + 0.12 * k, 0.95 - 0.05 * k, 0.8 + 0.005 * k), (0.21, 0.29, 0.004),
             (0, 0, 0.2 * k - 0.2), mat=paint("note", hexc("#f6f2e6"), var=0.02))
    prim("cyl", "mug", (X - 0.85, 1.5, 0.85), (0.14, 0.14, 0.16), mat=paint("mug", hexc("#c84a3a")))
    prim("box", "laptopless_tablet", (X + 0.4, 0.8, 0.8), (0.3, 0.22, 0.01), mat=MATS["ink_dark"])
    W["hist_elder"] = figure("hist_elder", (X - 0.75, 1.95, 0.0), math.radians(180 + 18), H=1.68, kind="modern",
                             main="#7a5a8a", hair="#d8d4cc", glasses=True, skin="c", chars=chars)
    W["hist_young"] = figure("hist_young", (X + 0.8, 1.95, 0.0), math.radians(180 - 18), H=1.55, kind="modern",
                             main="#d8763a", hair="#2a1a14", skin="b", chars=chars)
    for nm, loc, rot, size, en, col in (
            ("arch_key", (X - 1.5, -2.0, 3.6), (math.radians(50), 0, math.radians(-25)), 3.0, 420, (1.0, 0.86, 0.68)),
            ("arch_rim", (X + 2.5, 2.8, 3.0), (math.radians(-60), 0, math.radians(140)), 1.5, 160, (0.6, 0.72, 1.0))):
        ld = bpy.data.lights.new(nm, "AREA")
        ld.size, ld.energy, ld.color = size, en, col
        o = bpy.data.objects.new(nm, ld)
        put(o)
        o.location, o.rotation_euler = loc, rot
    pl = bpy.data.lights.new("arch_desklamp", "POINT")
    pl.energy, pl.color, pl.shadow_soft_size = 25, (1.0, 0.75, 0.45), 0.05
    o = bpy.data.objects.new("arch_desklamp", pl)
    put(o)
    o.location = (X + 0.62, 1.2, 1.12)


# ================================================================================================================
# moods: sky, sun and practicals per act
# ================================================================================================================
MOODS = {
    #          horizon     zenith      sky   sun color          sun  sun rot (x, z) deg   pool lamps  exposure
    "dusk":   ("#f08a68", "#3a3a7a", 1.0, (1.0, 0.66, 0.46), 3.4, (70, -35), 30, 0.0),
    "night":  ("#3a5ac8", "#0e1648", 1.3, (0.62, 0.72, 1.0), 1.8, (50, 30), 70, 0.25),
    "golden": ("#ffc27a", "#7aa6e0", 1.0, (1.0, 0.80, 0.55), 4.2, (66, -40), 6, 0.0),
    "lamp":   ("#2a3a7a", "#101a40", 0.6, (0.7, 0.75, 1.0), 0.0, (50, 0), 0, 0.0),
    "cold":   ("#9ab8e8", "#4a6aa8", 0.9, (0.85, 0.9, 1.0), 2.0, (40, 25), 0, 0.0),
}


def build_world():
    sc = bpy.context.scene
    w = bpy.data.worlds.new("sky")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    bg = nt.nodes["Background"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Generated"], sep.inputs[0])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 0.0, 0.6
    nt.links.new(sep.outputs["Z"], mr.inputs["Value"])
    hz = nt.nodes.new("ShaderNodeRGB")
    hz.name = "Horizon"
    zn = nt.nodes.new("ShaderNodeRGB")
    zn.name = "Zenith"
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    nt.links.new(mr.outputs["Result"], mix.inputs["Factor"])
    nt.links.new(hz.outputs[0], mix.inputs["A"])
    nt.links.new(zn.outputs[0], mix.inputs["B"])
    nt.links.new(mix.outputs["Result"], bg.inputs["Color"])
    W["world_nt"], W["bg"], W["hz"], W["zn"] = nt, bg, hz, zn
    sd = bpy.data.lights.new("sun", "SUN")
    sd.angle = math.radians(1.5)
    so = bpy.data.objects.new("sun", sd)
    put(so, c=sc.collection)
    W["sun"], W["sun_d"] = so, sd


# ================================================================================================================
# per-frame state
# ================================================================================================================
class Keys:
    """collects per-frame values; flushes them into f-curves in one pass"""

    def __init__(self):
        self.data = {}  # (id, path, index) -> {frame: value}
        self.frame = 1
        self.constant = set()  # (id, path) keyed with constant interpolation

    def __call__(self, idb, path, value, const=False):
        if isinstance(value, (bool, int, float)):
            self._put(idb, path, -1, value)
        else:
            for i, v in enumerate(value):
                self._put(idb, path, i, v)
        if const:
            self.constant.add((idb.name_full if hasattr(idb, "name_full") else str(idb), path))

    def _put(self, idb, path, i, v):
        key = (idb, path, i)
        self.data.setdefault(key, {})[self.frame] = float(v)

    def flush(self, cut_frames):
        by_id = {}
        for (idb, path, i), fv in self.data.items():
            by_id.setdefault(idb, []).append((path, i, fv))
        for idb, chans in by_id.items():
            ad = idb.animation_data_create()
            act = bpy.data.actions.new(f"A_{idb.name}")
            ad.action = act
            fcs = _fcurves(act, idb)
            for path, i, fv in chans:
                frames = sorted(fv)
                fc = fcs.new(path, index=max(i, 0))
                fc.keyframe_points.add(len(frames))
                flat = []
                for f in frames:
                    flat += [f, fv[f]]
                fc.keyframe_points.foreach_set("co", flat)
                const = path in ("hide_render", "hide_viewport") or (
                    (idb.name_full if hasattr(idb, "name_full") else str(idb), path) in self.constant)
                for kp, f in zip(fc.keyframe_points, frames):
                    kp.interpolation = "CONSTANT" if (const or f in cut_frames) else "LINEAR"
                fc.update()


def _fcurves(act, idb):
    try:  # Blender 4.4+ slotted actions
        slot = act.slots.new(id_type=idb.id_type, name=idb.name[:60])
        idb.animation_data.action_slot = slot
        layer = act.layers.new("L")
        strip = layer.strips.new(type="KEYFRAME")
        return strip.channelbag(slot, ensure=True).fcurves
    except AttributeError:
        return act.fcurves


def setup_eyes():
    for P in all_figures():
        for e in P["eyes"]:
            e["s0"] = tuple(e.scale)


def all_figures():
    out = list(W["musicians"]) + list(W["guests"]) + list(W["mini"]) + [W["aljazari"], W["pegdrummer"],
                                                                      W["hist_elder"], W["hist_young"]]
    return out


def word_t(plan_words, word, nth=1, after=0.0):
    k = 0
    for w, t, e in plan_words:
        if t >= after and norm(w) == norm(word):
            k += 1
            if k == nth:
                return t
    raise KeyError(word)


def norm(w):
    import re
    return re.sub(r"[^a-z0-9'-]", "", w.lower())


class Story:
    def __init__(self, plan):
        self.plan = plan
        self.words = plan["words"]
        self.shots = {s["id"]: s for s in plan["shots"]}
        S = self.shots
        wt = lambda w, n=1, after=0.0: word_t(self.words, w, n, after)
        self.t_tips = wt("tips")
        self.t_drums = wt("drums", 1, S["S10"]["t"])
        self.t_pegmove = wt("move", 1, S["S08"]["t"])
        self.t_argue = wt("argue")
        self.t_tags = {t["text"]: t["t"] for t in plan["tags"]}
        self.end = plan["duration_s"]

    # ---- mechanism ---------------------------------------------------------------------------------------------
    def tip_angle(self, t):
        a = t - self.t_tips
        if a < 0:
            return 0.0
        if a < 0.45:
            return math.radians(72) * ease(a / 0.45)
        if a < 1.9:
            return math.radians(72)
        if a < 2.6:
            return math.radians(72) * (1 - ease((a - 1.9) / 0.7))
        return 0.0

    def bucket_fill(self, t):
        s6, s7 = self.shots["S06"]["t"], self.shots["S07"]["t"]
        a = t - self.t_tips
        if a < 0:
            return 0.45 + 0.4 * clamp((t - s6) / max(0.1, self.t_tips - s6))
        if a < 0.5:
            return 0.85 * (1 - a / 0.5)
        return min(0.85, 0.05 + 0.75 * clamp((t - (self.t_tips + 2.6)) / max(1.0, self.shots["S07"]["end"] - self.t_tips - 2.6)))

    def wheel_speed(self, t):
        ts = self.t_tips + 0.3
        if t < ts:
            return 0.0
        a = t - ts
        return 0.45 * (1 - math.exp(-a / 0.35)) * (0.35 + 0.65 * math.exp(-a / 7.0))

    def wheel_angle(self, t):
        ts = self.t_tips + 0.3
        if t <= ts:
            return 0.0
        n = 240
        h = (t - ts) / n
        return 2 * math.pi * sum(self.wheel_speed(ts + (i + 0.5) * h) for i in range(n)) * h

    # ---- peg drum ----------------------------------------------------------------------------------------------
    def peg_angles(self, t):
        A = [0, 60, 120, 180, 240, 300]
        B = [0, 40, 120, 160, 240, 280]
        u = ease(clamp((t - self.t_pegmove) / 0.6))
        return [math.radians(a + (b - a) * u) for a, b in zip(A, B)]

    def peg_drum_angle(self, t):
        return 2 * math.pi * 0.22 * (t - self.shots["S08"]["t"])

    def lever_lift(self, t):
        th = self.peg_drum_angle(t)
        lift = 0.0
        for a in self.peg_angles(t):
            phi = (th + a) % (2 * math.pi)
            dphi = abs(((phi - math.pi / 2) + math.pi) % (2 * math.pi) - math.pi)  # distance from the top
            lift = max(lift, 1 - smooth(0.0, 0.33, dphi))
        return lift


def drummer_hit(t, freq, phase0):
    """0..1 stick height: a quick strike at each beat, slow lift"""
    ph = ((t - phase0) * freq) % 1.0
    return smooth(0.0, 0.18, ph) * (1 - smooth(0.62, 1.0, ph)) if ph < 1 else 0.0


def pose_frame(K, st, shot, t):
    S = st.shots
    # ---- mood (sky, sun, pool lamps, exposure)
    hz, zn, sky, sun_c, sun_e, (rx, rz), lamps, expo = MOODS[shot["mood"]]
    K(W["world_nt"], 'nodes["Horizon"].outputs[0].default_value', hexc(hz), const=True)
    K(W["world_nt"], 'nodes["Zenith"].outputs[0].default_value', hexc(zn), const=True)
    K(W["world_nt"], 'nodes["Background"].inputs[1].default_value', sky, const=True)
    K(W["sun_d"], "color", sun_c, const=True)
    K(W["sun_d"], "energy", sun_e, const=True)
    K(W["sun"], "rotation_euler", (math.radians(rx), 0, math.radians(rz)), const=True)
    K(W["pool_lamp"], "energy", lamps, const=True)
    K(bpy.context.scene, "view_settings.exposure", expo, const=True)
    for m in W["water_mats"]:
        K(m.node_tree, 'nodes["WaveNoise"].inputs["W"].default_value', 0.35 * t)
    # ---- tags appear at their moment and leave with it
    tags = st.t_tags
    vis = {
        "tag_1206": S["S03"]["t"] <= t < S["S05"]["t"] and t >= tags["1206"] - 0.35,
        "tag_half": S["S07"]["t"] <= t < S["S08"]["t"],
        "tag_model": S["S08"]["t"] <= t < S["S09"]["t"],
        "tag_800": t >= tags["800 YEARS"] - 0.35,
    }
    for k, on in vis.items():
        for o in W[k]:
            if o.type == "FONT":
                K(o, "hide_render", not on)
    # ---- boat
    K(W["boat"], "location", (0.06 * math.sin(0.4 * t), 2.0, 0.035 * math.sin(2 * math.pi * 0.25 * t)))
    K(W["boat"], "rotation_euler", (math.radians(1.0) * math.sin(2 * math.pi * 0.21 * t + 1), 0,
                                     math.radians(1.5) * math.sin(0.15 * t)))
    # musicians: drummers on a steady 1.4 Hz beat that lands on "drums"
    m = W["musicians"]
    for i, P in enumerate(m):
        blink(K, P, t, i + 3)
        breathe(K, P, t, i)
    for j, P in enumerate(m[2:]):
        for side, off in (("a", 0.0), ("b", 0.5)):
            h = drummer_hit(t, 1.4, st.t_drums + off / 1.4 + j * 0.25 / 1.4)
            arm(K, P, side, -0.75 - 0.15 * h, 0.12, 0.0, -0.55 - 1.0 * h)
        K(P["head"], "rotation_euler", (0.05 * math.sin(2 * math.pi * 0.7 * t + j), 0, 0))
    hp = m[0]
    pl = math.sin(2 * math.pi * 0.9 * t)
    arm(K, hp, "a", -0.55 + 0.08 * pl, 0.35, 0.3, -0.7)
    arm(K, hp, "b", -0.6 - 0.08 * pl, 0.1, -0.3, -0.85)
    K(hp["head"], "rotation_euler", (0.04, 0, -0.25 + 0.05 * pl))
    fl = m[1]
    arm(K, fl, "a", -1.05, 0.25, 0.9, -1.45)
    arm(K, fl, "b", -1.0, 0.1, -0.9, -1.5)
    K(fl["head"], "rotation_euler", (0.05 * math.sin(2 * math.pi * 0.5 * t), 0, 0))
    # guests: idle, one lifts a cup now and then
    for i, g in enumerate(W["guests"]):
        blink(K, g, t, 10 + i)
        breathe(K, g, t, 10 + i)
        lift = smooth(0, 0.6, (t + 2 * i) % 6.0) * (1 - smooth(2.2, 2.8, (t + 2 * i) % 6.0))
        arm(K, g, "a", -0.4 - 0.9 * lift, 0.15, 0.0, -0.9 - 0.6 * lift)
        arm(K, g, "b", -0.35, 0.18, 0.0, -0.8)
        K(g["head"], "rotation_euler", (0.03, 0, 0.12 * math.sin(0.3 * t + i)))
    # ---- al-Jazari writing
    aj = W["aljazari"]
    blink(K, aj, t, 21)
    breathe(K, aj, t, 21)
    wr = math.sin(2 * math.pi * 1.1 * t)
    arm(K, aj, "a", -0.9 + 0.04 * wr, 0.18, 0.25 + 0.06 * wr, -0.85)
    arm(K, aj, "b", -0.7, 0.2, -0.3, -0.9)
    K(aj["head"], "rotation_euler", (0.22 + 0.03 * math.sin(0.8 * t), 0, 0.12 * math.sin(0.35 * t)))
    # ---- cutaway: tank, drips, bucket, rush, wheel, shafts, mini musicians
    lvl = 0.86 - 0.2 * clamp((t - S["S06"]["t"]) / max(1.0, S["S07"]["end"] - S["S06"]["t"]))
    tw = W["tank_water"]
    K(tw, "scale", (0.92, 0.72, lvl))
    K(tw, "location", (tw.location.x, tw.location.y, W["tank_water_base"] + lvl / 2 - 0.0))
    fall = 0.42
    for k, d in enumerate(W["drops"]):
        ph = ((t + k * 0.13) % 0.52) / fall
        on = ph < 1.0
        K(d, "location", (W["drop_x"], 0.6, W["drop_z0"] - 0.45 * ph * ph))
        K(d, "scale", (0.05, 0.05, 0.08) if on else (0.0, 0.0, 0.0))
    ang = st.tip_angle(t)
    K(W["bucket"], "rotation_euler", (0, ang, 0))
    fill = st.bucket_fill(t)
    bw = W["bucket_water"]
    K(bw, "scale", (0.5, 0.4, max(0.001, 0.4 * fill)))
    K(bw, "location", (0, 0, -0.4 + 0.2 * fill))
    rush = W["rush"]
    on = ang > math.radians(30)
    a = Vector((X_CUT + 0.15 + 0.32, 0.6, 1.72))
    b = Vector((X_CUT + 0.4 + 0.45, 0.6, 1.2))
    K(rush, "location", tuple((a + b) / 2))
    K(rush, "rotation_euler", tuple((b - a).to_track_quat("Z", "Y").to_euler()))
    K(rush, "scale", (0.16, 0.1, (b - a).length) if on else (0, 0, 0))
    wa = st.wheel_angle(t)
    K(W["wheel"], "rotation_euler", (0, wa, 0))
    K(W["gear_a"], "rotation_euler", (wa, math.radians(90), 0))
    K(W["gear_b"], "rotation_euler", (0, 0, wa))
    for k, mk in enumerate(W["vshaft_marks"]):
        K(mk, "rotation_euler", (0, 0, wa + k * 0.5))
    sp = clamp(st.wheel_speed(t) / 0.2)
    for i, P in enumerate(W["mini"]):
        blink(K, P, t, 30 + i)
        if i >= 2:
            for side, off in (("a", 0.0), ("b", 0.5)):
                h = drummer_hit(t, 1.4, off / 1.4 + i * 0.2) * sp
                arm(K, P, side, -0.75 - 0.15 * h, 0.12, 0.0, -0.55 - 1.0 * h)
        else:
            sw = math.sin(2 * math.pi * 0.9 * t + i) * sp
            arm(K, P, "a", -0.8 + 0.3 * sw, 0.25, 0.4, -0.9)
            arm(K, P, "b", -0.8 - 0.3 * sw, 0.15, -0.4, -1.0)
    # ---- peg drum and the drummer it drives
    th = st.peg_drum_angle(t)
    K(W["pegdrum"], "rotation_euler", (th, 0, 0))
    for pg, a in zip(W["pegs"], st.peg_angles(t)):
        K(pg, "rotation_euler", (a, 0, 0))
    lift = st.lever_lift(t)
    K(W["lever"], "rotation_euler", (-0.16 * lift, 0, 0))
    tip = Vector((X_PEGS + 0.15, 1.3 - 0.72 * math.cos(0.16 * lift), 1.32 + 0.72 * math.sin(0.16 * lift)))
    top = Vector((X_PEGS + 0.15, tip.y, 1.82))
    K(W["rod"], "location", tuple((tip + top) / 2))
    K(W["rod"], "scale", (0.04, 0.04, (top - tip).length))
    pd = W["pegdrummer"]
    blink(K, pd, t, 40)
    arm(K, pd, "b", -0.75 - 0.2 * lift, 0.12, 0.0, -0.5 - 1.1 * lift)
    arm(K, pd, "a", -0.7, 0.12, 0.0, -0.6)
    # ---- historians: the elder points at the book, the younger one shrugs on "argue"
    he, hy = W["hist_elder"], W["hist_young"]
    for i, P in enumerate((he, hy)):
        blink(K, P, t, 50 + i)
        breathe(K, P, t, 50 + i)
    pt = smooth(S["S09"]["t"], S["S09"]["t"] + 0.6, t)
    arm(K, he, "b", -0.25 - 0.6 * pt, 0.15 + 0.1 * pt, -0.2, -0.3 - 0.2 * pt)
    arm(K, he, "a", -0.15, 0.12, 0.0, -0.4)
    K(he["head"], "rotation_euler", (0.25 * pt, 0, 0.25))
    sh = smooth(st.t_argue - 0.1, st.t_argue + 0.25, t) * (1 - smooth(st.t_argue + 1.2, st.t_argue + 1.7, t))
    for side in ("a", "b"):
        arm(K, hy, side, -0.25 - 0.25 * sh, 0.15 + 0.55 * sh, (0.8 if side == "a" else -0.8) * sh, -0.3 - 1.2 * sh)
    K(hy["head"], "rotation_euler", (0.05, 0.18 * sh, -0.2))
    K(hy["body"], "location", (0, 0, 0.02 * sh))


# ================================================================================================================
# camera plans per setup: base lens (set coordinates) + per-beat parameters
# ================================================================================================================
def camera_specs():
    XS, XC, XP, XA = X_STUDY, X_CUT, X_PEGS, X_ARCH
    return {
        "S01": (aim((1.05, 0.75, 1.32), (0.5, 1.68, 1.12), 38, 0.5),
                {"four": {"frac": -0.25}, "musicians": {"deg": 14}, "playing": {"up": 0.25},
                 "boat": {"to": aim((2.6, -6.2, 2.4), (0.0, 2.0, 1.3), 42, 0.38), "dur": 0.9}}),
        "S02": (aim((1.12, 0.85, 1.62), (1.5, 2.0, 1.57), 32, 0.42),
                {"none": {"frac": 0.1},
                 "alive": {"to": aim((1.98, 1.05, 1.45), (1.68, 1.95, 1.35), 30, 0.45), "dur": 0.75}}),
        "S03": (aim((XS + 0.95, -1.5, 1.6), (XS, 1.9, 1.2), 40, 0.42),
                {"twelve": {"to": aim((XS - 0.5, 0.25, 1.2), (XS - 0.82, 1.15, 1.12), 32, 0.45), "dur": 0.8},
                 "al-jazari": {"to": aim((XS + 0.6, -0.4, 1.55), (XS, 2.35, 1.45), 36, 0.38), "dur": 0.9}}),
        "S04": (aim((XS + 0.18, 0.55, 1.62), (XS + 0.36, 1.3, 0.84), 36, 0.48),
                {"one": {"frac": 0.25}, "boat": {"frac": 0.35}}),
        "S05": (aim((0.4, -12.5, 6.8), (0.0, 3.0, 1.2), 46, 0.36),
                {"royal": {"up": 2.6}, "parties": {"frac": 0.14}, "pool": {"frac": -0.1},
                 "harpist": {"to": aim((-1.1, -0.7, 1.55), (-1.5, 2.0, 1.45), 34, 0.4), "dur": 0.9},
                 "flute": {"pan": 21.0}, "two": {"pan": 19.0}, "drummers": {"frac": 0.1}}),
        "S06": (aim((XC + 0.2, -5.6, 2.2), (XC + 0.0, 0.6, 2.2), 47, 0.5),
                {"power": {"frac": 0.1},
                 "tank": {"to": aim((XC - 0.15, -1.7, 3.15), (XC - 0.6, 0.6, 3.0), 40, 0.45), "dur": 0.9},
                 "bucket": {"to": aim((XC + 0.45, -1.8, 2.25), (XC + 0.15, 0.6, 1.85), 40, 0.45), "dur": 0.9},
                 "full": {"frac": 0.12}, "tips": {"frac": 0.08},
                 "rushes": {"to": aim((XC + 0.6, -2.3, 1.45), (XC + 0.4, 0.6, 1.0), 44, 0.42), "dur": 0.9},
                 "wheel": {"frac": 0.1},
                 "shaft": {"to": aim((XC - 0.7, -2.9, 1.9), (XC - 1.4, 0.4, 2.0), 46, 0.5), "dur": 0.95},
                 "move": {"to": aim((XC + 0.1, -4.4, 3.2), (XC + 0.1, 0.6, 3.7), 44, 0.4), "dur": 0.95}}),
        "S07": (aim((XC + 0.6, -2.0, 2.15), (XC + 0.15, 0.6, 1.85), 40, 0.45),
                {"band": {"to": aim((XC + 0.25, -3.2, 3.7), (XC + 0.2, 0.6, 4.35), 42, 0.45), "dur": 0.95},
                 "half": {"to": aim((XC + 0.35, -1.35, 2.0), (XC + 0.15, 0.36, 1.82), 36, 0.47), "dur": 0.95}}),
        "S08": (aim((XP + 0.55, -0.75, 1.3), (XP + 0.05, 0.6, 0.95), 38, 0.5),
                {"in": {"frac": 0.18}, "reconstruction": {"side": 0.25}, "pegs": {"frac": 0.14},
                 "lift": {"to": aim((XP + 0.5, -1.5, 2.3), (XP + 0.15, 0.85, 2.35), 40, 0.42), "dur": 0.95},
                 "arms": {"frac": 0.1},
                 "move": {"to": aim((XP + 0.5, -0.6, 1.3), (XP + 0.15, 0.6, 1.05), 36, 0.5), "dur": 0.85},
                 "beat": {"frac": 0.08},
                 "that's": {"to": aim((XP + 0.7, -2.9, 2.0), (XP + 0.0, 0.7, 1.45), 44, 0.45), "dur": 0.95},
                 "programmable": {"frac": 0.1}}),
        "S09": (panned(aim((XA + 0.3, -2.5, 1.6), (XA, 1.6, 1.3), 40, 0.4), 21.0),
                {"historians": {"pan": 21.0}, "argue": {"deg": 12}, "way": {"frac": -0.12}}),
        "S10": (aim((0.9, -3.8, 0.5), (0.0, 2.0, 1.15), 44, 0.42),
                {"but": {"up": 0.6},
                 "eight": {"to": aim((-1.05, -0.75, 0.75), (-1.55, 1.14, 0.42), 36, 0.47), "dur": 0.95},
                 "falling": {"to": aim((2.6, -2.2, 1.6), (2.5, 3.2, 0.95), 44, 0.45), "dur": 0.95},
                 "drums": {"to": aim((1.4, -7.0, 2.6), (0.5, 2.2, 1.25), 44, 0.38), "dur": 1.0}}),
    }


def cam_state(st, specs, shot, t):
    base, prms = specs[shot["id"]]
    beats = []
    for b in st.plan["beats"]:
        if b["shot"] != shot["id"]:
            continue
        bb = dict(b)
        if b["word"] and b["word"] in prms:
            bb["prm"] = prms[b["word"]]
        beats.append(bb)
    return pose_at(base, beats, shot["t"], t)


# ================================================================================================================
# main
# ================================================================================================================
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", default=str(ROOT / "plan.json"))
    ap.add_argument("--out", default=str(ROOT / "out/frames"))
    ap.add_argument("--scale", type=int, default=100, help="resolution percentage of 1080x1920")
    ap.add_argument("--samples", type=int, default=20)
    ap.add_argument("--frames", default="", help="comma list of main frames to render (1-based), or a:b")
    ap.add_argument("--no-handles", action="store_true")
    ap.add_argument("--handles-only", action="store_true")
    ap.add_argument("--save", default="")
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--threads", type=int, default=0)
    args = ap.parse_args([a for a in sys.argv[1:]])

    plan = json.loads(Path(args.plan).read_text())
    gen = (ROOT / "src/plan.gen.ts").read_text()
    words = json.loads(gen.split("export const WORDS = ")[1].split(" as const")[0])
    plan["words"] = words
    st = Story(plan)
    shots = plan["shots"]

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    build_world()
    build_pool()
    build_study()
    build_cutaway()
    build_pegs()
    build_archive()
    setup_eyes()

    cam_d = bpy.data.cameras.new("cam")
    cam_d.sensor_fit, cam_d.sensor_height = "VERTICAL", 24.0
    cam_d.clip_start, cam_d.clip_end = 0.05, 400
    cam = bpy.data.objects.new("cam", cam_d)
    sc.collection.objects.link(cam)
    sc.camera = cam
    specs = camera_specs()

    # timeline: main frames (1-based, t = (f-1)/30), then handle blocks for each transition
    n_main = int(round(plan["duration_s"] * FPS))
    entries = []
    shot_at = lambda t: [s for s in shots if s["t"] <= t + 1e-6][-1]
    for f in range(1, n_main + 1):
        t = (f - 1) / FPS
        entries.append((f, shot_at(t), t))
    handles = []  # (frame, outgoing shot, t, incoming shot id, k)
    hf = 5001
    for i, s in enumerate(shots[1:], start=1):
        L = XFADE.get(s["transition"], 4)
        first = int(math.ceil(s["t"] * FPS - 1e-6)) + 1  # first main frame of the incoming setup
        for k in range(L):
            f_main = first + k
            handles.append((hf + k, shots[i - 1], (f_main - 1) / FPS, s["id"], k, f_main))
        hf += 50
    for h in handles:
        entries.append((h[0], h[1], h[2]))

    K = Keys()
    cut_frames = set()
    prev_shot = None
    prev_eul = None
    order = sorted(entries, key=lambda e: e[0])
    for idx, (f, shot, t) in enumerate(order):
        K.frame = f
        nxt = order[idx + 1] if idx + 1 < len(order) else None
        if nxt is None or nxt[1]["id"] != shot["id"] or nxt[0] != f + 1:
            cut_frames.add(f)
        pose_frame(K, st, shot, t)
        p = cam_state(st, specs, shot, t)
        d = p.look - p.pos
        q = d.to_track_quat("-Z", "Y")
        q = q @ Matrix.Rotation(p.roll, 4, "Z").to_quaternion()
        e = q.to_euler("XYZ", prev_eul) if prev_eul is not None and f - 1 not in cut_frames else q.to_euler("XYZ")
        prev_eul = e
        K(cam, "location", tuple(p.pos))
        K(cam, "rotation_euler", tuple(e))
        K(cam_d, "lens", 12.0 / math.tan(math.radians(p.fov) / 2))
    K.flush(cut_frames)

    # render settings
    r = sc.render
    r.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = args.samples
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.adaptive_threshold = 0.04
    sc.cycles.use_denoising = True
    try:
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
    except TypeError:
        pass
    sc.cycles.max_bounces, sc.cycles.diffuse_bounces, sc.cycles.glossy_bounces = 4, 2, 2
    sc.cycles.transmission_bounces, sc.cycles.transparent_max_bounces = 2, 4
    sc.cycles.caustics_reflective = sc.cycles.caustics_refractive = False
    sc.cycles.seed = 7
    r.resolution_x, r.resolution_y, r.resolution_percentage = 1080, 1920, args.scale
    r.fps = FPS
    r.use_motion_blur = True
    r.motion_blur_shutter = 0.5
    try:
        sc.cycles.motion_blur_position = "START"
    except (AttributeError, TypeError):
        r.motion_blur_position = "START"
    r.use_persistent_data = True
    if args.threads:
        r.threads_mode, r.threads = "FIXED", args.threads
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.image_settings.compression = 15
    # ink: Freestyle lines, warm-dark, heavier on characters, none on water, glows and sky cards
    r.use_freestyle = True
    r.line_thickness_mode = "ABSOLUTE"
    r.line_thickness = 1.0
    vl = sc.view_layers[0]
    fs = vl.freestyle_settings
    fs.crease_angle = math.radians(128)
    for ls in list(fs.linesets):
        fs.linesets.remove(ls)
    k = args.scale / 100.0
    for nm, c, th in (("set", coll("NOINK"), 2.6), ("chars", coll("CHARS"), 3.6)):
        ls = fs.linesets.new(nm)
        ls.select_by_visibility = True
        ls.select_by_edge_types = True
        ls.select_silhouette = ls.select_border = ls.select_crease = True
        ls.select_external_contour = True
        ls.select_by_collection = True
        ls.collection = c
        ls.collection_negation = "EXCLUSIVE" if nm == "set" else "INCLUSIVE"
        st_ = ls.linestyle
        st_.color = (0.10, 0.05, 0.08)
        st_.thickness = th * k
        st_.thickness_position = "CENTER"
    if args.save:
        bpy.ops.wm.save_as_mainfile(filepath=str(Path(args.save).resolve()))
    if args.no_render:
        return

    out = Path(args.out)
    (out / "main").mkdir(parents=True, exist_ok=True)
    (out / "handles").mkdir(parents=True, exist_ok=True)
    (out / "handles.json").write_text(json.dumps(
        [{"frame": h[0], "out": h[1]["id"], "into": h[3], "k": h[4], "main": h[5],
          "len": XFADE.get(next(s for s in shots if s["id"] == h[3])["transition"], 4)} for h in handles], indent=0))
    todo = []
    if not args.handles_only:
        if args.frames:
            if ":" in args.frames:
                a, b = args.frames.split(":")
                sel = range(int(a), int(b) + 1)
            else:
                sel = [int(x) for x in args.frames.split(",")]
            todo += [(f, out / "main" / f"{f:04d}.png") for f in sel if 1 <= f <= n_main]
        else:
            todo += [(f, out / "main" / f"{f:04d}.png") for f in range(1, n_main + 1)]
    if not args.no_handles and not args.frames:
        todo += [(h[0], out / "handles" / f"{h[3]}_{h[4]:02d}.png") for h in handles]
    import time
    t0 = time.time()
    done = 0
    for f, path in todo:
        if path.exists() and path.stat().st_size > 0:
            continue
        sc.frame_set(f)
        r.filepath = str(path)
        tt = time.time()
        bpy.ops.render.render(write_still=True)
        done += 1
        print(f"FRAME {f} -> {path.name} {time.time() - tt:.1f}s (done {done}, elapsed {time.time() - t0:.0f}s)",
              flush=True)


if __name__ == "__main__":
    main()
