# Architecture

Goal: stand at a pen of about a dozen muddy pigs and hose them clean. No timer, no fail state.

## Core loop
Aim the hose, spray, mud breaks up in ragged patches, brown water runs off, pink skin shows, the pig reacts, move to the next. A pig is clean at 95%.

How the video washes, and what the game follows: one fast swipe (about a third of a second across a pig) strips a full pink lane with a torn edge. The spray is brown over mud and white over clean skin. The slab starts under tan sludge: the jet cuts it to near-black concrete and rolls a wave ahead of itself (`APen`, `StartWash`). Reference shots start with the floor already hosed, so they stay comparable. `tools/unreal/shots_feel.json` films swipes over floor and pig.

## Systems (Unreal)
| System | Approach |
|---|---|
| Player | First-person character at phone height (1.7 m eye, standing on the pen's kerb). 66 degree FOV. The hose arm moves first, the phone hand follows on a damped spring (`FollowAim`), swings past a little and tips into turns. A slow, mostly sideways drift and footsteps come on top: about 4 px per 0.1 s at 1024 wide, like the stabilised phone in the footage. |
| Water jet | `WaterSpray`, no Niagara. The jet is a curved ribbon and the hit a wide spray over a small dense burst, seen from above or from the side. Both play 16 filmed moments in shuffled order at 30 fps. The films come from a liquid simulation: `tools/art/sim_water.py` (Blender, FLIP) saves the particles, `film_jet.py` and `film_hit.py` film them into `T_FilmJet` and `T_FilmHit`. Ballistic lumps still steer the ribbon, trace against the pen and pigs, wash, and throw loose drops, mist and dark chips. Drops are drawn in the `M_Spray` shader, eight to a sprite. A few drops fall between the lens and the pig. |
| Washing | Each pig owns a 1024 render target in its unique UVs. One slow pass peels a lane about as wide as the jet, with a ragged edge and a few islands of thick mud left behind. The jet's strokes go before runoff in the paint queue. `SkinFlow` runs rivulets over the rest-pose skin: thrown out by the jet, pulled downhill, slowed by bristles. They mostly stain and drip, and strip little. The feel is tuned live with the `wash.*` console variables (`Tune` in `Pig.cpp`, `SkinFlow.cpp`). `tools/unreal/shots_mud.json` films one pass, a rinse and the result. |
| Mud pattern | `tools/art/bake_coat.py` grows 150,000 matted clumps along the lie of the hair and draws them into the pig's UVs: `T_Pig_Coat` (height, openness, order of letting go, mud per body part) and `T_Pig_CoatN` (relief). `M_Pig` uses them for relief, dark gaps, sky occlusion and a small parallax, and mixes four muds by pig, region and dampness. Fine specks from `T_Coat` break the edges. A thin tan film lies under and around it and goes with the first water. |
| Runoff | Target channels: R mud washed off, G wetness, B brown water. `M_WashFade` drains G and B ten times a second, at the rate in `WashPaint.Drain`. Dirty drops that land feed up to 70 slow brown streams on the floor (`Pen.Runoff`), which wander towards the gutter and thin out. The jet pushes them aside. |
| Skin | `M_Pig`: a mud film over skin, plus 36,000 real bristles in the mesh that share the UVs of their root, so they are muddy or clean with the skin. Wetness lowers roughness. |
| Pig sculpt | `pig_head.py` and `pig_body.py` reshape the source mesh (`shape`), add folds for the baked normal map (`detail`) and make three body shapes (`variant`). Vertex order and UVs never change. |
| Washing feel | `Tune` in `Pig.cpp`. One slow pass cleans fully and leaves no small spots. From `Done` (85% clean) the rest rinses off by itself in 2.5 seconds. |
| Filming | `AWashGame::Film` plays a JSON shot list. `hose` turns on a film camera (`fov`, `fstop`, `shake`), `slow` slows time, `every` saves every frame, and `targets` washes the pigs nearest those spots one after the other. |
| Pigs | `Pig`, three body shapes on one skeleton and three clips (idle, walk, sniff). Paint and runoff live on shape 0: `FSkinFlow::ToBase` moves a hit on another shape to the same spot of skin. On top, damped springs for head, spine, trunk, ears, tail and loose flesh, pushed by steps, turns and other pigs. As in the footage, water on the body gets no answer; water on the head or neck can make the pig turn away, lift or duck (`ReactToWater`), and after a longer wash shake its head (`ShakeHead`). Bodies that touch shove each other apart. Not a full ragdoll. `PigBodies` makes one collision hull per bone, so water hits the visible skin. |
| Pen | Nanite meshes from `tools/art/build_pen.py`. The floor material uses the `Sludge` vertex colour and a pooling mask. |
| Light | Lumen with hardware ray tracing. `hausdorf_meadow` skylight, dark roof, missing roof sheets that make the glare patches. Real units: an overcast noon of about 15,000 lux. The exposure is metered between EV100 6.6 and 9.0 and drifts as the view turns to the daylight. |
| Phone picture | `M_Phone`, a post material that replaces Unreal's tonemapper: AgX curve, warm white balance, barrel distortion, colour fringe, sharpening, lens smears that glow in bright light, vignette and grain. |
| Sound | `AWashPlayer::Listen` runs five loops all the time and blends their loudness: hose hiss, water on mud, on clean skin and on the floor, and the barn. The hit loops sit at the point of impact. Pigs grunt through `SA_Pen`. |

## Budget
Target 60 fps at 1080p on an RTX 3060 12GB, drawn at 75% and upscaled with TSR. Measured: 39 to 62 fps while spraying, depending on the view. Three of six runs on 2026-12-24 also dipped to 13 to 25 fps with the same build; cause not found. With the new pen, water and pigs together: median frame 17.8 ms, 95th percentile 22.7 ms. With the simulated water: median 18 to 22 ms, 95th percentile 24 to 31 ms, measured while other programs were busy.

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
    blender -b --factory-startup -P tools/art/bake_coat.py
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
