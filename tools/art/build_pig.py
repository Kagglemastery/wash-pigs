"""Shape, rig and animate the pig. Run bake_pig.py first for its textures.

blender -b --factory-startup -P tools/art/build_pig.py -- [--save pig.blend] [--export dir]
"""
import argparse, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import bpy
import numpy as np
from mathutils import Matrix
import pig_shape as P
import rig_pig as R


def make():
    ob = P.load()
    ear = P.reshape(ob)
    P.finalize(ob)
    ob.data.materials.append(bpy.data.materials.new("M_Pig"))
    rig = R.build(ob, ear)
    return ob, rig, R.animate(rig)


def to_centimeters(ob, rig, acts):
    """Unreal wants bones in centimeters with no scale on the root, or its collision and physics tools break."""
    big = Matrix.Scale(100, 4)
    ob.data.transform(big)
    rig.data.transform(big)
    for act in acts:
        for bag in (b for layer in act.layers for strip in layer.strips for b in strip.channelbags):
            for c in bag.fcurves:
                if c.data_path.endswith("location"):
                    for k in c.keyframe_points:
                        k.co.y *= 100
                        k.handle_left.y *= 100
                        k.handle_right.y *= 100
    bpy.context.scene.unit_settings.scale_length = 0.01


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--save")
    a.add_argument("--export")
    o = a.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ob, rig, acts = make()
    print("BONES", len(rig.data.bones), "CLIPS", [(x.name, tuple(x.frame_range)) for x in acts])
    if o.save:
        bpy.ops.wm.save_as_mainfile(filepath=str(pathlib.Path(o.save).resolve()))
    if o.export:
        out = pathlib.Path(o.export).resolve()
        out.mkdir(parents=True, exist_ok=True)
        common = dict(use_selection=True, apply_scale_options="FBX_SCALE_NONE", add_leaf_bones=False, use_armature_deform_only=False,
                      mesh_smooth_type="FACE", path_mode="STRIP", armature_nodetype="NULL")

        to_centimeters(ob, rig, acts)

        def select(*obs):
            bpy.ops.object.select_all(action="DESELECT")
            for x in obs:
                x.select_set(True)
            bpy.context.view_layer.objects.active = rig

        rig.animation_data.action = None
        rig.data.pose_position = "REST"
        select(ob, rig)
        bpy.ops.export_scene.fbx(filepath=str(out / "SK_Pig.fbx"), object_types={"MESH", "ARMATURE"}, bake_anim=False, use_tspace=True, **common)
        rig.data.pose_position = "POSE"
        select(rig)
        for x in acts:
            rig.animation_data.action = x
            s = bpy.context.scene
            s.frame_start, s.frame_end = (int(v) for v in x.frame_range)
            bpy.ops.export_scene.fbx(filepath=str(out / f"{x.name}.fbx"), object_types={"ARMATURE"}, bake_anim=True, bake_anim_use_all_actions=False,
                                     bake_anim_use_nla_strips=False, bake_anim_simplify_factor=0.0, **common)


if __name__ == "__main__":
    main()
