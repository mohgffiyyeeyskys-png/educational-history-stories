"""The Floor That Doesn't Exist: Blender build (Cycles, CPU), in the animated-shorts-kit style.

Sets are low-poly 3D with flat painted materials and Freestyle ink; characters are the kit's cut-out puppets
(blender-kit/cutout.py), billboarded to the lens, with the view (front / side / back) picked per frame from the
character's heading. Takes, beats and words come from ../plan.json (real voice timings).

  python -I build.py --scale 25 --frames 1,150,300      # quick stills
  python -I build.py                                      # the whole Short at 1080x1920 (resumable)

Coordinates: LOBBY around the origin (elevator in the back wall at y=6, facing -Y). The CAB and the STREET share
one place at x=SX: the cab doors are at local y=0 and open toward +Y onto the street, the cab runs to y=-1.6.
"""
import argparse
import json
import math
import random
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT.parent / "blender-kit"))
import cutout as CO  # noqa: E402
from inkkit import (FPS, XFADE, Cam, Keys, aim, clamp, coll, ease, empty, flat_emit, hexc, paint,  # noqa: E402
                    pose_at, prim, rot_z, smooth, text, C as CC, CUR)

SX = 200.0                       # street / cab origin (x)
L = CO.YOUNGMAN
CAB_W, CAB_D, CAB_H = 1.6, 1.6, 2.3
DOOR_W, DOOR_H = 1.1, 2.0
HIP_H = CO.SK["T"] + CO.SK["S"] + CO.SK["FH"]


def V(x, y, z):
    return Vector((x, y, z))


def S(x, y, z):
    """street / cab local -> world"""
    return Vector((SX + x, y, z))


# ================================================================================================================
# materials
# ================================================================================================================
def checker(name, a, b, scale):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.55
    ch = nt.nodes.new("ShaderNodeTexChecker")
    ch.inputs["Color1"].default_value = CC(a)
    ch.inputs["Color2"].default_value = CC(b)
    ch.inputs["Scale"].default_value = scale
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nt.links.new(tc.outputs["Object"], ch.inputs["Vector"])
    nt.links.new(ch.outputs["Color"], bsdf.inputs["Base Color"])
    return m


def stripes(name, a, b, per_m, axis="X"):
    """vertical wallpaper stripes along `axis` (object space)"""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.8
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    mul = nt.nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = per_m
    nt.links.new(sep.outputs[axis], mul.inputs[0])
    fr = nt.nodes.new("ShaderNodeMath")
    fr.operation = "FRACT"
    nt.links.new(mul.outputs[0], fr.inputs[0])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.interpolation = "CONSTANT"
    ramp.color_ramp.elements[0].color = CC(a)
    ramp.color_ramp.elements[1].position = 0.62
    ramp.color_ramp.elements[1].color = CC(b)
    nt.links.new(fr.outputs[0], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], bsdf.inputs["Base Color"])
    return m


def sky_mat(name, top, horizon, strength=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        if n.type != "OUTPUT_MATERIAL":
            nt.nodes.remove(n)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Generated"], sep.inputs[0])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = CC(horizon)
    ramp.color_ramp.elements[0].position = 0.05
    ramp.color_ramp.elements[1].color = CC(top)
    ramp.color_ramp.elements[1].position = 0.75
    nt.links.new(sep.outputs["Y"], ramp.inputs[0])
    em = nt.nodes.new("ShaderNodeEmission")
    em.inputs["Strength"].default_value = strength
    nt.links.new(ramp.outputs[0], em.inputs[0])
    nt.links.new(em.outputs[0], nt.nodes["Material Output"].inputs["Surface"])
    return m


def box(name, x0, y0, z0, x1, y1, z1, mat, parent=None):
    return prim("box", name, ((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), (x1 - x0, y1 - y0, z1 - z0), mat=mat,
                parent=parent)


def KN(K, nt, path, v):
    K(nt, path, v)


def half_disc(name, r, mat, parent, y=0.0, n=32):
    """a flat half disc in the XZ plane (upper half), facing -y"""
    me = bpy.data.meshes.new(name)
    vs = [(0, y, 0)] + [(r * math.cos(math.pi * i / n), y, r * math.sin(math.pi * i / n)) for i in range(n + 1)]
    me.from_pydata(vs, [], [(0, i + 1, i + 2) for i in range(n)][::-1])
    o = bpy.data.objects.new(name, me)
    CUR["coll"].objects.link(o)
    o.parent = parent
    me.materials.append(mat)
    return o


def light(name, kind, loc, energy, color, size=0.1, rot=(0, 0, 0)):
    d = bpy.data.lights.new(name, kind)
    d.energy = energy
    d.color = CC(color)[:3]
    if kind in ("POINT", "SPOT"):
        d.shadow_soft_size = size
    elif kind == "AREA":
        d.size = size
    o = bpy.data.objects.new(name, d)
    CUR["coll"].objects.link(o)
    o.location, o.rotation_euler = loc, rot
    return o


W = {}  # handles to animated things


# ================================================================================================================
# LOBBY (1930s apartment lobby at night)
# ================================================================================================================
def build_lobby():
    CUR["coll"] = coll("LOBBY")
    floor = checker("lobby_tiles", "#3f8a86", "#efe0c0", 7.0)
    wall = stripes("lobby_wallpaper", "#f2e3c0", "#e2cfa4", 5.0)
    wall_y = stripes("lobby_wallpaper_y", "#f2e3c0", "#e2cfa4", 5.0, axis="Y")
    wood = paint("lobby_wood", "#7a3b22", var=0.12, scale=4)
    rail = paint("lobby_rail", "#4a2418")
    brass = paint("brass", "#c99a3c", var=0.08, rough=0.35, metal=0.6)
    ceil = paint("lobby_ceiling", "#efe0c0", var=0.05)
    dark = paint("lobby_dark", "#3d4a66")
    prim("box", "lobby_floor", (0, 0, -0.05), (6.6, 14, 0.1), mat=floor)
    box("lobby_ceiling", -3.3, -7, 3.2, 3.3, 7, 3.3, ceil)
    for s in (-1, 1):
        box(f"lobby_wall{s}", s * 3.2, -7, 0, s * 3.3, 7, 3.2, wall_y)
        box(f"lobby_wains{s}", s * 3.12, -7, 0, s * 3.2, 7, 0.95, wood)
        box(f"lobby_rail{s}", s * 3.08, -7, 0.93, s * 3.2, 7, 1.0, rail)
    box("lobby_front", -3.3, -7.1, 0, 3.3, -7.0, 3.2, wall)
    # back wall with the elevator opening (x -0.55..0.55, z 0..2.0)
    hw = DOOR_W / 2
    box("lobby_back_l", -3.3, 6.0, 0, -hw - 0.12, 6.1, 3.2, wall)
    box("lobby_back_r", hw + 0.12, 6.0, 0, 3.3, 6.1, 3.2, wall)
    box("lobby_back_top", -hw - 0.12, 6.0, DOOR_H + 0.12, hw + 0.12, 6.1, 3.2, wall)
    for s in (-1, 1):
        box(f"lobby_back_wains{s}", s * (hw + 0.12), 5.94, 0, s * 3.2, 6.0, 0.95, wood)
    # brass frame
    box("door_frame_l", -hw - 0.12, 5.92, 0, -hw, 6.12, DOOR_H + 0.12, brass)
    box("door_frame_r", hw, 5.92, 0, hw + 0.12, 6.12, DOOR_H + 0.12, brass)
    box("door_frame_t", -hw - 0.12, 5.92, DOOR_H, hw + 0.12, 6.12, DOOR_H + 0.12, brass)
    # the waiting cab, glowing
    glow = paint("lobby_cab_wall", "#8a5a32", var=0.1)
    box("lcab_floor", -0.8, 6.1, -0.02, 0.8, 7.7, 0.0, paint("lcab_floor", "#4a2418"))
    box("lcab_back", -0.8, 7.6, 0, 0.8, 7.7, 2.3, glow)
    for s in (-1, 1):
        box(f"lcab_side{s}", s * 0.8, 6.1, 0, s * 0.9, 7.7, 2.3, glow)
    box("lcab_top", -0.9, 6.1, 2.3, 0.9, 7.7, 2.4, glow)
    box("lcab_lamp", -0.45, 6.6, 2.27, 0.45, 7.2, 2.3, flat_emit("lcab_lamp", "#fff1c8", 6.0))
    box("lcab_rail", -0.8, 7.55, 0.95, 0.8, 7.6, 1.0, brass)
    light("lcab_light", "AREA", (0, 6.9, 2.2), 90, "#ffd9a0", size=0.9, rot=(0, 0, 0))
    # floor dial over the door: half disc, numbers 1..10, a needle that points below 1
    dial = empty("dial", (0, 5.9, DOOR_H + 0.48))
    face = half_disc("dial_face", 0.31, paint("dial_face", "#f4ead6", var=0.04), dial, y=-0.012)
    half_disc("dial_rim", 0.345, brass, dial, y=-0.006)
    box("dial_base", -0.345, -0.012, -0.03, 0.345, 0.0, 0.0, brass, parent=dial)
    num_m = flat_emit("dial_num", "#2b2920", 1.0)
    for i in range(10):
        a = math.radians(170 - i * 160 / 9)
        text(f"dial_{i + 1}", str(i + 1), 0.055, num_m, (0.24 * math.cos(a), -0.02, 0.24 * math.sin(a)), parent=dial,
             extrude=0.0)
    hub = prim("cyl", "dial_hub", (0, -0.02, 0), (0.05, 0.05, 0.02), rot=(math.radians(90), 0, 0), mat=brass,
               parent=dial)
    needle = empty("needle", (0, -0.025, 0), parent=dial)
    box("needle_bar", -0.006, -0.004, 0.0, 0.006, 0.004, 0.2, paint("needle", "#b2391f"), parent=needle)
    W["needle"] = needle
    # pendant lamps
    for i, y in enumerate((-3.0, 0.5, 4.0)):
        prim("cyl", f"lamp_cord{i}", (0, y, 2.85), (0.012, 0.012, 0.7), mat=rail)
        prim("cone", f"lamp_shade{i}", (0, y, 2.45), (0.5, 0.5, 0.22), mat=paint("lamp_shade", "#2f6f73"), r1=1.0,
             r2=0.35)
        prim("sphere", f"lamp_bulb{i}", (0, y, 2.33), (0.13, 0.13, 0.13), mat=flat_emit("bulb_warm", "#fff0c0", 8))
        light(f"lamp_l{i}", "POINT", (0, y, 2.2), 70, "#ffc98a", size=0.12)
    # mailboxes (left wall)
    mb = paint("mailbox", "#b88a3a", var=0.06, rough=0.4, metal=0.5)
    for r in range(3):
        for c in range(5):
            box(f"mail{r}{c}", -3.12, 1.2 + c * 0.34, 1.05 + r * 0.24, -3.06, 1.5 + c * 0.34, 1.25 + r * 0.24, mb)
    # bench + plant (right wall)
    box("bench_seat", 2.6, 0.5, 0.42, 3.05, 2.4, 0.5, wood)
    box("bench_back", 3.0, 0.5, 0.5, 3.06, 2.4, 0.95, wood)
    for y in (0.6, 2.3):
        box(f"bench_leg{y}", 2.65, y - 0.04, 0, 2.72, y + 0.04, 0.42, rail)
    prim("cyl", "pot", (2.7, 4.6, 0.25), (0.42, 0.42, 0.5), mat=paint("pot", "#c8432a"))
    leaf = paint("leaf", "#3f9a8c", var=0.15)
    for k, (dx, dy, dz, s) in enumerate(((0, 0, 0.75, 0.55), (-0.15, 0.1, 1.0, 0.4), (0.12, -0.1, 1.1, 0.35))):
        prim("sphere", f"leaf{k}", (2.7 + dx, 4.6 + dy, dz), (s, s, s * 1.1), mat=leaf, v=12)
    # night window on the right wall
    box("win_frame", 3.1, -4.4, 0.9, 3.16, -2.0, 2.6, rail)
    box("win_glass", 3.08, -4.3, 1.0, 3.12, -2.1, 2.5, flat_emit("night_glass", "#1c2a4a", 1.0))
    # rug on the path
    box("rug", -0.6, -4.5, 0.0, 0.6, 5.6, 0.012, paint("rug", "#b2391f", var=0.1))
    light("lobby_fill", "AREA", (0, -5, 3.0), 120, "#9fb4d8", size=4.0, rot=(math.radians(60), 0, 0))


# ================================================================================================================
# CAB (inside the elevator) at the street origin
# ================================================================================================================
def build_cab():
    CUR["coll"] = coll("CAB")
    wood = paint("cab_wood", "#8a5a32", var=0.12, scale=5)
    trim = paint("cab_trim", "#4a2418")
    brass = paint("brass", "#c99a3c")
    hw, d = CAB_W / 2, CAB_D
    box("cab_floor", SX - hw, -d, -0.04, SX + hw, 0, 0.0, checker("cab_tiles", "#3d4a66", "#e8d8b0", 9.0))
    box("cab_back", SX - hw, -d - 0.06, 0, SX + hw, -d, CAB_H, wood)
    for s in (-1, 1):
        box(f"cab_side{s}", SX + s * hw, -d, 0, SX + s * (hw + 0.06), 0.0, CAB_H, wood)
        box(f"cab_rail{s}", SX + s * (hw - 0.04), -d, 0.92, SX + s * hw, -0.15, 0.97, brass)
    box("cab_rail_b", SX - hw, -d, 0.92, SX + hw, -d + 0.04, 0.97, brass)
    box("cab_ceiling", SX - hw - 0.06, -d - 0.06, CAB_H, SX + hw + 0.06, 0.06, CAB_H + 0.06, trim)
    W["cab_lamp_m"] = flat_emit("cab_lamp", "#fff1c8", 5.0)
    box("cab_lamp", SX - 0.45, -1.15, CAB_H - 0.03, SX + 0.45, -0.45, CAB_H, W["cab_lamp_m"])
    W["cab_light"] = light("cab_light", "AREA", S(0, -0.8, CAB_H - 0.08), 70, "#ffd9a0", size=0.9)
    # front wall with the door opening; the doors slide in x
    dw = DOOR_W / 2
    box("cab_front_l", SX - hw, -0.06, 0, SX - dw, 0.0, CAB_H, wood)
    box("cab_front_r", SX + dw, -0.06, 0, SX + hw, 0.0, CAB_H, wood)
    box("cab_front_t", SX - dw, -0.06, DOOR_H, SX + dw, 0.0, CAB_H, wood)
    box("cab_frame_t", SX - dw - 0.05, -0.08, DOOR_H, SX + dw + 0.05, -0.06, DOOR_H + 0.04, brass)
    door_m = paint("cab_door", "#c99a3c", var=0.06, rough=0.3, metal=0.55)
    W["doors"] = []
    for s in (-1, 1):
        o = empty(f"cab_doorp{s}", S(s * dw / 2, 0.02, 0))
        box(f"cab_door{s}", -dw / 2, -0.015, 0.0, dw / 2, 0.015, DOOR_H, door_m, parent=o)
        for z in (0.6, 1.4):
            box(f"cab_door_line{s}{z}", -dw / 2 + 0.06, -0.022, z, dw / 2 - 0.06, -0.016, z + 0.012, trim, parent=o)
        W["doors"].append((s, o))
    # button panel on the right wall, facing -x (into the cab)
    pan = empty("panel", S(hw - 0.005, -0.42, 1.15), rot=(0, 0, math.radians(-90)))
    box("panel_plate", -0.11, -0.01, -0.24, 0.11, 0.0, 0.24, brass, parent=pan)
    W["buttons"] = {}
    off = paint("button_off", "#f4ead6", var=0.03)
    num = flat_emit("btn_num", "#2b2920", 1.0)
    for i in range(10):
        r, c = divmod(i, 2)
        x, z = -0.05 + 0.1 * c, -0.17 + 0.075 * r
        b = prim("cyl", f"btn{i + 1}", (x, -0.018, z), (0.05, 0.05, 0.02), rot=(math.radians(90), 0, 0), mat=off,
                 parent=pan)
        text(f"btn_t{i + 1}", str(i + 1), 0.026, num, (x, -0.03, z - 0.0), parent=pan, extrude=0.0)
        W["buttons"][i + 1] = b
    W["btn_lit_m"] = flat_emit("button_lit", "#ffcf5a", 0.0)
    W["buttons"][10].material_slots[0].material = W["btn_lit_m"]
    W["btn_lit_m"].node_tree.nodes["Emission"].inputs["Color"].default_value = CC("#ffcf5a")
    # floor display above the doors (inside), arrow lamps
    disp = empty("display", S(0, -0.07, DOOR_H + 0.15))
    box("disp_box", -0.2, -0.01, -0.09, 0.2, 0.02, 0.09, trim, parent=disp)
    box("disp_glass", -0.17, -0.016, -0.075, 0.17, -0.01, 0.075, flat_emit("disp_glass", "#1a1410", 1.0), parent=disp)
    W["digits"] = {}
    for k, (body, col) in enumerate((("1", "#ffb347"), ("0", "#ffb347"), ("1", "#ff3a5a"), ("1", "#3affd0"),
                                      ("0", "#ff3a5a"), ("0", "#3affd0"))):
        o = text(f"digit{k}", body, 0.13, flat_emit(f"digit_m{col}", col, 3.0), (0, -0.02 - 0.001 * k, -0.005),
                 parent=disp, extrude=0.0)
        W["digits"][k] = o
    W["arrow_dn_m"] = flat_emit("arrow_dn", "#ff6a3a", 0.0)
    W["arrow_up_m"] = flat_emit("arrow_up", "#ffcf5a", 0.0)
    for s, m in ((-1, W["arrow_up_m"]), (1, W["arrow_dn_m"])):
        a = empty(f"arrow{s}", (s * 0.3, -0.02, 0), parent=disp, rot=(math.radians(90), 0, 0))
        me = bpy.data.meshes.new(f"arrow{s}")
        h = 0.05 * (1 if s < 0 else -1)
        me.from_pydata([(-0.045, -h / 2, 0), (0.045, -h / 2, 0), (0, h / 2, 0)], [], [(0, 1, 2)])
        o = bpy.data.objects.new(f"arrow_tri{s}", me)
        CUR["coll"].objects.link(o)
        o.parent = a
        me.materials.append(m)
    # the shaft wall around the cab outside (so the street side reads as a building)
    W["spill"] = light("door_spill", "AREA", S(0, 0.6, 1.2), 0, "#a8ffd8", size=1.0, rot=(math.radians(-90), 0, 0))


# ================================================================================================================
# STREET (his city at night, in the wrong colours)
# ================================================================================================================
SHOPS = ["BAKERY", "HOTEL", "RIALTO", "DRUGS", "CAFE", "BARBER", "BOOKS", "TAILOR", "BANK", "DINER", "HARDWARE",
         "SHOES", "FLORIST", "MUSIC", "LAUNDRY", "TOYS"]


def build_street():
    CUR["coll"] = coll("STREET")
    rnd = random.Random(7)
    walls = ["#5a3a6e", "#2f6f73", "#6e2f5a", "#3f6a3a", "#4a3a7a", "#7a5a2a", "#2a5f6a", "#6a2a3a"]
    awn = ["#3affd0", "#d0532f", "#9a4ad0", "#3f9a8c", "#e05aa0"]
    win_cols = ["#ff5ad0", "#5affc8", "#c8ff5a", "#5a8aff"]
    side = paint("sidewalk", "#6a7a8a", var=0.08, scale=3)
    road = paint("asphalt", "#2a2f3a", var=0.06, scale=2)
    curb = paint("curb", "#8a9aa8")
    stripe = flat_emit("road_line", "#c8ff5a", 1.2)
    box("road", SX - 70, 4.5, -0.06, SX + 70, 11.0, -0.02, road)
    box("walk_near", SX - 70, -3.0, -0.02, SX + 70, 4.5, 0.1, side)
    box("walk_far", SX - 70, 11.0, -0.02, SX + 70, 16.0, 0.1, side)
    box("curb_n", SX - 70, 4.4, -0.02, SX + 70, 4.55, 0.12, curb)
    box("curb_f", SX - 70, 10.95, -0.02, SX + 70, 11.1, 0.12, curb)
    for k in range(-30, 31):
        box(f"dash{k}", SX + k * 2.3 - 0.6, 7.7, -0.02, SX + k * 2.3 + 0.6, 7.8, -0.015, stripe)
    # facades: far side (y=16, facing -y) and near side (y=0, facing +y, the elevator building in the middle)
    def facade(x0, x1, y, facing, h, idx):
        wcol = walls[idx % len(walls)]
        wm = paint(f"wallb{idx % len(walls)}", wcol, var=0.1, kind="brick", plane="xz", brick=(0.5, 0.25),
                   scale=4) if idx % 3 == 0 else paint(f"wallp{idx % len(walls)}", wcol, var=0.08)
        box(f"fac{idx}", x0, min(y, y - facing * 3), 0, x1, max(y, y - facing * 3), h, wm)
        box(f"cornice{idx}", x0 - 0.05, min(y, y + facing * 0.25), h - 0.25, x1 + 0.05, max(y, y + facing * 0.25), h,
            paint("cornice", "#c8b8e8"))
        f0, f1 = sorted((y, y + facing * 0.04))
        cx = (x0 + x1) / 2
        shop_glow = flat_emit(f"shopglass{idx % 4}", win_cols[idx % 4], 1.6)
        box(f"shopwin{idx}", x0 + 0.4, f0, 0.5, cx - 0.2, f1, 2.2, shop_glow)
        box(f"shopdoor{idx}", cx + 0.1, f0, 0.0, cx + 0.9, f1, 2.3, paint("shopdoor", "#2a1f3a"))
        if x1 - 0.4 > cx + 1.3:
            box(f"shopwin2_{idx}", cx + 1.1, f0, 0.5, x1 - 0.4, f1, 2.2, shop_glow)
        am = stripes(f"awning{idx % len(awn)}", awn[idx % len(awn)], "#f4ead6", 3.0)
        aw = prim("box", f"awn{idx}", (cx, y + facing * 0.55, 2.6), (x1 - x0 - 0.3, 1.1, 0.06), mat=am)
        aw.rotation_euler = (math.radians(22) * (1 if facing < 0 else -1), 0, 0)
        sm = paint(f"signboard{idx % 3}", ["#1a1420", "#f4ead6", "#2a1f3a"][idx % 3])
        g0, g1 = sorted((y, y + facing * 0.08))
        box(f"sign{idx}", cx - 1.3, g0, 3.0, cx + 1.3, g1, 3.6, sm)
        tcol = ["#5affc8", "#d0532f", "#ff5ad0"][idx % 3]
        t = text(f"signt{idx}", SHOPS[idx % len(SHOPS)], 0.38, flat_emit(f"signtext{idx % 3}", tcol, 2.0),
                 (cx, y + facing * 0.1, 3.3), rot=(math.radians(90), 0, 0 if facing < 0 else math.pi), extrude=0.0)
        t.scale = (-1, 1, 1)  # every sign reads backwards
        w0, w1 = sorted((y, y + facing * 0.03))
        for fl in range(int((h - 4.0) // 1.5)):
            for wx in range(int((x1 - x0 - 0.6) // 1.1)):
                lit = rnd.random() < 0.45
                m = flat_emit(f"win{(idx + wx) % 4}", win_cols[(idx + wx) % 4], 1.2) if lit else paint("win_dark",
                                                                                                         "#1a1626")
                box(f"w{idx}_{fl}_{wx}", x0 + 0.5 + wx * 1.1, w0, 4.0 + fl * 1.5, x0 + 1.1 + wx * 1.1, w1,
                    4.9 + fl * 1.5, m)

    x, i = SX - 60, 0
    while x < SX + 60:
        w = rnd.choice((4.5, 5.0, 5.5, 6.0))
        facade(x, x + w - 0.1, 16.0, -1, rnd.choice((6.5, 8.0, 9.5, 11.0)), i)
        x += w
        i += 1
    x = SX - 60
    while x < SX + 60:
        w = rnd.choice((4.5, 5.0, 5.5))
        if x < SX + 1.5 and x + w > SX - 1.5:  # the elevator building
            x = SX + 1.5
            continue
        facade(x, x + w - 0.1, 0.3, 1, rnd.choice((6.5, 8.0, 9.5)), i)
        x += w
        i += 1
    # the elevator building: plain wall with the open shaft
    bw = paint("elev_bldg", "#4a3a5a", var=0.08)
    hd = DOOR_W / 2
    box("eb_slab_l", SX - 1.5, 0.04, 0, SX - hd, 0.3, 7.5, bw)
    box("eb_slab_r", SX + hd, 0.04, 0, SX + 1.5, 0.3, 7.5, bw)
    box("eb_slab_t", SX - hd, 0.04, DOOR_H, SX + hd, 0.3, 7.5, bw)
    box("eb_body_l", SX - 1.5, -2.7, 0, SX - CAB_W / 2 - 0.06, 0.0, 7.5, bw)
    box("eb_body_r", SX + CAB_W / 2 + 0.06, -2.7, 0, SX + 1.5, 0.0, 7.5, bw)
    box("eb_body_t", SX - CAB_W / 2 - 0.06, -2.7, CAB_H + 0.06, SX + CAB_W / 2 + 0.06, 0.04, 7.5, bw)
    brass = paint("brass", "#c99a3c")
    for nm, a_, b_ in (("ebf_l", -hd - 0.12, -hd), ("ebf_r", hd, hd + 0.12)):
        box(nm, SX + a_, 0.3, 0, SX + b_, 0.36, DOOR_H + 0.12, brass)
    box("ebf_t", SX - hd - 0.12, 0.3, DOOR_H, SX + hd + 0.12, 0.36, DOOR_H + 0.12, brass)
    text("eb_zero", "0", 0.35, flat_emit("eb_zero", "#3affd0", 2.5), S(0, 0.38, DOOR_H + 0.45),
         rot=(math.radians(90), 0, math.pi), extrude=0.0)
    # lamps (cold green) along both curbs, a few real lights
    pole = paint("pole", "#1f2a2a")
    bulb = flat_emit("bulb_wrong", "#b8ffe0", 6.0)
    for k, xx in enumerate(range(-44, 45, 8)):
        for y in (4.47, 11.03):
            prim("cyl", f"pole{k}_{y}", (SX + xx, y, 1.7), (0.1, 0.1, 3.4), mat=pole, v=10)
            prim("sphere", f"globe{k}_{y}", (SX + xx, y, 3.55), (0.36, 0.36, 0.36), mat=bulb, v=12)
            if abs(xx) <= 20:
                light(f"lamp{k}_{y}", "POINT", (SX + xx, y, 3.3), 260, "#9affd0", size=0.25)
    # street clock with no hands, at zero
    prim("cyl", "clock_pole", S(-4.5, 4.47, 1.6), (0.16, 0.16, 3.2), mat=pole, v=12)
    cl = prim("cyl", "clock_face", S(-4.5, 4.47, 3.5), (0.9, 0.9, 0.16), rot=(math.radians(90), 0, 0),
              mat=paint("clock_face", "#e8ffe0"))
    text("clock_0", "0", 0.32, flat_emit("clock_num", "#2b2920", 1.0), S(-4.5, 4.38, 3.5), extrude=0.0)
    # parked cars in odd colors
    for k, (xx, y, col) in enumerate(((-9, 5.4, "#9a4ad0"), (7, 5.4, "#3f9a8c"), (16, 10.1, "#e05aa0"),
                                      (-17, 10.1, "#c8ff5a"), (-26, 5.4, "#5a8aff"), (26, 5.4, "#d0532f"))):
        cm = paint(f"car{k}", col, var=0.06, rough=0.35)
        box(f"car{k}_body", SX + xx - 1.9, y - 0.8, 0.35, SX + xx + 1.9, y + 0.8, 1.05, cm)
        box(f"car{k}_cab", SX + xx - 0.9, y - 0.7, 1.05, SX + xx + 0.9, y + 0.7, 1.7, cm)
        box(f"car{k}_glass", SX + xx - 0.8, y - 0.72, 1.12, SX + xx + 0.8, y + 0.72, 1.6,
            flat_emit("car_glass", "#1a2430", 1.0))
        for wx in (-1.25, 1.25):
            for wy in (-0.8, 0.8):
                prim("cyl", f"car{k}_w{wx}{wy}", (SX + xx + wx, y + wy, 0.38), (0.72, 0.72, 0.22),
                     rot=(math.radians(90), 0, 0), mat=paint("tyre", "#15121a"), v=16)
    # sky backdrop: purple to sick green, and a green moon
    sky = prim("plane", "sky", S(0, 70, 25), (260, 70, 1), rot=(math.radians(90), 0, 0),
               mat=sky_mat("sky_wrong", "#2a123a", "#4ac890", 1.0))
    sky.visible_shadow = False
    prim("sphere", "moon", S(9, 68, 30), (7, 7, 7), mat=flat_emit("moon", "#c8ff8a", 2.0), v=24)
    light("street_moon", "SUN", (0, 0, 10), 0.35, "#b0ffd8", rot=(math.radians(55), 0, math.radians(160)))


# ================================================================================================================
# characters
# ================================================================================================================
def nocoll():
    return coll("NOINK")


class Hero:
    """one character with a puppet per view; picks the view per frame, faces the lens (billboard)"""

    def __init__(self, name, views, wrist_band=True):
        self.name = name
        self.P = {}
        for view, exprs, looks in views:
            self.P[view] = CO.puppet(f"{name}_{view}", L, view, nocoll(), exprs=exprs, looks=looks,
                                     key_prefix=f"ym_{view}", wrist_band=wrist_band)

    def frame(self, K, cam, pos, heading, view=None, expr="neutral", look=0.0, pose=None, visible=True, bob=0.0,
              lean=0.0):
        pos = Vector(pos)
        d = cam - pos
        yaw = math.atan2(d.x, -d.y)
        h = Vector((math.cos(heading), math.sin(heading), 0))
        to_cam = Vector((d.x, d.y, 0)).normalized() if d.xy.length > 1e-4 else Vector((0, -1, 0))
        rel = math.degrees(math.acos(clamp(h.dot(to_cam), -1, 1)))
        if view is None:
            view = "front" if rel < 50 else ("back" if rel > 130 else "side")
            if view not in self.P:
                view = "front" if "front" in self.P else next(iter(self.P))
        right = Vector((math.cos(yaw), math.sin(yaw), 0))
        flip = -1.0 if (view == "side" and h.dot(right) < 0) else 1.0
        for v, P in self.P.items():
            on = visible and v == view
            K(P["root"], "location", tuple(pos) if on else (pos.x, pos.y, pos.z - 50), const=True)
            K(P["root"], "rotation_euler", (0, 0, yaw))
            K(P["root"], "scale", (flip, 1, 1) if on else (1, 1, 1), const=True)
            K(P["body"], "location", (0, 0, HIP_H + bob))
            K(P["body"], "rotation_euler", (0, lean * flip, 0))
            for (ex, lu), o in P["faces"].items():
                pick = (ex == expr and abs(lu - look) < 1e-6)
                if not any(e == expr and abs(l2 - look) < 1e-6 for e, l2 in P["faces"]):
                    pick = (ex, lu) == next(iter(P["faces"]))
                K(o, "scale", (1, 1, 1) if pick else (0, 0, 0), const=True)
            pz = dict(REST)
            pz.update(pose or {})
            for j, a in pz.items():
                if j in P:
                    K(P[j], "rotation_euler", (0, a, 0))
        return view


REST = dict(hipa=0.0, hipb=0.0, kneea=0.0, kneeb=0.0, sha=0.12, shb=-0.12, ela=0.0, elb=0.0, head=0.0)


def walk_pose(t, f=1.6, phase=0.0, amp=1.0, view="side"):
    ph = 2 * math.pi * (f * t + phase)
    s, c = math.sin(ph), math.cos(ph)
    if view == "side":
        return dict(hipa=-0.42 * amp * s, hipb=0.42 * amp * s,
                    kneea=amp * (0.08 + 0.55 * max(0.0, c)), kneeb=amp * (0.08 + 0.55 * max(0.0, -c)),
                    sha=0.38 * amp * s, shb=-0.38 * amp * s, ela=-0.25 * amp, elb=-0.25 * amp), \
            0.012 * amp * abs(c)
    return dict(sha=0.12 + 0.07 * amp * s, shb=-0.12 + 0.07 * amp * s, ela=0.0, elb=0.0,
                kneea=0.25 * amp * max(0.0, s), kneeb=0.25 * amp * max(0.0, -s)), 0.012 * amp * abs(c)


class Arm:
    """a straight arm (upper arm + forearm with the red wristband + ball hand) aimed from `start` to `hand`"""

    def __init__(self, name):
        c = nocoll()
        self.root = CO._empty(name, (0, 0, 0), None, c)
        ua = CO._empty(f"{name}_ua", (0, 0, 0), self.root, c)
        CO.mount(CO.paint_limb("arm", CO.SK["UA"], CO.LIMB), "arm_upper", f"{name}_upper", ua, c)
        el = CO._empty(f"{name}_el", (0, 0, -CO.SK["UA"]), self.root, c)
        CO.mount(CO.paint_limb("fore", CO.SK["FA"], CO.LIMB, CO.hx(L["band"])), "arm_fore_band", f"{name}_fore", el, c)
        hd = CO._empty(f"{name}_hand", (0, -0.004, -CO.SK["FA"] - 0.01), el, c)
        CO.mount(CO.paint_hand(), "arm_hand", f"{name}_handc", hd, c, unlit=True)
        self.len = CO.SK["UA"] + CO.SK["FA"] + 0.01

    def frame(self, K, cam, hand, direction, visible=True):
        hand, direction = Vector(hand), Vector(direction).normalized()
        start = hand - direction * self.len
        z = -direction
        to_cam = (cam - start).normalized()
        y = -(to_cam - z * to_cam.dot(z)).normalized()
        x = y.cross(z)
        m = Matrix((x, y, z)).transposed()
        K(self.root, "location", tuple(start) if visible else (start.x, start.y, start.z - 50), const=True)
        K(self.root, "rotation_euler", tuple(m.to_euler("XYZ")))


class Crowd:
    """hundreds of Alexes: instanced walk-cycle sources (side view, 4 phases) and standing sources (front view)"""

    def __init__(self, n_lanes_y, seed=3):
        rnd = random.Random(seed)
        self.src_walk, self.src_stand = [], []
        for k in range(4):
            cl = bpy.data.collections.new(f"crowd_walk{k}")
            P = CO.puppet(f"cw{k}", L, "side", cl, exprs=("neutral",), key_prefix="ym_side")
            self.src_walk.append((cl, P, k / 4))
        for k, lu in enumerate((0.0, 0.0)):
            cl = bpy.data.collections.new(f"crowd_stand{k}")
            P = CO.puppet(f"cs{k}", L, "front", cl, exprs=("neutral",), looks=(lu,), key_prefix="ym_front")
            self.src_stand.append((cl, P))
        self.members = []
        c = nocoll()
        for li, y in enumerate(n_lanes_y):
            direction = 1 if li % 2 == 0 else -1
            x = -46 + rnd.uniform(0, 3)
            while x < 46:
                v = rnd.uniform(0.85, 1.15)
                yy = y + rnd.uniform(-0.25, 0.25)
                w = bpy.data.objects.new(f"cwI{len(self.members)}", None)
                w.instance_type = "COLLECTION"
                k = rnd.randrange(4)
                w.instance_collection = self.src_walk[k][0]
                c.objects.link(w)
                s = bpy.data.objects.new(f"csI{len(self.members)}", None)
                s.instance_type = "COLLECTION"
                s.instance_collection = self.src_stand[rnd.randrange(2)][0]
                c.objects.link(s)
                self.members.append(dict(x0=x, y=yy, v=v * direction, w=w, s=s, sc=rnd.uniform(0.96, 1.04)))
                x += rnd.uniform(1.7, 3.0)
        self.t0 = 22.0

    def pos(self, m, t):
        return S(m["x0"] + m["v"] * (t - self.t0), m["y"], 0.0)

    def key_sources(self, K, t):
        for cl, P, ph in self.src_walk:
            pz, bob = walk_pose(t, 1.55, ph)
            for j, a in pz.items():
                K(P[j], "rotation_euler", (0, a, 0))
            K(P["body"], "location", (0, 0, HIP_H + bob))
            K(P["sha"], "rotation_euler", (0, pz["sha"], 0))
        for cl, P in self.src_stand:
            for j, a in REST.items():
                if j in P:
                    K(P[j], "rotation_euler", (0, a, 0))

    def frame(self, K, cam, t, turn_at, near_first=True):
        for i, m in enumerate(self.members):
            p = self.pos(m, t)
            # the ripple: the nearest turn first
            tt = turn_at + 0.04 * (m["y"] - 3.0) + 0.004 * abs(m["x0"] + m["v"] * (turn_at - self.t0))
            turned = t >= tt
            if turned:
                p = self.pos(m, tt)
            d = cam - p
            yaw = math.atan2(d.x, -d.y)
            right = Vector((math.cos(yaw), math.sin(yaw), 0))
            flip = 1.0 if m["v"] * right.x >= 0 else -1.0
            K(m["w"], "location", tuple(p))
            K(m["w"], "rotation_euler", (0, 0, yaw))
            K(m["w"], "scale", (0, 0, 0) if turned else (flip * m["sc"], m["sc"], m["sc"]), const=True)
            K(m["s"], "location", tuple(p))
            K(m["s"], "rotation_euler", (0, 0, yaw))
            K(m["s"], "scale", (m["sc"],) * 3 if turned else (0, 0, 0), const=True)


# ================================================================================================================
# story: what happens when
# ================================================================================================================
def norm(w):
    import re
    return re.sub(r"[^a-z0-9'-]", "", w.lower().replace("’", "'"))


def word_t(words, w, nth=1, after=0.0):
    k = 0
    for x, t, e in words:
        if t >= after - 1e-6 and norm(x) == norm(w):
            k += 1
            if k == nth:
                return t
    raise KeyError(w)


class Story:
    def __init__(self, plan):
        self.plan = plan
        self.words = plan["words"]
        self.shots = {s["id"]: s for s in plan["shots"]}
        wt = lambda w, after=0.0: word_t(self.words, w, 1, after)
        self.t_press = wt("pressed")
        self.t_ten = wt("ten")
        self.t_down = wt("down")
        self.t_flick = wt("flickered")
        self.t_screen = wt("screen")
        self.t_zero = wt("zero")
        self.t_doors = wt("doors")
        self.t_opened = wt("opened")
        self.t_looked = wt("looked")
        self.t_whisper = wt("whispered")
        self.t_youre = wt("you're")
        self.t_turned = wt("turned")
        self.t_began = wt("began")
        self.t_shut = wt("shut")
        self.t_hand = wt("hand", self.shots["S12"]["t"] - 0.2)
        self.t_own = wt("own")
        self.end = plan["duration_s"]

    # cab doors: 0 = closed, 1 = open
    def door_open(self, t):
        if t < self.t_doors + 0.1:
            return 0.0
        if t < self.t_began:
            return ease(clamp((t - self.t_doors - 0.1) / 1.8))
        # closing slowly, stopped by the hand in the gap
        u = ease(clamp((t - self.t_began - 0.25) / (self.t_hand + 0.5 - self.t_began)))
        return max(0.13, 1.0 - u)

    def needle(self, t):
        """lobby dial: drifts past 1 into the blank side"""
        return math.radians(171 - 3 * math.sin(t * 2.1)) if t < 3.0 else math.radians(171 + 14 * smooth(3.0, 4.2, t))

    def lamp(self, t):
        """cab lamp level 0..1 (flicker after 'flickered', the cold light after the doors open)"""
        a = t - self.t_flick
        if 0 <= a < 1.3:
            pat = [1, 0.15, 0.9, 0.05, 0.0, 0.7, 0.1, 1, 0.3, 1, 1, 0.6, 1]
            return pat[min(len(pat) - 1, int(a / 0.1))]
        if self.t_zero - 0.2 <= t < self.t_zero + 0.25:
            return 0.25
        if t >= self.shots["S11"]["t"]:
            return 0.55 + 0.25 * (math.sin(t * 37) > 0.6)
        return 1.0

    def digit(self, t):
        """which display digit shows: 0 '1', 1 '0', glitch layers 2..5"""
        if t < self.t_screen + 0.6:
            return [0]
        if t < self.t_zero - 0.05:
            g = int((t - self.t_screen) * 15) % 5
            return [[0], [0, 2, 3], [1, 4], [0, 5], [2, 1]][g]
        return [1]


# ================================================================================================================
# per frame: characters and props
# ================================================================================================================
def frame_story(K, st, cam, shot, t, H, crowd, arms):
    sid = shot["id"]
    alex, clone = H["alex"], H["clone"]
    press_arm, hand_arm = arms
    # ---- lobby walk (S01/S02): from the rug's near end into the glowing cab
    s2 = st.shots["S02"]["t"]
    y0, y1 = 1.3, 6.75
    u = clamp((t - s2) / (st.shots["S03"]["t"] - s2 - 0.1))
    ap_lobby = V(0.05, y0 + (y1 - y0) * u, 0)
    # ---- cab
    cab_spot = S(-0.18, -0.85, 0)
    a_heading = math.pi / 2            # facing +y (the doors)
    expr, look, pose, bob, lean, view = "neutral", 0.0, {}, 0.0, 0.0, None
    vis_alex, apos = True, cab_spot
    if sid in ("S01",):
        vis_alex = False
        apos = V(0.05, y0, 0)
    elif sid == "S02":
        apos = ap_lobby
        pz, bob = walk_pose(t, 1.55, 0.0, 1.0 if u < 1 else 0.0, view="back")
        pose = pz
    elif sid in ("S03", "S04", "S05", "S06"):
        apos = cab_spot
        if t >= st.t_down:
            expr = "worried"
        if sid == "S05" or t >= st.t_screen:
            look = 0.0
        if sid == "S04" and t >= st.t_flick:
            expr = "worried"
            pose = dict(sha=0.3, shb=-0.3, ela=-1.6, elb=1.6)
    elif sid in ("S07", "S08", "S09", "S10"):
        vis_alex = False            # we are him: the lens is in the doorway
        apos = S(0.0, -0.25, 0)
    elif sid in ("S11", "S12"):
        # backs away from the doors in shock
        k = ease(clamp((t - st.shots["S11"]["t"] - 0.2) / 1.6))
        apos = S(0.1 - 0.35 * k, -0.35 - 0.85 * k, 0)
        expr = "shock"
        pose = dict(sha=0.35, shb=-0.35, ela=-2.5, elb=2.5)
        if sid == "S12" and t >= st.t_own - 0.6:
            # he lifts his own right wrist: the same red band
            r = ease(clamp((t - st.t_own + 0.6) / 0.6))
            pose = dict(sha=0.35, shb=-0.35 - 1.25 * r, ela=-2.5, elb=2.5 + 1.7 * r)
    alex.frame(K, cam, apos, a_heading, view=view, expr=expr, look=look, pose=pose, visible=vis_alex, bob=bob,
               lean=lean)
    # ---- the whisperer (one of the crowd): walks the near lane, stops, looks up
    stop = st.t_looked - 0.3
    wy, wx0 = 2.7, -0.9 - 1.05 * (stop - 26.0)
    tw = min(t, stop)
    wpos = S(wx0 + 1.05 * (tw - 26.0), wy, 0)
    if t < stop:
        pz, bob = walk_pose(t, 1.55, 0.3)
        clone.frame(K, cam, wpos, 0.0, view="side", pose=pz, bob=bob, visible=sid in ("S07", "S08", "S09"))
    else:
        lu = 0.6 if t >= st.t_looked else 0.0
        ex = "whisper" if st.t_whisper - 0.1 <= t < st.t_whisper + 1.9 or st.t_youre <= t < st.shots["S10"]["t"] \
            else "neutral"
        clone.frame(K, cam, wpos, -math.pi / 2, view="front", expr=ex, look=lu if ex == "neutral" else 0.6,
                    visible=sid in ("S07", "S08", "S09", "S10"))
    # ---- crowd
    if 21.5 <= t <= 44.5:
        crowd.key_sources(K, t)
        crowd.frame(K, cam, t, st.t_turned - 0.25)
    # ---- arms
    btn = S(CAB_W / 2 - 0.03 - 0.035, -0.47, 1.28)  # in front of button 10 (row 4, col 1)
    if sid == "S03":
        k = smooth(st.t_press - 0.1, st.t_ten - 0.05, t) - 0.6 * smooth(st.t_ten + 0.2, st.t_ten + 0.6, t)
        hand = btn + Vector((0.02 - 0.25 * (1 - k), -0.05 * (1 - k), -0.14 * (1 - k)))
        press_arm.frame(K, cam, hand, Vector((0.55, 0.25, 0.45)))
    else:
        press_arm.frame(K, cam, btn, Vector((0.55, 0.25, 0.45)), visible=False)
    if sid == "S12" and t >= st.t_hand - 0.05:
        k = ease(clamp((t - st.t_hand + 0.05) / 0.9))
        hand = S(-0.05 * k, 0.2 - 0.42 * k, 1.12 - 0.05 * k)
        hand_arm.frame(K, cam, hand, Vector((-0.25, -0.95, -0.12)))
    else:
        hand_arm.frame(K, cam, S(0, 0.5, 1.1), Vector((0, -1, 0)), visible=False)
    # ---- props
    op = st.door_open(t)
    for s, o in W["doors"]:
        K(o, "location", tuple(S(s * (DOOR_W / 4 + op * DOOR_W * 0.47), 0.02, 0)))
    K(W["needle"], "rotation_euler", (0, -st.needle(t) + math.pi / 2, 0))
    lit = 1.0 if t >= st.t_ten else 0.0
    KN(K, W["btn_lit_m"].node_tree, 'nodes["Emission"].inputs[1].default_value', 2.5 * lit)
    dn = 1.0 if t >= st.t_down else 0.0
    KN(K, W["arrow_dn_m"].node_tree, 'nodes["Emission"].inputs[1].default_value', 3.0 * dn)
    for k, o in W["digits"].items():
        K(o, "scale", (1, 1, 1) if k in st.digit(t) else (0, 0, 0), const=True)
    lv = st.lamp(t)
    K(W["cab_light"].data, "energy", 70 * lv)
    KN(K, W["cab_lamp_m"].node_tree, 'nodes["Emission"].inputs[1].default_value', 5.0 * lv)
    unlit = 1.0 if sid not in ("S04",) or lv > 0.5 else 0.3
    KN(K, CO.face_group(), 'nodes["Unlit"].outputs[0].default_value', unlit)
    K(W["spill"].data, "energy", 160 * op)


# ================================================================================================================
# cameras
# ================================================================================================================
def camera_specs(st):
    s = lambda x, y, z: (SX + x, y, z)
    return {
        "S01": (aim((0.5, -5.6, 1.45), (0.0, 6.0, 1.2), 44, 0.5),
                {"imagine": {"frac": 0.1}, "elevator": {"frac": 0.12},
                 "shouldn't": {"to": aim((0.0, 4.5, 2.0), (0.0, 5.9, DOOR_H + 0.62), 42, 0.5), "dur": 0.55}}),
        "S02": (aim((1.25, -1.6, 1.15), (0.05, 6.4, 0.95), 40, 0.5),
                {"one": {"up": 0.25}, "alex": {"frac": 0.1}, "": {"side": 0.4},
                 "elevator": {"to": aim((0.45, 3.0, 1.25), (0.05, 6.8, 1.05), 40, 0.45), "dur": 0.9}}),
        "S03": (aim(s(-0.05, -0.95, 1.45), s(CAB_W / 2, -0.42, 1.25), 44, 0.5),
                {"he": {"frac": 0.05}, "pressed": {"frac": 0.12}, "ten": {"frac": 0.12}}),
        "S04": (aim(s(0.25, -0.05, 1.2), s(-0.18, -0.85, 1.05), 66, 0.45),
                {"but": {"frac": -0.05}, "down": {"up": -0.05},
                 "lights": {"deg": 10}, "flickered": {"frac": 0.1}}),
        "S05": (aim(s(0.15, -1.25, 1.45), s(0.0, -0.07, DOOR_H + 0.1), 50, 0.45),
                {"then": {"frac": 0.1}, "screen": {"frac": 0.25}, "zero": {"frac": 0.12}}),
        "S06": (aim(s(0.3, -1.55, 1.8), s(-0.1, 0.6, 1.0), 60, 0.45),
                {"doors": {"frac": -0.04}, "opened": {"frac": 0.12}}),
        "S07": (aim(s(0.0, -0.7, 1.2), s(0.0, 14.0, 1.7), 50, 0.5),
                {"outside": {"to": aim(s(0.0, 1.6, 1.55), s(0.0, 16.0, 3.0), 52, 0.5), "dur": 1.1},
                 "city": {"frac": -0.05}, "": {"up": 0.8}, "wrong": {"frac": 0.06}}),
        "S08": (aim(s(-3.4, 1.95, 2.25), s(6.0, 6.5, 0.9), 50, 0.45),
                {"every": {"deg": 6}, "": {"deg": 5}, "exactly": {"frac": 0.1},
                 "alex": {"frac": 0.06},
                 "hundreds": {"to": aim(s(1.0, 0.6, 9.5), s(-2.0, 9.0, 0.6), 54, 0.45), "dur": 1.3},
                 "versions": {"frac": -0.05}, "himself": {"frac": 0.06}}),
        "S09": (aim(s(-0.4, 0.9, 1.85), s(-0.9, 2.7, 1.05), 48, 0.42),
                {"one": {"frac": 0.06}, "suddenly": {"frac": 0.08},
                 "you're": {"to": aim(s(-0.75, 1.45, 1.6), s(-0.95, 2.7, 1.1), 44, 0.45), "dur": 0.9},
                 "here": {"frac": 0.06}}),
        "S10": (aim(s(0.05, 0.12, 1.3), s(0.0, 12.0, 1.0), 48, 0.5),
                {"then": {"frac": -0.01}, "every": {"deg": 1.2}, "turned": {"frac": 0.12}}),
        "S11": (aim(s(0.25, 2.6, 1.25), s(0.0, -1.0, 1.0), 50, 0.45),
                {"and": {"frac": -0.04}, "closing": {"frac": 0.03}, "but": {"frac": 0.03}, "shut": {"frac": 0.04}}),
        "S12": (aim(s(0.12, -0.95, 1.18), s(-0.04, -0.1, 1.07), 46, 0.5),
                {"hand": {"frac": 0.1}, "it": {"frac": 0.04},
                 "own": {"to": aim(s(0.35, -0.2, 1.25), s(-0.2, -1.2, 1.08), 62, 0.42), "dur": 0.5}}),
    }


def cam_state(st, specs, shot, t):
    base, prms = specs[shot["id"]]
    beats = []
    for b in st.plan["beats"]:
        if b["shot"] != shot["id"]:
            continue
        bb = dict(b)
        if norm(b["word"]) in prms:
            bb["prm"] = prms[norm(b["word"])]
        beats.append(bb)
    p = pose_at(base, beats, shot["t"], t)
    # the cab shakes once it goes down
    if shot["id"] in ("S04", "S05") and t >= st.t_down:
        a = min(1.0, (t - st.t_down) / 0.5)
        p.pos = p.pos + Vector((0.004 * math.sin(t * 31), 0.0, 0.006 * math.sin(t * 23 + 1))) * a
    return p


# ================================================================================================================
# main
# ================================================================================================================
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", default=str(ROOT / "plan.json"))
    ap.add_argument("--out", default=str(ROOT / "out/frames"))
    ap.add_argument("--scale", type=int, default=100)
    ap.add_argument("--samples", type=int, default=5)
    ap.add_argument("--frames", default="")
    ap.add_argument("--no-handles", action="store_true")
    ap.add_argument("--handles-only", action="store_true")
    ap.add_argument("--save", default="")
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--threads", type=int, default=0)
    ap.add_argument("--stride", default="", help="k/n: render every n-th pending frame starting at k (workers)")
    args = ap.parse_args(sys.argv[1:])

    plan = json.loads(Path(args.plan).read_text())
    st = Story(plan)
    shots = plan["shots"]

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    world = bpy.data.worlds.new("world")
    sc.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = CC("#1a1424")
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.4
    build_lobby()
    build_cab()
    build_street()
    H = {"alex": Hero("alex", [("front", ("neutral", "worried", "shock"), (0.0,)),
                               ("side", ("neutral", "worried"), (0.0,)),
                               ("back", ("neutral",), (0.0,))]),
         "clone": Hero("clone", [("side", ("neutral",), (0.0,)),
                                 ("front", ("neutral", "whisper"), (0.0, 0.6))])}
    lanes = [3.4, 4.0, 6.7, 7.6, 8.5, 11.8, 12.6, 13.4, 14.4, 15.3]
    crowd = Crowd(lanes)
    arms = (Arm("press_arm"), Arm("hand_arm"))

    cam_d = bpy.data.cameras.new("cam")
    cam_d.sensor_fit, cam_d.sensor_height = "VERTICAL", 24.0
    cam_d.clip_start, cam_d.clip_end = 0.03, 400
    cam = bpy.data.objects.new("cam", cam_d)
    sc.collection.objects.link(cam)
    sc.camera = cam
    specs = camera_specs(st)

    n_main = int(round(plan["duration_s"] * FPS))
    entries = []
    shot_at = lambda t: [s for s in shots if s["t"] <= t + 1e-6][-1]
    for f in range(1, n_main + 1):
        t = (f - 1) / FPS
        entries.append((f, shot_at(t), t))
    handles = []
    hf = 5001
    for i, s in enumerate(shots[1:], start=1):
        n = XFADE.get(s["transition"], 4)
        first = int(math.ceil(s["t"] * FPS - 1e-6)) + 1
        for k in range(n):
            f_main = first + k
            handles.append((hf + k, shots[i - 1], (f_main - 1) / FPS, s["id"], k, f_main))
        hf += 50
    for h in handles:
        entries.append((h[0], h[1], h[2]))

    K = Keys()
    cut_frames = set()
    prev_eul = None
    order = sorted(entries, key=lambda e: e[0])
    for idx, (f, shot, t) in enumerate(order):
        K.frame = f
        nxt = order[idx + 1] if idx + 1 < len(order) else None
        if nxt is None or nxt[1]["id"] != shot["id"] or nxt[0] != f + 1:
            cut_frames.add(f)
        p = cam_state(st, specs, shot, t)
        d = p.look - p.pos
        q = d.to_track_quat("-Z", "Y")
        q = q @ Matrix.Rotation(p.roll, 4, "Z").to_quaternion()
        e = q.to_euler("XYZ", prev_eul) if prev_eul is not None and f - 1 not in cut_frames else q.to_euler("XYZ")
        prev_eul = e
        K(cam, "location", tuple(p.pos))
        K(cam, "rotation_euler", tuple(e))
        K(cam_d, "lens", 12.0 / math.tan(math.radians(p.fov) / 2))
        frame_story(K, st, p.pos, shot, t, H, crowd, arms)
    K.flush(cut_frames)

    r = sc.render
    r.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = args.samples
    sc.cycles.use_adaptive_sampling = True
    sc.cycles.adaptive_threshold = 0.05
    sc.cycles.use_denoising = True
    try:
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
    except TypeError:
        pass
    # flat cut-out look: two bounces are enough (tested: 5 samples + denoise matches 12 samples at 4 bounces)
    sc.cycles.max_bounces, sc.cycles.diffuse_bounces, sc.cycles.glossy_bounces = 2, 1, 1
    sc.cycles.transmission_bounces, sc.cycles.transparent_max_bounces = 0, 12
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
    # ink: Freestyle on the sets only (the puppets carry their own ink)
    r.use_freestyle = True
    r.line_thickness_mode = "ABSOLUTE"
    r.line_thickness = 1.0
    fs = sc.view_layers[0].freestyle_settings
    fs.crease_angle = math.radians(128)
    for ls in list(fs.linesets):
        fs.linesets.remove(ls)
    ls = fs.linesets.new("set")
    ls.select_by_visibility = True
    ls.select_by_edge_types = True
    ls.select_silhouette = ls.select_border = ls.select_crease = True
    ls.select_external_contour = True
    ls.select_by_collection = True
    ls.collection = coll("NOINK")
    ls.collection_negation = "EXCLUSIVE"
    ls.linestyle.color = CC("#2b2920")[:3]
    ls.linestyle.thickness = 2.4 * args.scale / 100.0
    ls.linestyle.thickness_position = "CENTER"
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
    if args.stride:
        k, n = (int(x) for x in args.stride.split("/"))
        todo = todo[k::n]
    import time
    t0 = time.time()
    done = 0
    for f, path in todo:
        if path.exists() and path.stat().st_size > 0:
            continue
        sc.frame_set(f)
        r.filepath = str(path.with_suffix(".tmp.png"))
        tt = time.time()
        bpy.ops.render.render(write_still=True)
        Path(r.filepath).rename(path)
        done += 1
        print(f"FRAME {f} -> {path.name} {time.time() - tt:.1f}s (done {done}/{len(todo)}, "
              f"elapsed {time.time() - t0:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
