"""Shared Blender kit for the inkbeat-style Shorts in this repo (Cycles, CPU, Blender's Python module):
the beat camera rig (a port of the skill's rig.ts to Z-up), primitive and painted-material helpers, unlit tags,
one character family with two-bone arms (and hips for walkers), and a per-frame keyframe collector.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Euler, Matrix, Vector

FONT_PATH = Path(__file__).resolve().parent / "fonts/Poppins-ExtraBold.ttf"
FPS = 30
# transition into each setup: frames of overlap with the outgoing setup (post.py crossfades them)
XFADE = {"OPEN": 0, "DISSOLVE": 12, "DISSOLVE-S": 6, "PUSH-THROUGH": 6, "MACRO-THROUGH": 6, "WHIP": 4, "ORBIT": 4, "PUNCH-IN": 3}
W = {}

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
        FONT["x"] = bpy.data.fonts.load(str(FONT_PATH))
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
           beard=None, glasses=False, mech=False, seated=False, chars=None, hood=False, wristband=None,
           pants_c="#3b3f55", shoe_c="#1d1016"):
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
    else:  # modern: legs on hip pivots (for walking) + torso
        pants = paint(f"pants_{pants_c}", hexc(pants_c), var=0.08)
        shoe_m = paint(f"shoe_{shoe_c}", hexc(shoe_c), var=0.03, rough=0.5)
        for s, side in ((-1, "a"), (1, "b")):
            hp = empty(f"{name}_hip{side}", (s * 0.055 * H, 0, 0.45 * H), parent=body)
            prim("cyl", f"{name}_leg{side}", (0, 0, -0.22 * H), (0.085 * H, 0.085 * H, 0.45 * H), mat=pants, parent=hp,
                 v=14)
            prim("box", f"{name}_shoe{side}", (0, -0.03 * H, -0.43 * H), (0.085 * H, 0.16 * H, 0.05 * H), mat=shoe_m,
                 parent=hp)
            P[f"hip{side}"] = hp
        prim("cone", f"{name}_torso", (0, 0, 0.58 * H), (0.30 * H, 0.22 * H, 0.32 * H), mat=m_main, parent=body,
             r1=0.85, r2=1.0)
        if hood:
            prim("torus", f"{name}_hood", (0, 0.035 * H, 0.75 * H), (0.24 * H, 0.2 * H, 0.3 * H), mat=m_main,
                 parent=body, r1=0.2)
            prim("box", f"{name}_pocket", (0, -0.105 * H, 0.52 * H), (0.16 * H, 0.02 * H, 0.07 * H), mat=m_main,
                 parent=body)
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
        if wristband and side == "b":
            prim("torus", f"{name}_band", (0, 0, -fa * 0.88), (0.09 * H, 0.09 * H, 0.12 * H), mat=paint(
                f"band_{wristband}", hexc(wristband), var=0.0, rough=0.4), parent=el, r1=0.14, v=16)
        P[f"sh{side}"], P[f"el{side}"], P[f"hand{side}"] = sh, el, hand
    CUR["coll"] = CUR_SAVE
    return P


def arm(K, P, side, sx, sy, sz, ex):
    """shoulder rotations (x: back(+)/forward(-), y: out, z: twist) and elbow bend (x, forward is -)"""
    s = -1 if side == "a" else 1
    K(P[f"sh{side}"], "rotation_euler", (sx, -s * sy, sz))
    K(P[f"el{side}"], "rotation_euler", (ex, 0, 0))


def walk(K, P, t, speed=1.0, amp=1.0, phase=0.0):
    """a walk cycle at `speed` strides/s (<= 2 Hz), amplitude 0..1 (0 = standing)"""
    w = 2 * math.pi * (speed * t + phase)
    sw = 0.45 * amp * math.sin(w)
    K(P["hipa"], "rotation_euler", (sw, 0, 0))
    K(P["hipb"], "rotation_euler", (-sw, 0, 0))
    K(P["body"], "location", (0, 0, 0.012 * P["H"] * amp * abs(math.cos(w))))
    arm(K, P, "a", -0.5 * sw, 0.1, 0.0, -0.25 - 0.1 * amp)
    arm(K, P, "b", 0.5 * sw, 0.1, 0.0, -0.25 - 0.1 * amp)


def blink(K, P, t, seed):
    period = 3.1 + (seed % 7) * 0.37
    ph = (t + seed * 0.71) % period
    k = 0.12 if ph < 0.12 else 1.0
    for e in P["eyes"]:
        K(e, "scale", (e["s0"][0], e["s0"][1], e["s0"][2] * k))


def breathe(K, P, t, seed):
    b = 1 + 0.012 * math.sin(2 * math.pi * (0.27 * t + seed * 0.13))
    K(P["body"], "scale", (1, 1, b))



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


