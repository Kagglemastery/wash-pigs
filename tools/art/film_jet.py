"""Jet film from simulated particles. python film_jet.py [frame numbers]  (no numbers: all 16 frames -> T_FilmJet.png)

Each simulated particle is broken into a ligament: a wandering string of child drops along the flight. Turbulence displaces the
strings coherently, more with distance, so they fold into strands and gaps. Part of them is torn off the surface as tongues.
R = opacity from the thickness of water along the line of sight, G = light and shade.
"""
import os, sys, glob, pathlib
for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ[k] = "1"
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SIM = str(ROOT / "Saved/Sim/jet_400/p_%04d.npz")
OUT = ROOT / "SourceArt/textures"
TMP = ROOT / "Saved/Sim"
W, H, LEN, TALL = 2048, 256, 3.0, 0.375
PX = W / LEN
KIDS, SUB = 12, 10
SHUTTER = 0.055  # meters flown while the shutter is open


def blur(a, sx, sy):
    p = 128
    f = np.fft.rfft2(np.pad(np.pad(a, ((0, 0), (p, p)), "edge"), ((p, p), (0, 0))))
    ky, kx = np.fft.fftfreq(H + 2 * p)[:, None], np.fft.rfftfreq(W + 2 * p)[None]
    out = np.fft.irfft2(f * np.exp(-2 * np.pi ** 2 * ((sx * kx) ** 2 + (sy * ky) ** 2)), (H + 2 * p, W + 2 * p))
    return np.maximum(out[p:-p, p:-p], 0)


def splat(x, z, weight):
    x, y = x * PX - 0.5, H / 2 - z * PX - 0.5
    i, j = np.floor(x).astype(np.int32), np.floor(y).astype(np.int32)
    ok = (i >= 0) & (i < W - 1) & (j >= 0) & (j < H - 1)
    i, j, fx, fy, weight = i[ok], j[ok], (x[ok] - i[ok]), (y[ok] - j[ok]), weight[ok]
    out = np.zeros(W * H)
    for di, dj, k in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)), (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
        out += np.bincount((j + dj) * W + i + di, k * weight, W * H)
    return out.reshape(H, W)


def noise(x, y, z, cell, rng, comps=1):
    """Smooth random field of unit variance or so, (n,) or (n, comps)."""
    g = rng.normal(0, 1.7, (64, 32, 32, comps)).astype(np.float32)
    q = [x / cell[0] + 7, y / cell[1] + 16, z / cell[2] + 16]
    i = [np.floor(a).astype(np.int32) for a in q]
    f = [(a - b).astype(np.float32) for a, b in zip(q, i)]
    f = [a * a * (3 - 2 * a) for a in f]
    out = 0
    for c in range(8):
        d = (c & 1, c >> 1 & 1, c >> 2)
        k = 1
        for a, b in zip(f, d):
            k = k * (a if b else 1 - a)
        out = out + k[:, None] * g[(i[0] + d[0]) & 63, (i[1] + d[1]) & 31, (i[2] + d[2]) & 31]
    return out[:, 0] if comps == 1 else out


def smooth(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def particles(k):
    """Simulated water, straightened: the coarse grid makes the whole stream snake, a real one flies straight and tears."""
    d = np.load(SIM % (55 + 2 * k))
    p, v = d["p"].astype(np.float64), d["v"] / 2.39
    p[:, 0] -= 0.10
    p[:, 2] += 0.5 * 9.81 * (np.clip(p[:, 0], 0, 9) / 18) ** 2  # the game bends the jet itself
    bins = np.linspace(-0.04, 3.1, 64)
    mid = (bins[1:] + bins[:-1]) / 2
    which = np.clip(np.digitize(p[:, 0], bins) - 1, 0, 62)
    n = np.maximum(np.bincount(which, minlength=63), 1)
    for a in (1, 2):
        m = np.bincount(which, p[:, a], 63) / n
        p[:, a] -= 0.93 * np.interp(p[:, 0], mid, m)
        s = np.sqrt(np.bincount(which, p[:, a] ** 2, 63) / n)
        fix = (0.0098 + 0.0085 * np.clip(mid, 0, 3)) / np.maximum(s, 1e-4)  # keep each slice's shape, steady its width
        p[:, a] *= 1.7 * np.interp(p[:, 0], mid, np.clip(fix, 0.45, 1.9))
    return p, v


def frame(k):
    rng = np.random.default_rng(1000 + k)
    p, v = particles(k)
    n = len(p)
    # ligaments
    t = rng.uniform(-0.5, 0.5, (n, KIDS))
    far = np.clip(p[:, 0], 0, 3)[:, None]
    long = rng.lognormal(0, 0.5, (n, 1)) * (0.05 + 0.03 * far)
    bend = rng.normal(0, 1, (2, n, 1)) * 0.0011 * (1 + 2 * far)
    lean = rng.normal(0, 1, (2, n, 1)) * 0.012 * (0.4 + far)
    x = p[:, :1] + t * long
    y = p[:, 1:2] + bend[0] * np.sin(5 * t + rng.uniform(0, 6, (n, 1))) + lean[0] * t * long
    z = p[:, 2:3] + bend[1] * np.sin(5 * t + rng.uniform(0, 6, (n, 1))) + lean[1] * t * long
    x, y, z = x.ravel(), y.ravel(), z.ravel()
    far = np.clip(x, 0, 3)
    x, y, z = (a.astype(np.float32) for a in (x, y, z))
    size = np.repeat(np.minimum(rng.lognormal(0, 0.9, n), 6), KIDS) * rng.lognormal(0, 0.5, n * KIDS)

    # turbulence: three scales, growing with distance
    age = np.clip(far / 1.2, 0, 1) ** 1.2
    side = np.zeros((len(x), 2))
    for cell, amp in (((0.34, 0.045, 0.045), 0.0080), ((0.17, 0.020, 0.020), 0.0082), ((0.075, 0.009, 0.009), 0.0050)):
        side += noise(x, y, z, cell, rng, 2) * (amp * (0.10 + 0.9 * age) * (0.7 + 0.35 * far))[:, None]
    slot = np.clip((x + 0.1) / 0.08, 0, 44).astype(int)  # the stream as a whole keeps flying straight
    for a in (0, 1):
        m = np.bincount(slot, side[:, a], 45) / np.maximum(np.bincount(slot, minlength=45), 1)
        side[:, a] -= 0.8 * np.interp(x, np.arange(45) * 0.08 - 0.06, m)
    # tongues torn off the surface, in bunches; the air holds them back
    r = np.hypot(y, z)
    rim = r / (0.024 + 0.013 * far)
    torn = noise(x, y, z, (0.26, 0.018, 0.018), rng) + 0.7 * noise(x, y, z, (0.08, 0.010, 0.010), rng)
    torn = np.clip(torn - 1.15 + 0.35 * np.clip(rim - 1, 0, 1), 0, 1.6) * smooth(far, 0.0, 1.4) * np.clip(rim, 0, 1.6)
    out = torn * (0.020 + 0.014 * far)
    y2 = y + side[:, 0] + y / (r + 0.004) * out
    z2 = z + side[:, 1] + z / (r + 0.004) * out
    # the finest spray, below the size of any strand
    puff = rng.exponential(1, len(x)) * (0.0013 + 0.0070 * far ** 1.3) * (0.25 + (rng.random(len(x)) < 0.35))
    y2, z2 = y2 + rng.normal(0, 1, len(x)) * puff, z2 + rng.normal(0, 1, len(x)) * puff
    x2 = x - 0.5 * out + rng.normal(0, 0.012, len(x)) * np.minimum(torn, 1)
    # ropes: water gathers in strands and leaves gaps
    ropes = 1.0 * noise(x, y, z, (0.30, 0.012, 0.012), rng) + 0.7 * noise(x, y, z, (0.12, 0.022, 0.022), rng)
    amp = 0.24 + 0.66 * age
    ropes = np.exp(amp * ropes - 0.75 * amp ** 2)
    size = size * np.minimum(ropes, 4)

    slope_y = v[:, 2].repeat(KIDS) / 7.5 * 0.5 + (z2 - z) / 0.55 + rng.normal(0, 0.010, len(x)) * (0.3 + far)
    thick = np.zeros((H, W))
    for s in range(SUB):
        u = (s + rng.random(len(x))) / SUB
        f = (u - 0.5) * SHUTTER
        thick += splat(x2 + f, z2 + f * slope_y, size / SUB)
    thick = blur(thick, 2.1, 0) / 5.5  # joins the steps of the shutter  # about 1 in the middle of the stream half way

    flow = blur(np.tile(thick.sum(0), (H, 1)), 16, 0)[:1]  # evens out most of the pulsing of the coarse simulation
    thick *= np.clip(flow[:, 200:1500].mean() / (flow + 1e-6), 0.5, 2.2) ** 0.75
    # loose drops: bright, hard, of very different sizes, most of them near the stream
    m = 2200
    dx = 3.0 * rng.beta(1.7, 1.1, m)
    wide = 0.022 + 0.030 * dx
    dr = wide * (0.7 + rng.exponential(0.5, m)) * 1.1
    dz = dr * np.cos(rng.uniform(0, 2 * np.pi, m))
    mass = np.minimum(rng.pareto(1.5, m) + 0.12, 6) * rng.uniform(0.3, 1, m)
    fat = mass > 1.8
    fly = SHUTTER * np.clip(rng.lognormal(-1.0, 0.5, m), 0.12, 0.9)
    sl = dz / np.maximum(dx, 0.5) * 0.8 + rng.normal(0, 0.03, m)
    drops = 0
    for sel, soft in ((~fat, 0.6), (fat, 0.95)):
        lay = np.zeros((H, W))
        for s in range(40):
            u = (s + rng.random(m)) / 40 - 0.5
            lay += splat((dx + u * fly)[sel], (dz + u * fly * sl)[sel], (mass / fly * SHUTTER / 40)[sel])
        drops = drops + blur(lay, soft, soft) * soft * 0.75

    # mist
    mist = blur(thick, 22, 14)
    body = blur(thick, 26, 4.5)
    xs = (np.arange(W) + 0.5) / PX
    d = np.clip(xs / 3, 0, 1)
    t = 0.86 * blur(thick, 0.6, 0.6) + 0.14 * blur(thick, 2.5, 2.2)
    total = 1.25 * t + (0.24 * mist + 0.30 * body) * np.clip(d * 2.5, 0, 1) + drops
    alpha = 1 - np.exp(-total)
    alpha = np.where(alpha > 0, alpha, 0) * 0.97

    # light from above, a little lost inside; strands catch it, gaps between them are darker
    b1, b2 = blur(t, 2.0, 1.2), blur(t, 14, 7)
    relief = np.clip((b1 - b2) / (0.25 + b2), -1, 1.5)
    tilt = np.clip((b1 - np.roll(b1, 3, 0)) / (0.3 + b1), -1, 1)
    above = np.cumsum(b2, 0) / 40
    shade = 0.58 + 0.16 * np.exp(-above) + 0.24 * relief + 0.20 * tilt + 0.25 * (1 - np.exp(-drops))
    shade = np.clip(shade, 0, 1)

    ys = (np.arange(H) + 0.5) / H
    alpha *= smooth(ys, 0, 0.12)[:, None] * smooth(1 - ys, 0, 0.12)[:, None] * (1 - smooth(xs, 2.45, 2.98))[None]
    return alpha, shade


def to8(f):
    a, s = f
    o = np.zeros((H, W, 3), np.uint8)
    o[..., 0], o[..., 1] = np.round(a * 255), np.round(s * 255)
    return o


if __name__ == "__main__":
    if sys.argv[1:2] == ["part"]:  # a slice of the frames, kept in _part_XX.png for a later full run
        ks = range(int(sys.argv[2]), int(sys.argv[3]))
        with ThreadPoolExecutor(3) as ex:
            for k, f in zip(ks, ex.map(frame, ks)):
                Image.fromarray(to8(f)).save(TMP / f"_part_{k:02d}.png")
        sys.exit()
    pick = [int(a) for a in sys.argv[1:]]
    with ThreadPoolExecutor(3) as ex:
        def get(k):
            f = TMP / f"_part_{k:02d}.png"
            return np.asarray(Image.open(f)) if not pick and f.exists() else to8(frame(k))
        cells = list(ex.map(get, pick or range(16)))
    if pick:
        Image.fromarray(np.vstack([np.vstack([c[..., [0, 0, 0]], c[..., [1, 1, 1]]]) for c in cells[:2]])).save(TMP / "_raw.png")
    else:
        Image.fromarray(np.vstack(cells)).save(OUT / "T_FilmJet.png")
