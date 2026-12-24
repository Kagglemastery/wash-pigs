# Architecture

Goal: stand at a pen of about a dozen muddy pigs and hose them clean. No timer, no fail state.

## Core loop
Aim the hose, spray, mud breaks up in ragged patches, brown water runs off, pink skin shows, the pig reacts, move to the next. A pig is clean at 95%.

## Systems (Unreal)
| System | Approach |
|---|---|
| Player | First-person character at phone height (1.7 m eye, standing on the pen's kerb). Spring-lagged handheld sway, 66 degree FOV, 180 degree shutter blur. The hose lags behind the view. |
| Water jet | Niagara. A dense core ribbon follows a ballistic arc and breaks into droplets and mist with distance. Traces along the arc find the hit point for splashes and washing. |
| Washing | Each pig owns a 1024 render target in its unique UVs. A hit paints a soft brush of wash amount. The skin material compares it with `T_Pig_Mud.R`, so edges stay ragged. |
| Runoff | A second channel smears wash amount downwards and fades, for brown drips and wet skin. |
| Skin | Subsurface profile, bristle normal, and a mud layer with its own height, colour and roughness. Wetness lowers roughness. |
| Pigs | One skeletal mesh; variation in scale, tint, mud pattern and pose. Clips: idle, look, shift weight, walk, shake, ear flick. Simple state machine: idle, wander, react to water. Far pens use cheaper copies. |
| Pen | Nanite meshes from `tools/art/build_pen.py`. The floor material uses the `Sludge` vertex colour and a pooling mask. |
| Light | Lumen with hardware ray tracing. `hausdorf_meadow` skylight, dark roof, missing roof sheets that make the glare patches, fixed exposure with a near-clipped exterior. |
| Sound | Spray loop by distance and surface, splatter, grunts, dripping, birds. |

## Budget
60 fps at 1440p with TSR on an RTX 3060 12GB. At most 14 near pigs, one jet, 40k particles.

## Order
1. Pen and light. 2. Player and jet. 3. One pig washing. 4. Herd behaviour. 5. Sound and polish. Run `verify` after each.

## Art pipeline
`SourceArt/` is generated and not in Git. Rebuild it from the project root:

    python tools/art/fetch_polyhaven.py
    blender -b --factory-startup -P tools/art/make_mud_masks.py
    blender -b --factory-startup -P tools/art/build_pen.py -- --export SourceArt/export
    blender -b --factory-startup -P tools/art/build_hose.py -- --export SourceArt/export
    blender -b --factory-startup -P tools/art/bake_pig.py
    blender -b --factory-startup -P tools/art/build_pig.py -- --save SourceArt/pig/pig.blend --export SourceArt/export
    blender -b --factory-startup -P tools/art/render_herd.py -- SourceArt/preview_herd.png

The pig needs one manual download: save the credited Sketchfab GLB as `SourceArt/pig/male.glb`.

`SK_Pig` is modelled small: place it at 1.05 to 1.22 scale. `A_Pig_Walk` is in place and matches 0.60 m/s at scale 1, so play rate = speed / (0.60 x scale).
Mud logic to copy into the Unreal skin material: `tools/art/pig_material.py`. Mud remains where painted wash < `T_Pig_Mud.R`.

Blender's procedural materials do not transfer through FBX. They are the target look for the Unreal materials.

## Credits
Textures and skies: Poly Haven, CC0. Pig: based on "Domestic Pig - male" (https://sketchfab.com/3d-models/3abdf13ff0c341078526d4a4a79560f5) by NoaSeller, CC Attribution, reshaped, textured, rigged and animated for this project.
