"""Tileable break-up mask that drives how mud washes off skin.

blender -b --factory-startup -P tools/art/make_mud_masks.py
T_MudBreakup.png, linear, 2048 px, covers 0.5 m of skin. V runs along the coat (nose to tail).
  R  threshold: mud disappears where the painted wash amount exceeds R. Low = washes first.
  G  bristle: clumped hairs that hold mud in dark streaks.
  B  speckle: dried droplets that survive longest.
"""
import pathlib
import bpy
import numpy as np

N = 2048
OUT = pathlib.Path(__file__).resolve().parents[2] / "SourceArt" / "textures" / "T_MudBreakup.png"
rng = np.random.default_rng(7)
fy, fx = np.meshgrid(np.fft.fftfreq(N) * N, np.fft.fftfreq(N) * N, indexing="ij")


def band(center, width, stretch=1.0):
    """Tileable noise around `center` cycles per tile, elongated along V by `stretch`."""
    f = np.hypot(fx, fy * stretch)
    amp = np.exp(-0.5 * (np.log2(np.maximum(f, 1e-6) / center) / width) ** 2)
    amp[0, 0] = 0
    out = np.fft.ifft2(np.fft.fft2(rng.standard_normal((N, N))) * amp).real
    return out / out.std()


def rank(a):
    """Flatten to a uniform 0..1 distribution, so a wash amount of 0.4 clears exactly 40%."""
    r = np.empty(a.size, "f4")
    r[np.argsort(a, axis=None)] = np.linspace(0, 1, a.size, dtype="f4")
    return r.reshape(a.shape)


patches = band(5, 0.7) + 0.55 * band(16, 0.7) + 0.3 * band(50, 0.8)
warp = 0.35 * band(7, 0.6)
hairs = band(170, 0.45, 7) + 0.6 * band(70, 0.5, 5) + warp
bristle = np.clip(rank(hairs) * 1.7 - 0.7, 0, 1) ** 1.3
speckle = np.clip((rank(band(75, 0.35) + 0.5 * band(12, 0.6)) - 0.90) / 0.05, 0, 1)
threshold = rank(patches + 0.75 * (bristle - bristle.mean()) / bristle.std() * 0.6 + 0.9 * speckle)

px = np.ones((N, N, 4), "f4")
px[..., 0], px[..., 1], px[..., 2] = threshold, bristle, speckle
img = bpy.data.images.new("T_MudBreakup", N, N, alpha=False)
img.colorspace_settings.name = "Non-Color"
img.pixels.foreach_set(px.ravel())
img.filepath_raw, img.file_format = str(OUT), "PNG"
img.save()
for w in (0.25, 0.5, 0.75):
    print(f"wash {w}: cleared {float((threshold < w).mean()):.3f}")
print("seam", float(np.abs(threshold[0] - threshold[-1]).mean()), "interior", float(np.abs(threshold[100] - threshold[101]).mean()))
