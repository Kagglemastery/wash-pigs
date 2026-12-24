"""Build the playable level /Game/Maps/Pen. Run with: python tools/unreal/ue.py script level.py after import_assets.py and materials.py."""
import math
import random
import unreal

LIB = unreal.EditorAssetLibrary
ACTORS = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
V, R = unreal.Vector, unreal.Rotator
MAP = "/Game/Maps/Pen"
SKY = 3400.0  # cd/m2 per unit of the sky picture: an overcast noon, about 15,000 lux on open ground. M_Sky uses the same
rng = random.Random(5)
mat = lambda n: LIB.load_asset(f"/Game/Materials/{n}")

# x, y (cm in the pen, y counts away from the player), heading (0 looks along the pen, 90 right), size, start wash, patchiness, tint
HERD = [
    (150, 205, 100, 1.12, 0.05, 0.35, 0.4), (330, 190, 165, 1.16, 0.95, 0.30, 0.9), (470, 270, -20, 1.10, 0.30, 0.55, -0.2),
    (255, 330, 60, 1.14, 0.85, 0.40, -0.5), (400, 400, 125, 1.13, 0.10, 0.30, 0.3), (120, 395, 165, 1.08, 0.00, 0.20, 0.2),
    (520, 470, 205, 1.15, 0.55, 0.60, -0.4), (265, 505, 150, 1.09, 0.02, 0.25, 0.5), (365, 545, 190, 1.12, 0.75, 0.50, -0.6),
    (110, 590, 130, 1.10, 0.10, 0.30, 0.1), (510, 625, 160, 1.07, 0.00, 0.25, 0.4), (300, 690, 215, 1.12, 0.35, 0.60, -0.1),
    (400, 735, 170, 1.10, 0.05, 0.30, 0.3), (165, 760, 35, 1.11, 0.65, 0.50, -0.3), (530, 780, 240, 1.08, 0.10, 0.30, 0.2),
    (60, 290, 70, 1.09, 0.02, 0.25, 0.2), (545, 350, 195, 1.11, 0.80, 0.40, -0.2), (250, 835, 95, 1.10, 0.03, 0.25, 0.4), (60, 690, 175, 1.12, 0.45, 0.50, 0.1),
]
NEXT = [(760, 700, 80, 0.6), (850, 610, 95, 0.4), (960, 760, -80, 0.2), (730, 500, 170, 0.7), (1080, 640, 40, 0.5), (900, 420, 110, 0.3), (1120, 820, -20, 0.6),
        (200, 1110, 85, 0.3), (430, 1190, 100, 0.5), (820, 1080, -70, 0.2), (1040, 1180, 60, 0.6)]
MATERIALS = {"SM_Pen_Floor": "M_Floor", "SM_Pen_Wall": "M_Wall", "SM_Column": "M_Column", "SM_Rail": "M_Iron", "SM_Roof": "M_Roof", "SM_Tarp": "M_Tarp"}


def spawn(cls, loc=(0, 0, 0), rot=(0, 0, 0), label=None, folder=None):
    a = ACTORS.spawn_actor_from_class(cls, V(*loc), R(pitch=rot[0], yaw=rot[1], roll=rot[2]))
    if label:
        a.set_actor_label(label)
    if folder:
        a.set_folder_path(folder)
    return a


def mesh(path, material, folder, loc=(0, 0, 0), yaw=0.0, scale=1.0, label=None):
    a = spawn(unreal.StaticMeshActor, loc, (0, yaw, 0), label or path.split("/")[-1], folder)
    c = a.static_mesh_component
    c.set_static_mesh(LIB.load_asset(path))
    for i in range(c.get_num_materials()):
        c.set_material(i, mat(material))
    a.set_actor_scale3d(V(scale, scale, scale))
    return a


def pen():
    paths = [p.split(".")[0] for p in LIB.list_assets("/Game/Pen", recursive=False)]
    for p in paths:
        name = p.split("/")[-1]
        m = next((v for k, v in MATERIALS.items() if name.startswith(k)), None)
        if m and name != "SM_Pen_Floor":
            mesh(p, m, "Pen")
    # The shed goes on behind the player and over the next pens, so daylight comes in from the far and left sides only.
    for p in [p for p in paths if "SM_Roof" in p]:
        for k, at in enumerate(((0, 1795, 0), (1540, 0, 30), (1540, 1795, 30))):
            mesh(p, "M_Roof", "Pen", at, label=f"{p.split('/')[-1]}_{k + 1}")
    hose = LIB.load_asset("/Game/Pen/SM_HoseNozzle")
    for i, s in enumerate(hose.static_materials):
        slot = str(s.material_slot_name)
        hose.set_material(i, mat(next((n for n in ("M_HosePVC", "M_PipeGrey", "M_ClampSteel") if n[2:] in slot), "M_ClampSteel")))
    LIB.save_loaded_asset(hose)
    floor = spawn(unreal.Pen, label="Floor", folder="Pen")
    c = floor.get_component_by_class(unreal.StaticMeshComponent)
    c.set_static_mesh(LIB.load_asset("/Game/Pen/SM_Pen_Floor"))
    c.set_material(0, mat("M_Floor"))


def pigs():
    shapes = [LIB.load_asset(f"/Game/Pig/{n}") for n in ("SK_Pig", "SK_Pig_1", "SK_Pig_2")]

    def one(x, y, heading, size, wash, patch, tint, wanders, shape, label):
        a = spawn(unreal.Pig, (x, -y, 0), (0, heading - 90, 0), label, "Pigs")
        a.get_component_by_class(unreal.SkeletalMeshComponent).set_skinned_asset_and_update(shapes[shape])  # shows the pig in the editor
        for k, v in dict(size=size, start_wash=wash, patchiness=patch, tint=tint, wanders=wanders, shape=shape).items():
            a.set_editor_property(k, v)

    for i, h in enumerate(HERD):
        one(*h, True, i % 3, f"Pig_{i:02d}")
    for i, (x, y, h, w) in enumerate(NEXT):
        one(x, y, h, rng.uniform(1.05, 1.16), w, 0.4, rng.uniform(-0.5, 0.6), False, (i + 1) % 3, f"Neighbour_{i:02d}")


def instances(path, material, label, folder):
    """An actor with one instanced mesh component. Returns the component."""
    a = spawn(unreal.Actor, label=label, folder=folder)
    sub = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
    root = sub.k2_gather_subobject_data_for_instance(a)[0]
    p = unreal.AddNewSubobjectParams(parent_handle=root, new_class=unreal.HierarchicalInstancedStaticMeshComponent)
    h, _ = sub.add_new_subobject(p)
    c = unreal.SubobjectDataBlueprintFunctionLibrary.get_associated_object(unreal.SubobjectDataBlueprintFunctionLibrary.get_data(h))
    c.set_static_mesh(LIB.load_asset(path))
    c.set_material(0, mat(material))
    c.set_collision_profile_name("NoCollision")
    return c


def litter():
    """Straw and muck: thick along the walls and in the corners where the hose pushes it, sparse in the open."""
    dice = random.Random(21)
    for kind, material, counts, lo, hi in (("SM_Straw", "M_Straw", (5, 16, 44), 0.7, 1.1), ("SM_Clod", "M_Clod", (16, 60, 150), 0.5, 1.2)):
        for i, count in enumerate(counts):
            c = instances(f"/Game/Pen/{kind}_{i}", material, f"{kind}_{i}", "Pen")
            for _ in range(count):
                x, y = dice.uniform(12, 588), dice.uniform(12, 888)
                if dice.random() < 0.72:
                    d = min(26.0, 5 + dice.expovariate(1 / 8.0))
                    x, y = dice.choice(((d, y), (600 - d, y), (x, 900 - d), (x, d)))
                s = dice.uniform(lo, hi)
                c.add_instance(unreal.Transform(V(x, -y, 0.4), R(0, 0, dice.uniform(0, 360)), V(s, s, s * dice.uniform(0.7, 1.1))), True)


def outside():
    dome = mesh("/Engine/BasicShapes/Sphere", "M_Sky", "Outside", (300, -450, 0), scale=400, label="SkyDome")
    c = dome.static_mesh_component
    c.set_editor_property("cast_shadow", False)
    c.set_editor_property("visible_in_ray_tracing", False)
    c.set_editor_property("affect_distance_field_lighting", False)
    c.set_editor_property("affect_dynamic_indirect_lighting", False)
    c.set_collision_profile_name("NoCollision")
    ground = mesh("/Engine/BasicShapes/Plane", "M_Ground", "Outside", (600, -700, -14), scale=160, label="Ground")
    ground.static_mesh_component.set_collision_profile_name("NoCollision")

    # What stands behind the pens: a trampled bank, a bulk sack of feed, and scrub in clumps with gaps between them.
    mesh("/Game/Pen/SM_Bank", "M_Bank", "Outside", (500, -1640, -18), yaw=0, scale=1.0, label="Bank").static_mesh_component.set_collision_profile_name("NoCollision")
    mesh("/Game/Pen/SM_Sack", "M_Sack", "Outside", (590, -1850, 0), yaw=22, scale=1.25, label="Sack").static_mesh_component.set_collision_profile_name("NoCollision")

    def scatter(name, material, count, near, far, lo, hi, sink=0.0, behind=False):
        """Instances in a ring outside the building, thickest behind the pens where the player looks."""
        c = instances(f"/Game/Plants/{name}", material, f"Plants_{name}", "Outside")
        n = tries = 0
        while n < count:
            tries += 1
            assert tries < 400 * count, f"{name}: nothing fits between {near} and {far}"
            x, y = rng.uniform(-300 - far, 1530 + far), rng.uniform(250 - 2 * far, 260)
            gap = max(-300 - x, x - 1530, -1560 - y)  # distance from the building
            clump = math.sin(x * 0.0071 + 1.3) + math.sin(x * 0.0173 + y * 0.004) * 0.7
            if near < gap < far and (not behind or -1560 - y > near) and (not name.startswith("SM_shrub") or clump > rng.uniform(-0.5, 1.0)):
                s = rng.uniform(lo, hi)
                rise = 95 * min(1, max(0, (-1690 - y) / 400)) ** 1.5 if -2340 < y and -1200 < x < 2200 else 0  # they grow on the bank too
                c.add_instance(unreal.Transform(V(x, y, rise - 14 - sink * s), R(0, 0, rng.uniform(0, 360)), V(s, s, s * rng.uniform(0.85, 1.2))), True)
                n += 1

    for k in "abcd":
        scatter(f"SM_shrub_02_{k}", "M_shrub_02", 110, 190, 1000, 0.5, 1.2, 8)
        scatter(f"SM_shrub_02_{k}", "M_shrub_02", 60, 700, 2200, 2.2, 4.4, 12, True)
        scatter(f"SM_fern_02_{k}", "M_fern_02", 60, 60, 1200, 0.9, 1.7, 2)
    # Broad-leaved bushes in front of the fine scrub.
    for k in "abcd":
        scatter(f"SM_fern_02_{k}", "M_fern_02", 12, 190, 1300, 1.8, 3.2, 3, True)
    for k in "abcde":
        scatter(f"SM_weed_plant_02_{k}", "M_weed_plant_02", 40, 170, 1250, 3.0, 5.5, 2, True)
    scatter("SM_GrassPatch", "M_grass_bermuda_01", 1100, 10, 1700, 1.0, 1.9)


def light():
    s = spawn(unreal.SkyLight, (300, -450, 500), label="SkyLight", folder="Light").light_component
    s.set_editor_property("mobility", unreal.ComponentMobility.MOVABLE)
    s.set_editor_property("source_type", unreal.SkyLightSourceType.SLS_SPECIFIED_CUBEMAP)
    s.set_editor_property("cubemap", LIB.load_asset("/Game/Textures/HDR_hausdorf_meadow"))
    s.set_editor_property("source_cubemap_angle", 120.0)
    s.set_editor_property("cubemap_resolution", 512)
    s.set_editor_property("intensity", SKY)
    s.set_editor_property("lower_hemisphere_is_black", False)
    s.set_editor_property("light_color", unreal.Color(r=250, g=250, b=252, a=255))  # phone white balance
    fog = spawn(unreal.ExponentialHeightFog, (300, -450, 0), label="Haze", folder="Light").component
    # Sunlit haze outside, and the veil a phone lens lays over a bright background. It starts beyond the pen.
    for k, v in dict(fog_density=0.05, fog_height_falloff=0.02, start_distance=1150.0, fog_max_opacity=0.03, fog_inscattering_luminance=unreal.LinearColor(260, 262, 235, 1)).items():
        fog.set_editor_property(k, v)
    fog.set_editor_property("enable_volumetric_fog", False)
    pp = spawn(unreal.PostProcessVolume, label="Phone", folder="Light")
    pp.set_editor_property("unbound", True)
    p = pp.settings
    # The exposure is metered in EV100 like a phone's: about 7.5 under the roof, and it drifts as the view turns to the daylight.
    # Tone, grain, vignette and lens are in M_Phone, which replaces Unreal's filmic tonemapper.
    for k, v in dict(auto_exposure_method=unreal.AutoExposureMethod.AEM_HISTOGRAM, auto_exposure_apply_physical_camera_exposure=False,
                     auto_exposure_min_brightness=6.6, auto_exposure_max_brightness=9.0, auto_exposure_bias=0.0, auto_exposure_speed_up=2.2, auto_exposure_speed_down=1.3,
                     auto_exposure_low_percent=20.0, auto_exposure_high_percent=88.0,
                     motion_blur_amount=0.24, motion_blur_max=5.0, motion_blur_target_fps=30, depth_of_field_fstop=11.0, depth_of_field_focal_distance=300.0, bloom_intensity=0.30,
                     lumen_final_gather_quality=1.0, lumen_scene_lighting_quality=1.0, lumen_reflection_quality=1.0, lumen_max_reflection_bounces=1).items():
        try:
            p.set_editor_property("override_" + k, True)
            p.set_editor_property(k, v)
        except Exception as e:
            print("POST skipped", k, e)
    p.set_editor_property("weighted_blendables", unreal.WeightedBlendables([unreal.WeightedBlendable(1.0, mat("M_Phone"))]))
    pp.settings = p


def main():
    unreal.EditorLoadingAndSavingUtils.new_blank_map(False)
    pen()
    pigs()
    litter()
    outside()
    light()
    spawn(unreal.PlayerStart, (285, -70, 100), (0, -80, 0), "PlayerStart")
    world = unreal.EditorLevelLibrary.get_editor_world()
    world.get_world_settings().set_editor_property("default_game_mode", unreal.WashGame)
    print("SAVED", unreal.EditorLoadingAndSavingUtils.save_map(world, MAP), len(ACTORS.get_all_level_actors()))


main()
