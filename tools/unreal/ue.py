"""Drive Unreal from the command line.

python tools/unreal/ue.py script import_assets.py [args]     run a script from this folder in a headless editor
python tools/unreal/ue.py play                                 play the game in a window
python tools/unreal/ue.py perf out_folder [shots.json]          the same as film but in real time at 1080p, to measure frames per second
python tools/unreal/ue.py film out_folder [shots.json] [...]  play the real game with scripted shots and save the frames
UE_ROOT: engine folder if it is not in Program Files. UE_CACHE: folder for the derived data cache, for example on another drive.
The full log goes to Saved/Logs/<step>.log.
"""
import os, pathlib, re, subprocess, sys, time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
UE = pathlib.Path(re.sub(r"^/(\w)/", r"\1:/", os.environ.get("UE_ROOT", "C:/Program Files/Epic Games/UE_5.9")))
EXE = UE / "Engine/Binaries/Win64/UnrealEditor-Cmd.exe"
SHOW = re.compile(r"LogPython: |Error: |Fatal|Ensure condition|LogWash")
HIDE = re.compile(r"start-up script|Python Content Module|aqProf|Using Python|Python enabled")


def main():
    mode, rest = sys.argv[1], sys.argv[2:]
    cache = os.environ.get("UE_CACHE")
    line = f'"{EXE}" "{ROOT / "WashPigs.uproject"}" '
    if mode == "script":
        name = rest[0]
        line += f'-run=pythonscript -script="{(HERE / name).as_posix()} {" ".join(rest[1:])}" -AllowCommandletRendering '.replace(' " ', '" ')
    elif mode == "play":
        name = "play"
        line += "/Game/Maps/Pen -game -windowed -ResX=1920 -ResY=1080 "
    else:
        out = pathlib.Path(rest[0]).resolve()
        out.mkdir(parents=True, exist_ok=True)
        shots = pathlib.Path(rest[1]).resolve() if len(rest) > 1 else HERE / "shots.json"
        name = "film"
        size = '-ResX=1920 -ResY=1080 -ForceRes -nosound -novsync' if mode == 'perf' else '-ResX=1920 -ResY=1080 -ForceRes -nosound -benchmark -fps=30'
        line += f'/Game/Maps/Pen -game -windowed -RenderOffscreen {size} -WashShots="{shots}" -WashOut="{out}" {" ".join(rest[2:])} '
    line += ("" if mode == "play" else "-unattended ") + "-nosplash -nopause -stdout -FullStdOutLogOutput" + (f' -LocalDataCachePath="{cache}"' if cache else "")
    log = ROOT / "Saved/Logs" / f"{pathlib.Path(name).stem}{"_" + pathlib.Path(rest[0]).name if mode in ("film", "perf") else ""}.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    start = time.time()
    with open(log, "w", encoding="utf-8") as f:
        code = subprocess.run(line, stdout=f, stderr=subprocess.STDOUT).returncode
    seen = set()
    for row in open(log, encoding="utf-8", errors="replace"):
        text = re.sub(r"^\[.*?\]\[ *\d+\]", "", row).strip()
        if SHOW.search(text) and not HIDE.search(text) and text not in seen:
            seen.add(text)
            print(text.replace("LogPython: ", "")[:300])
    print(f"exit {code} after {time.time() - start:.0f} s, log {log.relative_to(ROOT)}")


main()
