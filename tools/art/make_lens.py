"""Textures for the phone camera in M_Phone.

blender -b --factory-startup -P tools/art/make_lens.py
T_Grain.png  tileable sensor noise, a separate field per channel, centred on 0.5 and slightly soft like denoised footage
"""
import pathlib
import bpy
import numpy as np

OUT = pathlib.Path(__file__).resolve().parents[2] / "SourceArt/textures"


def save(name, a):
    h, w = a.shape[:2]
    im = bpy.data.images.new(name, w, h, alpha=False)
    im.colorspace_settings.name = "Non-Color"
    px = np.ones((h, w, 4), "f")
    px[..., :3] = np.clip(a, 0, 1)[::-1]
    im.pixels.foreach_set(px.ravel())
    im.filepath_raw, im.file_format = str(OUT / name), "PNG"
    im.save()
    print("SAVED", name)


def grain(n=1024):
    r = np.random.default_rng(3)
    f = np.fft.fftfreq(n)
    keep = np.exp(-(np.hypot(f[None], f[:, None]) / 0.33) ** 4)
    out = []
    for _ in range(3):
        a = np.fft.ifft2(np.fft.fft2(r.standard_normal((n, n))) * keep).real
        out.append(a / a.std() / 6 + 0.5)
    save("T_Grain.png", np.stack(out, -1))


OUT.mkdir(parents=True, exist_ok=True)
grain()
