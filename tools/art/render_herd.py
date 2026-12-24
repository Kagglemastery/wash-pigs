"""Look-development shot: pigs in the pen from the footage's viewpoint. Needs pig.blend and the baked textures.

blender -b --factory-startup -P tools/art/render_herd.py -- out.png [samples] [sky angle] [exposure]
"""
import math, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import bpy
import build_pen as pen
from pig_material import pig_material

# clip, frame, x, y, heading (0 faces the player, 90 faces right), size, wash, patchiness
HERD = [
    ("Sniff", 70, 4.85, 3.05, -72, 1.08, 0.55, 0.5), ("Walk", 6, 2.95, 4.2, 128, 1.0, 1.05, 0.0), ("Idle", 40, 3.95, 5.3, 105, 1.02, 0.72, 0.5),
    ("Walk", 20, 4.95, 5.5, 38, 1.0, 1.0, 0.1), ("Idle", 90, 3.1, 6.7, 60, 0.97, 1.0, 0.1), ("Idle", 10, 4.3, 7.5, -105, 1.0, 0.85, 0.3),
    ("Sniff", 60, 3.4, 7.9, 75, 0.98, 0.9, 0.3), ("Idle", 130, 5.2, 7.7, 100, 1.0, 0.8, 0.3), ("Walk", 12, 0.75, 6.6, 12, 1.0, 0.25, 0.3),
    ("Idle", 60, 0.45, 4.6, 150, 1.03, 0.05, 0.1), ("Idle", 0, 2.45, 2.1, 178, 1.05, 1.1, 0.0),
    ("Idle", 20, 7.6, 7.2, 80, 1.0, 0.7, 0.4), ("Walk", 3, 8.4, 6.3, 95, 1.0, 0.8, 0.3), ("Idle", 100, 9.4, 7.6, -80, 1.0, 0.6, 0.4), ("Idle", 150, 7.5, 5.3, 170, 1.0, 0.8, 0.3),
]


def main():
    args = sys.argv[sys.argv.index("--") + 1:]
    out, samples, sky, exposure = args + ["96", "220", "1.8"][len(args) - 1:]
    bpy.ops.wm.open_mainfile(filepath=str(pen.ROOT / "SourceArt/pig/pig.blend"))
    s = bpy.context.scene
    ob, rig = bpy.data.objects["SK_Pig"], bpy.data.objects["Armature"]
    herd = []
    for i, (clip, frame, x, y, heading, size, wash, patch) in enumerate(HERD):
        act = bpy.data.actions[f"A_Pig_{clip}"]
        rig.animation_data.action = act
        rig.animation_data.action_slot = act.slots[0]
        s.frame_set(frame)
        me = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
        me.materials.clear()
        me.materials.append(pig_material(f"M_Pig_{i}", wash, 1.0, patch, i * 1.7))
        p = bpy.data.objects.new(f"Pig_{i:02d}", me)
        p.location, p.rotation_euler, p.scale = (x, y, 0.004), (0, 0, math.radians(heading)), (size * 1.13,) * 3  # market weight, about 1.55 m long
        herd.append(p)
    for o in (ob, rig):
        bpy.data.objects.remove(o)
    for p in herd:
        s.collection.objects.link(p)
    pen.build()
    pen.light(s, rot=float(sky))
    pen.camera(s)
    pen.render(s, out, int(samples), float(exposure))


main()
