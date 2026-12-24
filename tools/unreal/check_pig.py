"""Print the pig's rest pose, clips and collision bodies, to check an import."""
import unreal

LIB = unreal.EditorAssetLibrary
APL = unreal.AnimationLibrary
sk = LIB.load_asset("/Game/Pig/SK_Pig")
print("LOD0 materials", len(sk.materials), "physics", sk.physics_asset.get_name() if sk.physics_asset else None)
for clip in ("Idle", "Walk", "Shake", "Sniff"):
    a = LIB.load_asset(f"/Game/Pig/A_Pig_{clip}")
    for bone in ("root", "pelvis", "spine_01", "head", "hindhoof_l"):
        t = APL.get_bone_pose_for_time(a, bone, 0.5, False)
        print(clip, bone, [round(v, 2) for v in t.translation.to_tuple()], [round(v, 1) for v in t.rotation.euler().to_tuple()], [round(v, 2) for v in t.scale3d.to_tuple()])
