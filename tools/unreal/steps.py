"""Run several steps in one editor launch: python tools/unreal/ue.py script steps.py materials.py level.py "import_assets.py=Pig" """
import pathlib
import runpy
import sys
import traceback

here = pathlib.Path(__file__).resolve().parent
steps = sys.argv[1:]
for step in steps:
    name, _, arg = step.partition("=")
    sys.argv = [name] + ([arg] if arg else [])
    print("STEP", step)
    try:
        runpy.run_path(str(here / name), run_name="__main__")
    except Exception:
        traceback.print_exc()
        print("STEP FAILED", step)
        break
