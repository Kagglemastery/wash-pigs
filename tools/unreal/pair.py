"""Put captures beside their refs: python tools/unreal/pair.py Saved/Verify/<folder>. Writes pair_1..4.png and sheet.jpg."""
import pathlib, sys
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[2]
out = pathlib.Path(sys.argv[1])
rows = []
for i, (ref, name) in enumerate((("ref_01", "close_ref01"), ("ref_05", "half_ref05"), ("ref_15", "wide_ref15"), ("ref_14", "floor_ref14")), 1):
    a, b = Image.open(next((ROOT / "refs").glob(ref + "*"))).convert("RGB"), Image.open(out / f"{name}_00.png").convert("RGB")
    p = Image.new("RGB", (2560, 720))
    p.paste(a.resize((1280, 720), Image.LANCZOS), (0, 0))
    p.paste(b.resize((1280, 720), Image.LANCZOS), (1280, 0))
    p.save(out / f"pair_{i}.png")
    rows.append(p.resize((1600, 450), Image.LANCZOS))
s = Image.new("RGB", (1600, 1800))
for i, r in enumerate(rows):
    s.paste(r, (0, 450 * i))
s.save(out / "sheet.jpg", quality=92)
