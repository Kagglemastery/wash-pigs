"""Hose end from the footage: cream PVC hose pushed over a grey pipe coupler, held by a steel band clamp.

blender -b --factory-startup -P tools/art/build_hose.py -- [--render out.png] [--export dir]
Water leaves along +X from the socket at the origin. Units are meters.
"""
import argparse, math, pathlib, sys
import bpy, bmesh
from mathutils import Vector, noise

SEG = 96


def lathe(name, profile, mat, wobble=0.0, bend=0.0):
    """Revolve (x, radius) pairs around X. `bend` droops the hose towards -X."""
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    rings = []
    for x, r in profile:
        ring = []
        for s in range(SEG):
            a = 2 * math.pi * s / SEG
            d = Vector((0, math.cos(a), math.sin(a)))
            rr = r * (1 + wobble * noise.fractal(Vector((x * 25, d.y * 1.5, d.z * 1.5)), 1, 2, 3))
            ring.append(bm.verts.new(Vector((x, 0, -bend * x * x)) + d * rr))
        rings.append(ring)
    run = 0.0
    for (p0, a), (p1, b) in zip(zip(profile, rings), zip(profile[1:], rings[1:])):
        step = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        for s in range(SEG):
            t = (s + 1) % SEG
            f = bm.faces.new((a[s], a[t], b[t], b[s]))
            f.smooth = True
            for lp, w in zip(f.loops, ((s, run), (s + 1, run), (s + 1, run + step), (s, run + step))):
                lp[uv].uv = (w[0] / SEG, w[1] / 0.12)
        run += step
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    # The shells are open at one end, so make sure the first ring faces outwards.
    bm.faces.ensure_lookup_table()
    f = bm.faces[0]
    f.normal_update()
    c = f.calc_center_median()
    if f.normal.dot(Vector((0, c.y, c.z + bend * c.x * c.x))) < 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    ob.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def material(name, light, dirt, rough, metal=0.0, sss=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    t = m.node_tree
    b = next(n for n in t.nodes if n.type == "BSDF_PRINCIPLED")
    co, n1, n2 = (t.nodes.new(k) for k in ("ShaderNodeTexCoord", "ShaderNodeTexNoise", "ShaderNodeTexNoise"))
    n1.inputs["Scale"].default_value, n1.inputs["Detail"].default_value = 38, 7
    n2.inputs["Scale"].default_value, n2.inputs["Detail"].default_value = 420, 3
    ramp, mix, bump = (t.nodes.new(k) for k in ("ShaderNodeMapRange", "ShaderNodeMix", "ShaderNodeBump"))
    ramp.inputs[1].default_value, ramp.inputs[2].default_value = 0.47, 0.72
    mix.data_type = "RGBA"
    s = [i for i in mix.inputs if i.enabled]
    s[1].default_value, s[2].default_value = (*light, 1), (*dirt, 1)
    bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = 0.35, 0.0004
    for n in (n1, n2):
        t.links.new(co.outputs["Object"], n.inputs["Vector"])
    t.links.new(n1.outputs[0], ramp.inputs[0])
    t.links.new(ramp.outputs[0], s[0])
    t.links.new(next(o for o in mix.outputs if o.enabled), b.inputs["Base Color"])
    t.links.new(n2.outputs[0], bump.inputs["Height"])
    t.links.new(bump.outputs[0], b.inputs["Normal"])
    b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value = rough, metal
    b.inputs["Subsurface Weight"].default_value, b.inputs["Subsurface Scale"].default_value = sss, 0.004
    return m


def build():
    pvc = material("M_HosePVC", (0.62, 0.52, 0.40), (0.24, 0.17, 0.10), 0.38, sss=0.25)
    grey = material("M_PipeGrey", (0.20, 0.23, 0.26), (0.09, 0.08, 0.07), 0.34)
    steel = material("M_ClampSteel", (0.55, 0.55, 0.54), (0.22, 0.13, 0.08), 0.32, 0.95)
    hose = [(-0.60 + 0.010 * i, 0.0205) for i in range(55)] + [(-0.052, 0.0212), (-0.046, 0.0222), (-0.012, 0.0224),
            (-0.0095, 0.0221), (-0.0085, 0.0212), (-0.0085, 0.0178)]
    pipe = [(-0.05, 0.0178), (-0.002, 0.0178), (0.030, 0.0178), (0.0318, 0.0174), (0.0325, 0.0166), (0.0325, 0.0150),
            (0.0315, 0.0143), (0.0, 0.0140), (-0.05, 0.0138)]
    band = [(-0.036, 0.0222), (-0.036, 0.0231), (-0.0355, 0.0234), (-0.0245, 0.0234), (-0.024, 0.0231), (-0.024, 0.0222)]
    parts = [lathe("Hose", hose, pvc, 0.018, 0.22), lathe("Pipe", pipe, grey, 0.006), lathe("Band", band, steel, 0.004)]
    # Worm-drive housing and slotted screw on the clamp.
    for name, size, loc, cyl in (("Housing", (0.013, 0.016, 0.008), (-0.030, 0, 0.0265), False), ("Screw", (0.0042, 0, 0.024), (-0.030, 0.004, 0.0285), True)):
        bm = bmesh.new()
        if cyl:
            bmesh.ops.create_cone(bm, cap_ends=True, segments=24, radius1=size[0], radius2=size[0], depth=size[2])
            bmesh.ops.rotate(bm, verts=bm.verts, matrix=__import__("mathutils").Matrix.Rotation(math.pi / 2, 3, "X"))
        else:
            bmesh.ops.create_cube(bm, size=1)
            bmesh.ops.scale(bm, verts=bm.verts, vec=size)
        bmesh.ops.bevel(bm, geom=[e for e in bm.edges if e.calc_face_angle(0) > 0.7], offset=0.0009, segments=3, profile=0.5, affect="EDGES")
        bmesh.ops.translate(bm, verts=bm.verts, vec=loc)
        bm.loops.layers.uv.new("UVMap")
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        ob = bpy.data.objects.new(name, me)
        ob.data.materials.append(steel)
        bpy.context.scene.collection.objects.link(ob)
        parts.append(ob)
    bpy.ops.object.select_all(action="DESELECT")
    for p in parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.join()
    parts[0].name = parts[0].data.name = "SM_HoseNozzle"
    return parts[0]


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--render")
    a.add_argument("--export")
    o = a.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ob = build()
    s = bpy.context.scene
    print("TRIS", sum(len(p.vertices) - 2 for p in ob.data.polygons), "DIM", tuple(round(d, 3) for d in ob.dimensions))
    if o.export:
        out = pathlib.Path(o.export).resolve()
        out.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.fbx(filepath=str(out / "SM_HoseNozzle.fbx"), use_selection=True, object_types={"MESH"},
                                 apply_scale_options="FBX_SCALE_UNITS", mesh_smooth_type="FACE", path_mode="STRIP")
    if o.render:
        w = bpy.data.worlds.new("W")
        s.world = w
        w.use_nodes = True
        e = w.node_tree.nodes.new("ShaderNodeTexEnvironment")
        e.image = bpy.data.images.load(str(pathlib.Path(__file__).resolve().parents[2] / "SourceArt/textures/hausdorf_meadow.hdr"))
        bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND")
        w.node_tree.links.new(e.outputs[0], bg.inputs[0])
        cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
        cam.data.lens = 60
        cam.location = (-0.02, -0.30, 0.13)
        cam.rotation_euler = (Vector((-0.05, 0, 0.0)) - cam.location).to_track_quat("-Z", "Y").to_euler()
        s.collection.objects.link(cam)
        s.camera = cam
        s.render.engine, s.cycles.samples, s.cycles.device = "CYCLES", 64, "GPU"
        p = bpy.context.preferences.addons["cycles"].preferences
        p.compute_device_type = "OPTIX"
        p.get_devices()
        for d in p.devices:
            d.use = d.type == "OPTIX"
        s.render.resolution_x, s.render.resolution_y, s.render.filepath = 960, 540, str(pathlib.Path(o.render).resolve())
        s.view_settings.view_transform = "AgX"
        bpy.ops.render.render(write_still=True)


main()
