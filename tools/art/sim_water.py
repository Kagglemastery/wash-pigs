"""Simulate the hose water as liquid (Mantaflow FLIP) and save the particles of every frame. render_water.py turns them into sprite sheets.

blender -b --factory-startup -P tools/art/sim_water.py -- hit|jet [resolution] [frames]
hit: the jet strikes a rounded flank. The surface normal is +Z and the jet comes down at 40 degrees to it, moving toward +X.
jet: the jet in free flight along +X.
Output: Saved/Sim/<name>_<resolution>/p_0001.npz with positions (m) and velocities (m/s).
"""
import math, pathlib, shutil, sys, time
import bpy
import numpy as np
from mathutils import Vector

ROOT = pathlib.Path(__file__).resolve().parents[2]
args = sys.argv[sys.argv.index("--") + 1:]
kind, res, frames = args[0], int(args[1]) if len(args) > 1 else 96, int(args[2]) if len(args) > 2 else 40
FPS = 300  # the water crosses 6 cm in a frame
SPEED = 18.0
out = ROOT / f"Saved/Sim/{kind}_{res}"
cache = out / "cache"
if cache.exists():
    shutil.rmtree(cache)  # only ever holds this script's own bake
cache.mkdir(parents=True, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.fps, scene.frame_start, scene.frame_end = FPS, 1, frames


def activate(ob):
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob


def fluid(ob, kind_):
    activate(ob)
    m = ob.modifiers.new("Fluid", "FLUID")
    m.fluid_type = kind_
    return m


size, center = ((0.92, 0.84, 0.52), (0.06, 0, 0.18)) if kind == "hit" else ((3.2, 0.36, 0.36), (1.6, 0, 0))
bpy.ops.mesh.primitive_cube_add(size=1, location=center)
box = bpy.context.object
box.scale = size
activate(box)
bpy.ops.object.transform_apply(location=False, scale=True)
d = fluid(box, "DOMAIN").domain_settings
d.domain_type, d.resolution_max = "LIQUID", res
d.use_adaptive_domain = False if hasattr(d, "use_adaptive_domain") else False
d.use_adaptive_timesteps, d.timesteps_min, d.timesteps_max, d.cfl_condition = True, 1, 3, 5.0
d.use_mesh = False
d.particle_radius, d.particle_number, d.particle_randomness = 1.0, 3, 0.7
d.particle_band_width = 4.0
d.flip_ratio = 0.99
d.gravity = (0, 0, -9.81) if hasattr(d, "gravity") else None
for side in ("front", "back", "left", "right", "top", "bottom"):
    setattr(d, f"use_collision_border_{side}", False)
d.cache_type, d.cache_directory = "ALL", str(cache)
d.cache_frame_start, d.cache_frame_end = 1, frames

way = Vector((math.sin(math.radians(40)), 0, -math.cos(math.radians(40)))) if kind == "hit" else Vector((1, 0, 0))
start = -way * 0.42 + Vector((0, 0, 0.015)) if kind == "hit" else Vector((0.07, 0, 0))
# A bundle of thin streams that each wander on their own, so the stream carries swirl and lumps from the start like a real hose does.
rng = np.random.default_rng(3)
side, up = way.orthogonal().normalized(), way.cross(way.orthogonal()).normalized()
for k in range(19):
    a, r = k * 2.39996, 0.019 * math.sqrt(k / 18)
    off = (side * math.cos(a) + up * math.sin(a)) * r
    bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=6, radius=0.0062, location=start + off)
    ob = bpy.context.object
    ob.scale = (1, 1, 1)
    f = fluid(ob, "FLOW").flow_settings
    f.flow_type, f.flow_behavior, f.subframes = "LIQUID", "INFLOW", 4
    f.use_initial_velocity = True
    j = np.zeros(3)
    for fr in range(1, frames + 1):
        j = 0.55 * j + rng.normal(0, 1, 3) * (0.017, 0.017, 0.035)
        v = (way * (1 + j[2]) + side * j[0] + up * j[1]) * SPEED
        f.velocity_coord = v
        f.keyframe_insert("velocity_coord", frame=fr)
if kind == "hit":
    bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=1, location=(0, 0, -0.27))
    flank = bpy.context.object
    flank.scale = (0.75, 0.34, 0.27)
    activate(flank)
    bpy.ops.object.transform_apply(location=False, scale=True)
    e = fluid(flank, "EFFECTOR").effector_settings
    e.effector_type = "COLLISION"

t = time.time()
activate(box)
print("BAKE", bpy.ops.fluid.bake_all(), round(time.time() - t, 1), "s", d.domain_resolution[:])
for fr in range(1, frames + 1):
    scene.frame_set(fr)
    ob = box.evaluated_get(bpy.context.evaluated_depsgraph_get())
    if not ob.particle_systems:
        continue
    ps = ob.particle_systems[0].particles
    n = len(ps)
    p, v, s = np.zeros(n * 3, "f"), np.zeros(n * 3, "f"), np.zeros(n, "i")
    ps.foreach_get("location", p)
    ps.foreach_get("velocity", v)
    p, v = p.reshape(-1, 3), v.reshape(-1, 3)
    np.savez(out / f"p_{fr:04d}.npz", p=p, v=v)
    if fr % 10 == 0 or fr == frames:
        q = p[np.abs(p).max(1) > 0]
        print("FRAME", fr, n, "lo", p.min(0).round(2) if n else "", "hi", p.max(0).round(2) if n else "", "speed", np.linalg.norm(v, axis=1).mean().round(2) if n else "")
print("DONE", round(time.time() - t, 1))
