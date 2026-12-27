"""Shape, rig and animate the pig. Run bake_pig.py first for its textures.

blender -b --factory-startup -P tools/art/build_pig.py -- [--save pig.blend] [--export dir]
"""
import argparse, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import barycentric_transform
import pig_shape as P
import rig_pig as R


def make():
    ob = P.load()
    ear = P.reshape(ob)
    P.sculpt(ob)
    P.finalize(ob)
    ob.data.materials.append(bpy.data.materials.new("M_Pig"))
    rig = R.build(ob, ear)
    acts = R.animate(rig)
    eyes(ob)
    return ob, rig, acts


def eyes(ob, centre=(0.0428, -0.6625, 0.4778), radius=0.0138, painted=(0.0415, -0.669, 0.481)):
    """Eyeballs behind the sculpted lids. They take their colour from the eye that bake_pig.py paints on the socket."""
    me = ob.data
    me.calc_loop_triangles()
    co = [v.co.copy() for v in me.vertices]
    tris = [tuple(t.vertices) for t in me.loop_triangles]
    loops = [tuple(t.loops) for t in me.loop_triangles]
    uv = [d.uv.copy() for d in me.uv_layers[0].data]
    tree = BVHTree.FromPolygons(co, tris)
    balls = []
    for s in (1, -1):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=12, radius=radius, location=(centre[0] * s, centre[1], centre[2]))
        ball = bpy.context.object
        bpy.ops.object.transform_apply(location=True, rotation=False, scale=False)
        bpy.ops.object.shade_smooth()
        aim = Vector((painted[0] * s, painted[1], painted[2]))
        place = []
        for v in ball.data.vertices:
            d = (v.co - Vector((centre[0] * s, centre[1], centre[2]))) * 0.5
            hit, _, i, _ = tree.find_nearest(aim + Vector((0, d.y, d.z)))
            a, b, c = (co[k] for k in tris[i])
            u = [uv[k].to_3d() for k in loops[i]]
            place.append(barycentric_transform(hit, a, b, c, *u).to_2d())
        spread = max((x - place[0]).length for x in place)
        if spread > 0.03:
            raise RuntimeError(f"eye crosses a UV seam: {spread:.3f}")
        layer = ball.data.uv_layers[0]
        layer.name = me.uv_layers[0].name
        for l in ball.data.loops:
            layer.data[l.index].uv = place[l.vertex_index]
        ball.data.materials.append(me.materials[0])
        ball.vertex_groups.new(name="head").add(range(len(ball.data.vertices)), 1.0, "REPLACE")
        balls.append(ball)
    bpy.ops.object.select_all(action="DESELECT")
    for o in (*balls, ob):
        o.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.join()


def shapes(ob):
    """The other body shapes: the same skin and weights, moved."""
    out = [ob]
    for k in (1, 2):
        o = ob.copy()
        o.data = ob.data.copy()
        o.name = o.data.name = f"SK_Pig_{k}"
        bpy.context.scene.collection.objects.link(o)
        P.variant(o, k)
        out.append(o)
    return out


def bristles(ob, count=36000, seed=3):
    """Short coarse hair as single tapered triangles. Each one takes the UV and bone weights of its root, so it is
    muddy or clean exactly where the skin is. UV1 is (0.1 to 1 random shade, 0 root to 1 tip); the skin itself has UV1 at 0."""
    rng = np.random.default_rng(seed)
    me = ob.data
    me.calc_loop_triangles()
    co = np.array([v.co for v in me.vertices])
    vn = np.array([v.normal for v in me.vertices])
    uv = np.array([d.uv for d in me.uv_layers[0].data])
    tv = np.array([t.vertices for t in me.loop_triangles])
    tl = np.array([t.loops for t in me.loop_triangles])
    a, b, c = (co[tv[:, i]] for i in range(3))
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1)
    mid = (a + b + c) / 3
    lo, hi = co.min(0), co.max(0)
    # None on the hooves, few on the snout and ears.
    up = (mid[:, 2] - lo[2]) / (hi[2] - lo[2])
    along = (mid[:, 1] - lo[1]) / (hi[1] - lo[1])  # 0 at the snout, which faces -Y
    area *= np.where(up < 0.10, 0.0, np.clip((up - 0.05) * 4, 0.25, 1)) * np.where(along < 0.10, 0.1, 1)
    # None on the leaves of the ears either: single hairs there read as a saw-toothed rim.
    ears = {g.index for g in ob.vertex_groups if g.name.startswith("ear")}
    leaf = np.array([min(1.0, sum(g.weight for g in v.groups if g.group in ears)) for v in me.vertices])
    area *= np.clip(1 - 2.5 * leaf[tv].mean(1), 0, 1)
    pick = rng.choice(len(tv), count, p=area / area.sum())
    u, v = rng.random((2, count))
    u, v = np.where(u + v > 1, 1 - u, u), np.where(u + v > 1, 1 - v, v)
    w = np.stack([1 - u - v, u, v], 1)
    root = np.einsum("ij,ijk->ik", w, co[tv[pick]])
    n = np.einsum("ij,ijk->ik", w, vn[tv[pick]])
    n /= np.linalg.norm(n, axis=1)[:, None]
    ruv = np.einsum("ij,ijk->ik", w, uv[tl[pick]])
    # Wet hair lies back and down and gathers into clumps that share a direction.
    cell = np.floor(root / 0.022).astype(int)
    key = (cell[:, 0] * 73856093 ^ cell[:, 1] * 19349663 ^ cell[:, 2] * 83492791) % 4096
    clump = rng.normal(0, 1, (4096, 3))[key]
    d = np.array([0, 1.0, -0.45]) + clump * 0.13 + rng.normal(0, 0.09, (count, 3))
    d -= n * np.einsum("ij,ij->i", d, n)[:, None]
    d /= np.linalg.norm(d, axis=1)[:, None] + 1e-9
    side = np.cross(n, d)
    length = rng.uniform(0.011, 0.023, count)[:, None]
    width = rng.uniform(0.0010, 0.0019, count)[:, None]
    tip = root + d * length + n * length * rng.uniform(0.03, 0.13, count)[:, None]
    base = root - n * 0.0006
    tri = np.stack([base - side * width, base + side * width, tip], 1)
    flip = np.einsum("ij,ij->i", np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), n) < 0
    tri[flip] = tri[flip][:, [1, 0, 2]]
    hm = bpy.data.meshes.new("Bristles")
    hm.from_pydata(tri.reshape(-1, 3).tolist(), [], np.arange(count * 3).reshape(-1, 3).tolist())
    hm.uv_layers.new(name=me.uv_layers[0].name).data.foreach_set("uv", np.repeat(ruv, 3, 0).ravel())
    shade = rng.uniform(0.1, 1.0, count)
    two = np.zeros((count, 3, 2))
    two[:, :, 0], two[:, 2, 1] = shade[:, None], 1
    hm.uv_layers.new(name="Hair").data.foreach_set("uv", two.ravel())
    if len(me.uv_layers) < 2:
        me.uv_layers.new(name="Hair", do_init=False)
        me.uv_layers["Hair"].data.foreach_set("uv", np.zeros(len(me.loops) * 2))
    hm.polygons.foreach_set("use_smooth", np.ones(count, bool))
    hm.normals_split_custom_set_from_vertices(np.repeat(n, 3, 0).tolist())
    hair = bpy.data.objects.new("Bristles", hm)
    bpy.context.scene.collection.objects.link(hair)
    hm.materials.append(ob.data.materials[0])
    near = tv[pick, w.argmax(1)]
    groups = [[(ob.vertex_groups[g.group].name, g.weight) for g in vert.groups] for vert in me.vertices]
    members = {}
    for i, r in enumerate(near):
        for name, weight in groups[r]:
            members.setdefault((name, round(weight, 2)), []).extend((3 * i, 3 * i + 1, 3 * i + 2))
    for g in ob.vertex_groups:
        hair.vertex_groups.new(name=g.name)
    for (name, weight), ids in members.items():
        if weight > 0:
            hair.vertex_groups[name].add(ids, weight, "REPLACE")
    bpy.ops.object.select_all(action="DESELECT")
    hair.select_set(True)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.join()
    print("BRISTLES", count, "TRIS", len(ob.data.polygons), "UV", [x.name for x in ob.data.uv_layers])


def to_centimeters(obs, rig, acts):
    """Unreal wants bones in centimeters with no scale on the root, or its collision and physics tools break."""
    big = Matrix.Scale(100, 4)
    for ob in obs:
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
    P.fatten(ob)
    herd = shapes(ob)
    if o.save:
        bpy.ops.wm.save_as_mainfile(filepath=str(pathlib.Path(o.save).resolve()))
    if o.export:
        for x in herd:
            bristles(x)
        out = pathlib.Path(o.export).resolve()
        out.mkdir(parents=True, exist_ok=True)
        common = dict(use_selection=True, apply_scale_options="FBX_SCALE_NONE", add_leaf_bones=False, use_armature_deform_only=False,
                      mesh_smooth_type="FACE", path_mode="STRIP", armature_nodetype="NULL")

        to_centimeters(herd, rig, acts)

        def select(*obs):
            bpy.ops.object.select_all(action="DESELECT")
            for x in obs:
                x.select_set(True)
            bpy.context.view_layer.objects.active = rig

        rig.animation_data.action = None
        rig.data.pose_position = "REST"
        for x in herd:
            select(x, rig)
            bpy.ops.export_scene.fbx(filepath=str(out / f"{x.name}.fbx"), object_types={"MESH", "ARMATURE"}, bake_anim=False, use_tspace=True, **common)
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
