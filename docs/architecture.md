# Architecture

Goal: stand at a pen of about a dozen muddy pigs and hose them clean. No timer, no fail state.

## Core loop
Aim the hose, spray, mud breaks up in ragged patches, brown water runs off, pink skin shows, the pig reacts, move to the next. A pig is clean at 95%.

## Systems (Unreal)
| System | Approach |
|---|---|
| Player | First-person character at phone height (1.7 m eye, standing on the pen's kerb). 66 degree FOV. The hose arm moves first, the phone hand follows on a damped spring (`FollowAim`), swings past a little and tips into turns. Hand shake and footsteps come on top. |
| Water jet | `WaterSpray`, a CPU sprite simulation (no Niagara). Jet lumps fly ballistically, break up with distance and trace against the pen and the pigs. A hit makes splash strands, fine drops and mist, and washes the pig. Thick mud also breaks off in dark chips. A few drops fall between the lens and the pig. |
| Washing | Each pig owns a 1024 render target in its unique UVs. The jet scours a hard-edged spot. `SkinFlow` then runs rivulets over the rest-pose skin: thrown out by the jet, pulled downhill, slowed by bristles. They strip lanes, pick up silt and drip off. Up to 64 brushes a frame, 16 to a draw. |
| Mud pattern | `T_Pig_Mud` lays mud along the baked coat. Fine specks from `T_Coat` break its edges into pinpricks. A thin tan film lies under and around it and goes with the first water. |
| Runoff | Target channels: R mud washed off, G wetness, B brown water. `M_WashFade` drains G and B ten times a second, at the rate in `WashPaint.Drain`. Dirty drops that land feed up to 70 slow brown streams on the floor (`Pen.Runoff`), which wander towards the gutter and thin out. The jet pushes them aside. |
| Skin | `M_Pig`: a mud film over skin, plus 36,000 real bristles in the mesh that share the UVs of their root, so they are muddy or clean with the skin. Wetness lowers roughness. |
| Pig sculpt | `pig_head.py` and `pig_body.py` reshape the source mesh (`shape`), add folds for the baked normal map (`detail`) and make three body shapes (`variant`). Vertex order and UVs never change. |
| Pigs | `Pig`, three body shapes on one skeleton and four clips (idle, walk, shake, sniff). Paint and runoff live on shape 0: `FSkinFlow::ToBase` moves a hit on another shape to the same spot of skin. On top, damped springs for head, spine, trunk, ears, tail and loose flesh, pushed by the jet, steps, turns and other pigs. Bodies that touch shove each other apart. Not a full ragdoll. `PigBodies` makes one collision hull per bone, so water hits the visible skin. |
| Pen | Nanite meshes from `tools/art/build_pen.py`. The floor material uses the `Sludge` vertex colour and a pooling mask. |
| Light | Lumen with hardware ray tracing. `hausdorf_meadow` skylight, dark roof, missing roof sheets that make the glare patches. Real units: an overcast noon of about 15,000 lux. The exposure is metered between EV100 6.6 and 9.0 and drifts as the view turns to the daylight. |
| Phone picture | `M_Phone`, a post material that replaces Unreal's tonemapper: AgX curve, warm white balance, barrel distortion, colour fringe, sharpening, lens smears that glow in bright light, vignette and grain. |
| Sound | `AWashPlayer::Listen` runs five loops all the time and blends their loudness: hose hiss, water on mud, on clean skin and on the floor, and the barn. The hit loops sit at the point of impact. Pigs grunt through `SA_Pen`. |

## Budget
Target 60 fps at 1080p on an RTX 3060 12GB, drawn at 75% and upscaled with TSR. Measured: 39 to 62 fps while spraying, depending on the view. Three of six runs on 2026-12-24 also dipped to 13 to 25 fps with the same build; cause not found. With the new pen, water and pigs together: median frame 17.8 ms, 95th percentile 22.7 ms.

With 19 pigs in the pen and the scripted shots of `shots.json`: median 17.9 ms (56 fps), 95th percentile 22.4 ms, GPU-bound (2026-12-25, offscreen, nothing else on the GPU).

`r.Lumen.Reflections.*` in `DefaultEngine.ini` turns most of the reflection denoiser off. The floor is close to a mirror and its ripples move, so the denoiser averaged the glints into grey.

Filming runs with `-RenderOffscreen`: a 1080-line window does not fit above the taskbar, Windows shrinks it, and the screenshot copy then asserts.

## Order
1. Pen and light. 2. Player and jet. 3. One pig washing. 4. Herd behaviour. 5. Sound and polish. Run `verify` after each.

## Build and play
Set `UE_ROOT` to the engine folder if it is not in Program Files. `UE_CACHE` may name a derived data folder on another drive.

    bash tools/build.sh
    python tools/unreal/ue.py script import_assets.py
    python tools/unreal/ue.py script import_audio.py
    python tools/unreal/ue.py script materials.py
    python tools/unreal/ue.py script level.py
    python tools/unreal/ue.py play

Mouse aims, WASD walks, left button sprays, Esc quits. A gamepad works too.
`ue.py film <folder>` plays the shots in `tools/unreal/shots.json` in the real game and saves frames for `verify`. `pair.py <folder>` puts them beside the refs. `ue.py perf` does the same in real time and logs the frame rate.

## Art pipeline
`SourceArt/` is generated and not in Git. Rebuild it from the project root:

    python tools/art/fetch_polyhaven.py
    blender -b --factory-startup -P tools/art/make_mud_masks.py
    blender -b --factory-startup -P tools/art/build_pen.py -- --export SourceArt/export
    blender -b --factory-startup -P tools/art/build_hose.py -- --export SourceArt/export
    blender -b --factory-startup -P tools/art/build_debris.py
    blender -b --factory-startup -P tools/art/build_outside.py
    python tools/art/make_lens.py
    python tools/art/make_pelt.py
    python tools/audio/make_sounds.py
    blender -b --factory-startup -P tools/art/bake_pig.py
    blender -b --factory-startup -P tools/art/build_pig.py -- --save SourceArt/pig/pig.blend --export SourceArt/export
    blender -b --factory-startup -P tools/art/make_fx.py
    blender -b --factory-startup -P tools/art/render_herd.py -- SourceArt/preview_herd.png

The pig needs one manual download: save the credited Sketchfab GLB as `SourceArt/pig/male.glb`.

`SK_Pig` is modelled small: place it at 1.05 to 1.22 scale. `A_Pig_Walk` is in place and matches 0.60 m/s at scale 1, so play rate = speed / (0.60 x scale).
Mud logic to copy into the Unreal skin material: `tools/art/pig_material.py`. Mud remains where painted wash < `T_Pig_Mud.R`.

Blender's procedural materials do not transfer through FBX. The Unreal ones are written by `tools/unreal/materials.py`.

## Credits
Textures, plants and skies: Poly Haven, CC0. Water and barn sounds: National Park Service, Yellowstone sound library, public domain. Pig grunts: felix.blume, freesound.org/s/158746, CC0. Pig: based on "Domestic Pig - male" (https://sketchfab.com/3d-models/3abdf13ff0c341078526d4a4a79560f5) by NoaSeller, CC Attribution, reshaped, textured, rigged and animated for this project.
