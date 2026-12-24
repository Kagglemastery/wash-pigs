"""Download the CC0 Poly Haven files the pen uses. Skips files already present with the right MD5."""
import hashlib, json, pathlib, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor

OUT = pathlib.Path(__file__).resolve().parents[2] / "SourceArt" / "textures"
TEXTURES = ["brushed_concrete", "dirty_concrete", "brown_mud_03", "concrete_wall_007", "grass_ground", "concrete_wall_006", "rust_coarse_01", "brown_mud_02"]
MAPS = ["Diffuse", "nor_gl", "arm", "Displacement"]
HDRIS = ["hausdorf_meadow", "green_sanctuary"]  # sky light, backdrop
MODELS = ["shrub_02", "fern_02", "grass_bermuda_01", "weed_plant_02"]  # view outside the pen
HEADERS = {"User-Agent": "asset-fetch/1.0"}


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=50).read()


def fetch(job):
    path, info = job
    if not (path.exists() and hashlib.md5(path.read_bytes()).hexdigest() == info["md5"]):
        data = get(info["url"])
        if hashlib.md5(data).hexdigest() != info["md5"]:
            raise RuntimeError(f"checksum mismatch: {path.name}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return f"{path.name} {info['size'] / 1e6:.1f} MB"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    jobs = []
    for name in TEXTURES:
        files = json.loads(get(f"https://api.polyhaven.com/files/{name}"))
        jobs += [(OUT / f"{name}_{m}.jpg", files[m]["4k"]["jpg"]) for m in MAPS]
    for name in HDRIS:
        files = json.loads(get(f"https://api.polyhaven.com/files/{name}"))
        jobs.append((OUT / f"{name}.hdr", files["hdri"]["4k"]["hdr"]))
    for name in MODELS:
        files = json.loads(get(f"https://api.polyhaven.com/files/{name}"))
        g = files["gltf"]["2k"]["gltf"]
        folder = OUT.parent / "foliage" / name
        jobs.append((folder / f"{name}.gltf", g))
        jobs += [(folder / rel, info) for rel, info in g["include"].items()]
        alpha = next(k for k in files if k.lower().endswith("alpha"))
        jobs.append((folder / "alpha.png", files[alpha]["2k"]["png"]))
    with ThreadPoolExecutor(6) as pool:
        for line in pool.map(fetch, jobs):
            print(line)


if __name__ == "__main__":
    sys.exit(main())
