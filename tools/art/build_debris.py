"""Loose litter for the pen floor: trampled straw and clods of muck.

blender -b --factory-startup -P tools/art/build_debris.py      writes SourceArt/export/SM_Straw_*.fbx and SM_Clod_*.fbx
"""
import math, pathlib
import bpy, bmesh
import numpy as np
from mathutils import Vector, noise

OUT = pathlib.Path(__file__).resolve().parents[2] / "SourceArt/export"
rng = np.random.default_rng(12)


def straw(name, count, spread):
    """Flattened, kinked stalks, split at the ends, lying almost flat and crossing each other."""
    bm = bmesh.new()
    uv, col = bm.loops.layers.uv.new("UVMap"), bm.loops.layers.float_color.new("Col")
    for _ in range(count):
        length, width = rng.uniform(0.03, 0.17) * rng.uniform(0.5, 1), rng.uniform(0.0009, 0.0024)
        at, turn = rng.normal(0, spread, 2), rng.uniform(0, 2 * math.pi)
        p, h = Vector((*at, 0.002 + 0.007 * rng.random() ** 2)), turn
        kink, bend, tip = rng.integers(2, 7), rng.normal(0, 0.022), rng.normal(0, 0.05)
        shade, n, rows = rng.random(), 8, []
        for i in range(n + 1):
            side = Vector((-math.sin(h), math.cos(h), 0)) * width * (1 if i < n else 0.35)
            q = p.copy()
            q.z = max(0.0012, q.z)
            rows.append([bm.verts.new(q - side), bm.verts.new(q + Vector((0, 0, width * 0.55))), bm.verts.new(q + side)])
            h += bend + (rng.normal(0, 0.45) if i == kink and shade > 0.6 else 0)
            p = p + Vector((math.cos(h), math.sin(h), tip)) * length / n
            tip *= 0.8
        for i, (a, b) in enumerate(zip(rows, rows[1:])):
            for k in (0, 1):
                f = bm.faces.new((a[k], b[k], b[k + 1], a[k + 1]))
                f.smooth = True
                for lp, (x, y) in zip(f.loops, ((i, k), (i + 1, k), (i + 1, k + 1), (i, k + 1))):
                    lp[uv].uv = (y / 2, x / n)
                    lp[col] = (shade, 0, 0, 1)
    return bm


def clod(name, size, seed):
    """A lump of trodden muck: torn, sunk into the floor, crumbs beside it."""
    bm = bmesh.new()
    for k in range(6):
        s = size * (1 if k == 0 else rng.uniform(0.08, 0.26))
        at = Vector((0, 0, 0)) if k == 0 else Vector((*(rng.normal(0, size * 1.1, 2)), 0))
        part = bmesh.new()
        bmesh.ops.create_icosphere(part, subdivisions=5 if k == 0 else 3, radius=1)
        for v in part.verts:
            d = v.co.normalized()
            r = 1 + 0.55 * noise.fractal(d * 1.3 + Vector((seed + k * 7, 0, 0)), 1, 2, 3) + 0.30 * noise.fractal(d * 4 + Vector((0, seed + k, 0)), 0.8, 2, 5)
            v.co = Vector((d.x * r * 1.25, d.y * r, d.z * r * 0.42 - 0.08)) * s + at
        me = bpy.data.meshes.new("part")
        part.to_mesh(me)
        bm.from_mesh(me)
        part.free()
    bm.normal_update()
    uv = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        f.smooth = True
        a = max(range(3), key=lambda i: abs(f.normal[i]))
        for lp in f.loops:
            c = lp.vert.co
            lp[uv].uv = Vector(((c.y, c.z), (c.x, c.z), (c.x, c.y))[a]) / 0.6
    return bm


def export(name, bm):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.export_scene.fbx(filepath=str(OUT / f"{name}.fbx"), use_selection=True, object_types={"MESH"}, apply_scale_options="FBX_SCALE_UNITS", mesh_smooth_type="FACE",
                             colors_type="LINEAR", path_mode="STRIP")
    print("DEBRIS", name, len(me.polygons), [round(v, 3) for v in ob.dimensions])


bpy.ops.wm.read_factory_settings(use_empty=True)
for i, (n, s) in enumerate(((60, 0.16), (26, 0.12), (9, 0.09))):
    export(f"SM_Straw_{i}", straw("", n, s))
for i, s in enumerate((0.045, 0.030, 0.020)):
    export(f"SM_Clod_{i}", clod("", s, 3.7 * i + 1))
