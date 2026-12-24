"""Model what stands behind the pens: a worn dirt bank and a full bulk sack. Run with: blender -b --factory-startup -P tools/art/build_outside.py"""
import math, pathlib
import bmesh, bpy
from mathutils import Vector, noise

OUT = pathlib.Path(__file__).resolve().parents[2] / "SourceArt/export"


def bank():
    """A 34 m strip of trampled earth that climbs away from the building, cut by rain gullies."""
    bm = bmesh.new()
    nx, ny = 340, 70
    grid = []
    for j in range(ny + 1):
        for i in range(nx + 1):
            x, y = (i / nx - 0.5) * 34, j / ny * 7
            t = min(1, max(0, (y - 0.4) / 4.6))
            z = 1.35 * t * t * (3 - 2 * t) * (0.75 + 0.5 * noise.noise((x * 0.13, 1.7, 0)))
            z += 0.22 * noise.fractal((x * 0.5, y * 0.5, 0), 0.9, 2, 5) * (0.3 + t)
            z -= 0.30 * t * (1 - t) * max(0, noise.noise((x * 0.9, y * 0.12, 8))) * 3
            z += 0.035 * noise.fractal((x * 4, y * 4, 3), 0.7, 2, 4)
            grid.append(bm.verts.new((x, y, z - 0.12 * (1 - t))))
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            bm.faces.new((grid[a], grid[a + 1], grid[a + nx + 2], grid[a + nx + 1]))
    uv = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        f.smooth = True
        for lp in f.loops:
            lp[uv].uv = lp.vert.co.xy / 1.6
    return bm


def sack():
    """A woven bulk sack, 1 m wide, filled until its sides belly out, with a gathered top and four slack lifting loops."""
    bm = bmesh.new()
    n, rows = 160, 110
    ring = []
    for j in range(rows + 1):
        t = j / rows
        z = 1.25 * t
        belly = 0.50 * (1 + 0.16 * math.sin(math.pi * min(1, t * 1.12)) ** 0.8)
        neck = max(0, (t - 0.80) / 0.20)
        size = belly * (1 - 0.72 * neck ** 1.6) * (1 - 0.10 * max(0, 1 - t * 12))
        for i in range(n):
            a = 2 * math.pi * i / n
            c, s = math.cos(a), math.sin(a)
            p = 4.5 - 2.2 * neck
            r = size / (abs(c) ** p + abs(s) ** p) ** (1 / p)
            fold = 0.050 * neck * math.sin(a * 17 + 2 * noise.noise((c * 2, s * 2, 0)))
            crease = 0.020 * noise.fractal((c * 3 + 5, s * 3, z * 1.1), 0.8, 2, 4) + 0.010 * abs(noise.noise((c * 7, s * 7, z * 2.2)))
            r += fold + crease
            ring.append(bm.verts.new((r * c + 0.05 * t * t, r * s, z - 0.06 * neck ** 2 * (1 + math.sin(a * 3)))))
    uv = bm.loops.layers.uv.new("UVMap")
    for j in range(rows):
        for i in range(n):
            k = (i + 1) % n
            f = bm.faces.new((ring[j * n + i], ring[j * n + k], ring[(j + 1) * n + k], ring[(j + 1) * n + i]))
            f.smooth = True
            for lp, (u, v) in zip(f.loops, ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))):
                lp[uv].uv = (u / n * 4, v / rows * 1.25)
    top = bm.faces.new(ring[-n:])
    for lp in top.loops:
        lp[uv].uv = lp.vert.co.xy
    for q in range(4):
        a = math.pi / 4 + q * math.pi / 2
        at, side = Vector((0.50 * math.cos(a), 0.50 * math.sin(a), 1.0)), Vector((-math.sin(a), math.cos(a), 0))
        out = Vector((math.cos(a), math.sin(a), 0))
        last = None
        for i in range(29):
            t = i / 28
            p = at + side * (t - 0.5) * 0.34 + Vector((0, 0, 0.20 * math.sin(math.pi * t))) + out * 0.13 * math.sin(math.pi * t)
            pair = (bm.verts.new(p + out * 0.028), bm.verts.new(p - out * 0.028))
            if last:
                f = bm.faces.new((last[0], pair[0], pair[1], last[1]))
                for lp in f.loops:
                    lp[uv].uv = lp.vert.co.xz
            last = pair
    bm.normal_update()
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
    bpy.ops.export_scene.fbx(filepath=str(OUT / f"{name}.fbx"), use_selection=True, object_types={"MESH"}, apply_scale_options="FBX_SCALE_UNITS", mesh_smooth_type="FACE", path_mode="STRIP")
    print("OUTSIDE", name, len(me.polygons), [round(v, 2) for v in ob.dimensions])


bpy.ops.wm.read_factory_settings(use_empty=True)
export("SM_Bank", bank())
export("SM_Sack", sack())
