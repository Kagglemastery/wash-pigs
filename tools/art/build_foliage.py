"""Turn the Poly Haven plants into one FBX per plant plus colour textures with the leaf shape in alpha.

blender -b --factory-startup -P tools/art/build_foliage.py
"""
import pathlib
import bpy
import numpy as np

SRC = pathlib.Path(__file__).resolve().parents[2] / "SourceArt"
OUT = SRC / "export" / "foliage"
OUT.mkdir(parents=True, exist_ok=True)


def pixels(path):
    im = bpy.data.images.load(str(path))
    im.colorspace_settings.name = "Non-Color"
    a = np.empty(im.size[0] * im.size[1] * 4, "f")
    im.pixels.foreach_get(a)
    return a.reshape(im.size[1], im.size[0], 4)


def grass_patch(obs, name, size=1.0, count=420):
    """Single tufts are tiny, so scatter many into one patch."""
    rng = np.random.default_rng(3)
    tall = [o for o in obs if "medium" in o.name or "seedling" in o.name or "single" in o.name]
    new = []
    for _ in range(count):
        o = tall[rng.integers(len(tall))].copy()
        o.data = o.data.copy()
        o.location = (*rng.uniform(-size / 2, size / 2, 2), 0)
        o.rotation_euler = (rng.normal(0, 0.2), rng.normal(0, 0.2), rng.uniform(0, 6.28))
        o.scale = (rng.uniform(1.3, 3.0),) * 3
        bpy.context.scene.collection.objects.link(o)
        new.append(o)
    bpy.ops.object.select_all(action="DESELECT")
    for o in new:
        o.select_set(True)
    bpy.context.view_layer.objects.active = new[0]
    bpy.ops.object.join()
    new[0].name = name
    for o in obs:
        bpy.data.objects.remove(o)


for folder in sorted((SRC / "foliage").iterdir()):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(folder / f"{folder.name}.gltf"))
    if folder.name.startswith("grass"):
        grass_patch([o for o in bpy.data.objects if o.type == "MESH"], "GrassPatch")
    for ob in [o for o in bpy.data.objects if o.type == "MESH"]:
        bpy.ops.object.select_all(action="DESELECT")
        ob.select_set(True)
        bpy.context.view_layer.objects.active = ob
        ob.parent = None
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
        if folder.name != "grass_bermuda_01":
            ob.location = (0, 0, 0)
        ob.name = "SM_" + ob.name.removesuffix("_LOD0")
        bpy.ops.export_scene.fbx(filepath=str(OUT / f"{ob.name}.fbx"), use_selection=True, object_types={"MESH"}, apply_scale_options="FBX_SCALE_UNITS",
                                 mesh_smooth_type="FACE", path_mode="STRIP")
        print("PLANT", ob.name, len(ob.data.polygons), [round(v, 2) for v in ob.dimensions], [m.name for m in ob.data.materials])
    for diff in (folder / "textures").glob("*_diff_2k.jpg"):
        name = diff.name.removesuffix("_diff_2k.jpg")
        a = pixels(diff)
        if name == folder.name or name.endswith("leaves"):
            a[..., 3] = pixels(folder / "alpha.png")[..., 0]
        im = bpy.data.images.new(name, a.shape[1], a.shape[0], alpha=True)
        im.colorspace_settings.name = "Non-Color"
        im.alpha_mode = "CHANNEL_PACKED"
        im.pixels.foreach_set(a.ravel())
        im.filepath_raw, im.file_format = str(OUT / f"T_{name}_BC.png"), "PNG"
        im.save()
