"""Import SourceArt into /Game. Run with: python tools/unreal/ue.py script import_assets.py [filter]"""
import pathlib
import sys
import unreal

SRC = pathlib.Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())) / "SourceArt"
FILTER = sys.argv[1] if len(sys.argv) > 1 else ""
TOOLS = unreal.AssetToolsHelpers.get_asset_tools()
LIB = unreal.EditorAssetLibrary
CS = unreal.TextureCompressionSettings


def task(path, folder, name=None, options=None):
    t = unreal.AssetImportTask()
    t.filename, t.destination_path, t.destination_name = str(path), folder, name or path.stem
    t.automated, t.replace_existing, t.save = True, True, True
    if options:
        t.options = options
    return t


def run(tasks):
    tasks = [t for t in tasks if FILTER in t.filename]
    if tasks:
        TOOLS.import_asset_tasks(tasks)
    for t in tasks:
        print("IMPORT", t.destination_name, list(t.get_editor_property("imported_object_paths")) or "FAILED")
    return tasks


def textures():
    maps = {".png": sorted((SRC / "textures").glob("*.png")), ".jpg": sorted((SRC / "textures").glob("*.jpg")), ".hdr": sorted((SRC / "textures").glob("*.hdr"))}
    jobs = []
    for p in maps[".png"]:
        jobs.append((p, p.stem))
    for p in maps[".jpg"]:
        if "Displacement" not in p.stem:
            jobs.append((p, "T_" + p.stem))
    for p in maps[".hdr"]:
        jobs.append((p, "HDR_" + p.stem))
    for p in sorted((SRC / "foliage").glob("*/textures/*_nor_gl_2k.jpg")):
        jobs.append((p, "T_" + p.stem.removesuffix("_nor_gl_2k") + "_N"))
    for p in sorted((SRC / "export/foliage").glob("*.png")):
        jobs.append((p, p.stem))
    run([task(p, "/Game/Textures", n) for p, n in jobs])
    for p, n in jobs:
        tex = LIB.load_asset(f"/Game/Textures/{n}")
        if not tex or FILTER not in str(p) or not isinstance(tex, unreal.Texture2D):
            continue
        srgb, kind = n.endswith(("_BC", "_Diffuse")), CS.TC_MASKS
        if srgb:
            kind = CS.TC_DEFAULT
        elif n.endswith(("_N", "CoatN")) or "nor_gl" in n:
            kind = CS.TC_NORMALMAP
            tex.set_editor_property("flip_green_channel", "nor_gl" in p.stem)
        elif n == "T_Pig_Pos":
            kind = CS.TC_HDR
            tex.set_editor_property("mip_gen_settings", unreal.TextureMipGenSettings.TMGS_NO_MIPMAPS)
        elif n == "T_Pig_Coat":
            kind = CS.TC_BC7
        elif n == "T_Spray" or n.startswith("T_Film"):
            kind = CS.TC_MASKS
        tex.set_editor_property("compression_settings", kind)
        tex.set_editor_property("srgb", srgb)
        if not LIB.save_loaded_asset(tex, False):
            raise RuntimeError(f"{n} was not saved. Is another Unreal still running?")


def static_meshes():
    def options():
        o = unreal.FbxImportUI()
        o.import_mesh, o.import_as_skeletal, o.import_materials, o.import_textures = True, False, False, False
        o.mesh_type_to_import = unreal.FBXImportType.FBXIT_STATIC_MESH
        o.automated_import_should_detect_type = False
        d = o.static_mesh_import_data
        d.combine_meshes, d.auto_generate_collision, d.generate_lightmap_u_vs, d.build_nanite = True, False, False, True
        d.vertex_color_import_option = unreal.VertexColorImportOption.REPLACE
        d.normal_import_method = unreal.FBXNormalImportMethod.FBXNIM_IMPORT_NORMALS
        return o

    pen, plants = sorted((SRC / "export").glob("SM_*.fbx")), sorted((SRC / "export/foliage").glob("SM_*.fbx"))
    run([task(p, "/Game/Pen", options=options()) for p in pen] + [task(p, "/Game/Plants", options=options()) for p in plants])
    for folder, files in (("/Game/Pen", pen), ("/Game/Plants", plants)):
        for p in files:
            m = LIB.load_asset(f"{folder}/{p.stem}")
            if not m or FILTER not in str(p):
                continue
            body = m.get_editor_property("body_setup")
            if body:
                body.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
            n = m.get_editor_property("nanite_settings")
            n.enabled = p.stem != "SM_HoseNozzle"
            n.fallback_percent_triangles = 1.0 if m.get_num_triangles(0) < 40000 else 0.25
            m.set_editor_property("nanite_settings", n)
            LIB.save_loaded_asset(m)
            b = m.get_bounding_box()
            print("MESH", p.stem, m.get_num_triangles(0), [round(v) for v in (*b.min.to_tuple(), *b.max.to_tuple())])


def pig():
    o = unreal.FbxImportUI()
    o.import_mesh, o.import_as_skeletal, o.import_materials, o.import_textures, o.import_animations = True, True, False, False, False
    o.mesh_type_to_import = unreal.FBXImportType.FBXIT_SKELETAL_MESH
    o.automated_import_should_detect_type = False
    o.create_physics_asset = True
    o.skeletal_mesh_import_data.normal_import_method = unreal.FBXNormalImportMethod.FBXNIM_IMPORT_NORMALS
    for name in ("SK_Pig_2", "SK_Pig_1", "SK_Pig"):  # the body shapes share one skeleton
        if LIB.does_asset_exist("/Game/Pig/SK_Pig"):
            o.skeleton = LIB.load_asset("/Game/Pig/SK_Pig").skeleton
        run([task(SRC / f"export/{name}.fbx", "/Game/Pig", options=o)])
        sk = LIB.load_asset(f"/Game/Pig/{name}")
        if not sk.physics_asset:
            unreal.get_editor_subsystem(unreal.SkeletalMeshEditorSubsystem).create_physics_asset(sk)
        LIB.save_loaded_asset(sk)
        if sk.physics_asset:
            print("BODIES", unreal.PigBodies.build_bodies(sk))
            LIB.save_loaded_asset(sk.physics_asset)
        b = sk.get_bounds()
        print("PIG", name, b.origin, b.box_extent, sk.skeleton, sk.physics_asset)
    jobs = []
    for p in sorted((SRC / "export").glob("A_*.fbx")):
        a = unreal.FbxImportUI()
        a.import_mesh, a.import_animations, a.import_as_skeletal, a.import_materials = False, True, True, False
        a.mesh_type_to_import = unreal.FBXImportType.FBXIT_ANIMATION
        a.automated_import_should_detect_type = False
        a.skeleton = sk.skeleton
        jobs.append(task(p, "/Game/Pig", options=a))
    run(jobs)
    for p in sorted((SRC / "export").glob("A_*.fbx")):
        s = LIB.load_asset(f"/Game/Pig/{p.stem}")
        print("CLIP", p.stem, s and s.sequence_length)


if __name__ == "__main__":
    if FILTER != "pigonly":
        textures()
        static_meshes()
    else:
        FILTER = "Pig"
    if not FILTER or "Pig" in FILTER:
        pig()
