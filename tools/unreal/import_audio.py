"""Import SourceArt/audio into /Game/Audio. Run with: python tools/unreal/ue.py script import_audio.py"""
import pathlib
import unreal

SRC = pathlib.Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())) / "SourceArt/audio"
TOOLS, LIB = unreal.AssetToolsHelpers.get_asset_tools(), unreal.EditorAssetLibrary
LOOPS = ("S_Spray", "S_HitSkin", "S_HitMud", "S_HitFloor", "S_Barn")

jobs = []
for p in sorted(SRC.glob("S_*.wav")):
    t = unreal.AssetImportTask()
    t.filename, t.destination_path, t.destination_name = str(p), "/Game/Audio", p.stem
    t.automated, t.replace_existing, t.save = True, True, True
    jobs.append(t)
TOOLS.import_asset_tasks(jobs)
for t in jobs:
    s = LIB.load_asset(f"/Game/Audio/{t.destination_name}")
    s.set_editor_property("looping", t.destination_name in LOOPS)
    if t.destination_name in LOOPS:
        s.set_editor_property("virtualization_mode", unreal.VirtualizationMode.PLAY_WHEN_SILENT)
    LIB.save_loaded_asset(s)
    print("SOUND", t.destination_name, round(s.get_editor_property("duration"), 2), s.get_editor_property("looping"))

# How a pig or a splash fades with distance: clear beside you, dull and quiet at the far wall.
path = "/Game/Audio/SA_Pen"
a = LIB.load_asset(path) if LIB.does_asset_exist(path) else TOOLS.create_asset("SA_Pen", "/Game/Audio", unreal.SoundAttenuation, unreal.SoundAttenuationFactory())
s = a.get_editor_property("attenuation")
for k, v in dict(distance_algorithm=unreal.AttenuationDistanceModel.NATURAL_SOUND, attenuation_shape_extents=unreal.Vector(110, 0, 0), falloff_distance=1500.0, d_b_attenuation_at_max=-38.0,
                 spatialize=True, attenuate_with_lpf=True, lpf_radius_min=250.0, lpf_radius_max=1500.0, lpf_frequency_at_min=20000.0, lpf_frequency_at_max=4500.0).items():
    try:
        s.set_editor_property(k, v)
    except Exception as e:
        print("ATTENUATION skipped", k, e)
a.set_editor_property("attenuation", s)
LIB.save_loaded_asset(a)
print("SAVED SA_Pen")
