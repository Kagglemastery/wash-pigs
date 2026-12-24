# Wash Pigs

Photorealistic first-person game: hose the mud off pigs in a wet concrete pen. It should look like the footage in `refs/`.

## Facts
- Design, build order and art scripts: `docs/architecture.md`.
- Unreal Engine 5.9 (`WashPigs.uproject`), Windows, RTX 3060 12GB, 32GB RAM. Lumen, Virtual Shadow Maps and hardware ray tracing are on.
- `ue-mcp` drives the Unreal editor and wraps Epic's built-in MCP. Settings: `ue-mcp.yml`.
- `blender` MCP drives Blender 5.3. Its addon is `tools/blender-mcp/addon.py`.
- `ffmpeg` is on PATH. `refs/` holds 15 keyframes (1024x576) from the source video.
- `Plugins/UE_MCP_Bridge`, the video and `refs/` are not in Git: the repo is public and the footage is third-party. Restore the bridge with `npx ue-mcp@1.4.16 init`.

## Rules
- Final assets never use placeholder or primitive geometry. Use Fab/Megascans, Blender MCP, or Tripo/Sketchfab assets.
- Audio is realistic: ElevenLabs SFX or real WAVs.
- Do what is asked, no more. Commit to Git after every verified milestone.
- Report failures honestly, with the evidence.

## Scoring rubric
Every build is judged against `refs/`, 1-10 per axis. Target: 9+ on all five. Use the `verify` skill.

| Axis | What 9+ looks like |
|---|---|
| Lighting & Exposure | Soft daylight from the open sides, dark pen interior, bright exterior near clipping, phone-camera exposure |
| Wetness/Reflections | Dark wet concrete with broken, stretched sky glare; wet sheen on skin |
| Mud-to-Skin Material Transition | Mud sits in the bristles and clears in ragged patches to pink skin, with speckle and brown runoff |
| Water Mist/Splashes | Dense white jet that breaks up with distance, a burst at impact, streaking droplets, hanging mist |
| First-Person Camera Feel | Handheld phone height and sway, hose held in frame, natural motion blur |
