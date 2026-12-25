---
name: verify
description: Score the current Unreal build for photorealism against refs/. Use after any visual change, before calling a visual milestone done, or when asked to verify, score or critique the look of the game.
---

# Verify

Capture the live build, have a fresh Critic score it against `refs/`, fix what it finds, repeat.

## 1. Capture
Call `project(action="get_status")`. If the editor is not connected, stop and say so. Never score old images.

Write to a new folder each round, `Saved/Verify/<yyyymmdd-hhmm>/`, using absolute paths:
- **Stills**, 3 or more: frame views that match specific refs (jet hitting a pig, mud half cleared, wet floor into the light). Use `editor(action="set_viewport", ...)`, then `editor(action="capture_screenshot", args={target: "editor", filename: ...})`.
- **Gameplay**: start with `editor(action="play_in_editor", ...)`, spray and move, then `editor(action="capture_screenshot_sequence", args={target: "pie", filename: ..., frameCount: 12, intervalMs: 150})`. Stop PIE afterwards.

Look up exact parameters with `project(action="describe_action", name="editor.<action>")`. Open the images: retake any that are black, still compiling shaders or streaming textures, or showing editor gizmos.

## 2. Pair
Put each capture beside its closest ref at equal height:

`ffmpeg -y -i <ref> -i <capture> -filter_complex "[0]scale=-2:720[a];[1]scale=-2:720[b];[a][b]hstack" <pair>.png`

## 3. Critique
Spawn a new `general-purpose` subagent every round. Never use a fork or continue an earlier Critic. Give it only the pair, ref and gameplay frame paths, the rubric table from `CLAUDE.md`, and this brief:

> You are a film VFX supervisor. In each pair the left image is real footage and the right is a game capture. Open every image. Score each rubric axis 1-10, where 9 means a viewer would take it for the real footage. For every axis below 9, list the exact flaws: image file, where in the frame, what is wrong, and what the real footage shows instead. Judge camera feel from the gameplay frames in order. If the images cannot show an axis, answer "not scorable" instead of guessing. The footage is low resolution, so do not reward the capture for sharpness or mark it down for it. Edit nothing.

Do not tell it what changed, earlier scores, or the score you hope for.

**Is it better than the last commit?** Critics differ in strictness, so scores from two rounds cannot be compared. Before a commit, film the last committed build and the new one with the same shots. Put them beside the refs in folders named P and Q in random order, keep the key outside those folders, and let one new Critic score both in half points without saying which is newer. Commit only if the new build wins overall and no axis drops. Otherwise fix what lost and vote again with a new Critic. Report every round, not only the winning one.

## 4. Fix and loop
- Fix the lowest axis first, by cause and not symptom. Then go back to step 1 with the same views.
- Done when one round scores 9+ on every axis. "Not scorable" is not a pass: capture better evidence.
- If two rounds in a row bring no gain, stop and report the scores, the remaining flaws and what is blocking them.
- Never edit the rubric, swap refs or cherry-pick views to raise a score.

## 5. Report
Give a table of axis, score and top remaining flaw, plus the capture folder. Report the Critic's scores unchanged. Commit once the milestone passes.
