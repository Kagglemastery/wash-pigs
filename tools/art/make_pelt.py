"""Draw the pelt of a pig that has dried in mud: thousands of matted clumps of bristles lying over each other. Run with: python tools/art/make_pelt.py

T_Pelt.png tiles over 36 cm. R: light and shade, dark between the clumps. G: single hairs. B: which clumps wash off first, 0 to 1 in equal shares.
"""
import pathlib
import numpy as np
from PIL import Image

OUT = pathlib.Path(__file__).resolve().parents[2] / "SourceArt/textures"
N, CM = 2048, 2048 / 36
rng = np.random.default_rng(4)


def cloud(cells, seed):
    """Tiling smooth noise, -1 to 1."""
    r = np.random.default_rng(seed)
    f = np.fft.fftfreq(N, 1 / N)
    fx, fy = np.meshgrid(f, f)
    a = np.fft.ifft2(np.fft.fft2(r.standard_normal((N, N))) * np.exp(-(fx ** 2 + fy ** 2) / (2 * cells ** 2))).real
    return np.clip(a / a.std() / 2, -1, 1)


def rank(a):
    out = np.empty(a.size, np.float32)
    out[np.argsort(a, axis=None)] = np.linspace(0, 1, a.size)
    return out.reshape(a.shape)


turn = cloud(5, 1) * 0.42 + cloud(14, 2) * 0.22
top, shade, hair, share = np.full((N, N), -9.0, np.float32), np.zeros((N, N), np.float32), np.zeros((N, N), np.float32), np.zeros((N, N), np.float32)
region = cloud(9, 3)
count = 17000
for x, y, size, z, tone, gone, phase in zip(rng.uniform(0, N, count), rng.uniform(0, N, count), rng.lognormal(0, 0.32, count), rng.uniform(0, 1, count), rng.normal(0, 1, count), rng.uniform(0, 1, count), rng.uniform(0, 9, count)):
    long, wide = 1.55 * size * CM, 0.20 * size ** 0.6 * CM   # half length and half width
    a = turn[int(y), int(x)] + 0.10 * tone
    r = int(long + 3)
    ry = int(abs(np.sin(a)) * long + wide * 1.6 + 6)
    yy, xx = np.mgrid[-ry:ry + 1, -r:r + 1].astype(np.float32)
    u = (xx * np.cos(a) + yy * np.sin(a)) / long
    v = (-xx * np.sin(a) + yy * np.cos(a)) / wide + 0.35 * np.sin(u * 2.2 + phase)
    half = np.clip(1 - u * u, 0, 1) ** 0.5 * (0.72 - 0.38 * u) + 1e-4   # pointed at the tip
    e = v / half
    inside = (np.abs(e) < 1) & (np.abs(u) < 1)
    if not inside.any():
        continue
    body = np.sqrt(np.clip(1 - e * e, 0, 1))
    h = z * 1.5 + 0.55 * body + 0.30 * u
    j, i = (np.arange(-ry, ry + 1) + int(y)) % N, (np.arange(-r, r + 1) + int(x)) % N
    at = np.ix_(j, i)
    win = inside & (h > top[at])
    fine = 0.5 + 0.5 * np.sin(e * 9 + phase * 5 + u * 1.5) * np.cos(e * 4.3 + phase)
    for img, val in ((top, h), (hair, fine), (shade, 0.62 * body - 0.30 * e + 0.10 * tone + 0.12 * u), (share, np.full_like(h, gone))):
        t = img[at]
        t[win] = val[win]
        img[at] = t


def blur(a, px):
    f = np.fft.fftfreq(N)
    fx, fy = np.meshgrid(f, f)
    return np.fft.ifft2(np.fft.fft2(a) * np.exp(-2 * (np.pi * px) ** 2 * (fx ** 2 + fy ** 2))).real


deep = top - blur(top, 0.28 * CM)
light = blur(shade * 0.8 + deep * 0.85 + (hair - 0.5) * 0.18, 0.9)
lo, hi = np.percentile(light, (3, 97))
R = np.clip((light - lo) / (hi - lo), 0, 1)
B = rank(share * 0.62 + 0.22 * region + 0.35 * (R - 0.5) + 0.02 * rng.random((N, N)))
Image.fromarray((np.stack([R, hair.clip(0, 1), B], -1) * 255 + 0.5).astype(np.uint8)).save(OUT / "T_Pelt.png")
print("PELT", R.mean().round(3), R.std().round(3))
