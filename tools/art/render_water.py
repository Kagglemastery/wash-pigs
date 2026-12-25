"""Film the simulated water into looping sprite sheets. Run with: python tools/art/render_water.py [hit_res] [jet_res]   (after sim_water.py)

Water torn up by air is white because light scatters between the drops. So each particle is drawn as a short streak over the
shutter time, the streaks add up to a thickness, and the thickness gives opacity. Light falls from above and fades with depth.
T_WaterJet.png  1x16 frames, each 2048x256: 3.0 m of jet along +X, 0.375 m high. R opacity, G light and shade
T_WaterHit.png  8x4 frames of 512: rows 1-2 look down on the struck surface, rows 3-4 look along it with the surface normal up.
                The impact is at the center of the top views and at 1/4 height of the side views. 1.0 m across.
"""
import pathlib, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[2]
hit_res, jet_res = (sys.argv[1:] + ["150", "400"][len(sys.argv) - 1:])[:2]
UNIT = 18.0 / 2.39  # Mantaflow's stored velocity to m/s
SUB = 40


def load(name, res, frame):
    z = np.load(ROOT / f"Saved/Sim/{name}_{res}/p_{frame:04d}.npz")
    return z["p"], z["v"] * UNIT


def blur(a, s):
    r = max(1, int(3 * s))
    k = np.exp(-np.arange(-r, r + 1) ** 2 / (2 * s * s))
    k /= k.sum()
    a = np.apply_along_axis(np.convolve, 0, a, k, "same")
    return np.apply_along_axis(np.convolve, 1, a, k, "same")


def splat(x, y, weight, w, h):
    """Bilinear, additive."""
    x, y = x - 0.5, y - 0.5
    i, j = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = x - i, y - j
    out = np.zeros(w * h)
    for di, dj, k in ((0, 0, (1 - fx) * (1 - fy)), (1, 0, fx * (1 - fy)), (0, 1, (1 - fx) * fy), (1, 1, fx * fy)):
        a, b = i + di, j + dj
        ok = (a >= 0) & (a < w) & (b >= 0) & (b < h)
        out += np.bincount((b[ok] * w + a[ok]), (k * weight)[ok], w * h)
    return out.reshape(h, w)


def lumps(q, seed):
    """Smooth random field at points q (in cells), about -1..1. Air tears a jet into ropes and gaps finer than the grid holds."""
    g = np.random.default_rng(seed).normal(0, 1, (64, 64, 64))
    i = np.floor(q).astype(int)
    f = q - i
    f = f * f * (3 - 2 * f)
    out = 0
    for c in range(8):
        d = np.array((c & 1, c >> 1 & 1, c >> 2))
        k = np.where(d, f, 1 - f).prod(1)
        a = (i + d) & 63
        out = out + k * g[a[:, 0], a[:, 1], a[:, 2]]
    return out


def film(p, v, right, up, origin, scale, w, h, shutter, gain, seed, loose, weight=1.0):
    """right, up: view axes. origin: the world point at the left bottom corner. scale: pixels per meter.
    loose: how far (m) the air has scattered the fine drops of each particle. The grid cannot resolve them."""
    rng = np.random.default_rng(seed)
    m = len(p)
    size = np.minimum(rng.lognormal(0, 1.1, m), 7) * weight
    apart = rng.normal(0, 1, (m, 3)) * rng.exponential(1, (m, 1))
    thick = np.zeros((h, w))
    for k in range(SUB):
        u = (k + rng.random((m, 1))) / SUB
        s = np.where(u < 0.5, np.sqrt(2 * u) - 1, 1 - np.sqrt(np.maximum(2 - 2 * u, 0))) * 0.85  # a soft shutter: streaks fade at both ends
        q = p + v * shutter * s - origin + apart * loose[:, None]
        thick += splat(q @ right * scale, h - q @ up * scale, size / SUB, w, h)
    fine, soft = blur(thick, 0.8), blur(thick, 5.0)
    t = gain * (0.75 * fine + 0.25 * soft)
    alpha = 1 - np.exp(-t)
    above = np.cumsum(soft, 0) * gain
    bump = blur(thick, 1.6) * gain
    lit = np.clip(0.5 + 0.9 * (bump - np.roll(bump, 3, 0)) / (0.35 + bump), 0, 1)  # upper edges of clumps catch the light
    shade = 0.45 + 0.30 * np.exp(-above / (above.max() * 0.45 + 1e-6)) + 0.45 * (lit - 0.5) + 0.12 * (1 - np.exp(-fine * gain))
    return alpha, np.clip(shade, 0, 1)


def pack(cells, cols, name):
    h, w = cells[0][0].shape
    rows = -(-len(cells) // cols)
    sheet = np.zeros((rows * h, cols * w, 3), np.uint8)
    for i, (a, s) in enumerate(cells):
        r, c = divmod(i, cols)
        sheet[r * h:(r + 1) * h, c * w:(c + 1) * w, 0] = a * 255
        sheet[r * h:(r + 1) * h, c * w:(c + 1) * w, 1] = s * 255
    Image.fromarray(sheet).save(ROOT / "SourceArt/textures" / name)
    print("SAVED", name, sheet.shape)


X, Y, Z = np.eye(3)


def jet(k):
    p, v = load("jet", jet_res, 55 + 2 * k)
    p, v = p - (0.10, 0, 0), v
    p[:, 2] += 0.5 * 9.81 * (np.clip(p[:, 0], 0, 9) / 18) ** 2  # the game bends the jet itself
    keep = p[:, 0] < 3.0
    p, v = p[keep], v[keep]
    # Air entrained at the nozzle swells the stream to about twice the width of the solid water.
    # The coarse grid makes the whole stream snake. A real one flies straight and only its surface tears, so most of that is taken out.
    bins = np.linspace(0, 3.0, 61)
    which = np.clip(np.digitize(p[:, 0], bins) - 1, 0, 59)
    count = np.maximum(np.bincount(which, minlength=60), 1)
    for axis in (1, 2):
        middle = np.bincount(which, p[:, axis], 60) / count
        p[:, axis] = (p[:, axis] - 0.88 * np.interp(p[:, 0], (bins[1:] + bins[:-1]) / 2, middle)) * 1.7
    p, v = np.tile(p, (3, 1)), np.tile(v, (3, 1))
    far = np.clip(p[:, 0] / 1.6, 0, 1)
    ropes = lumps(p / (0.16, 0.011, 0.011), 50 + k) + 0.9 * lumps(p / (0.26, 0.05, 0.05), 90 + k)
    ropes = np.exp((0.55 + 0.75 * far) * ropes) / np.exp((0.55 + 0.75 * far) ** 2 * 0.45)
    ropes = np.minimum(ropes, 3)
    a, s = film(p, v, X, Z, np.array((0, 0, -0.1875)), 2048 / 3.0, 2048, 256, 1 / 170, 0.62, k, 0.003 + 0.012 * p[:, 0], ropes)
    return a, s


def edge(n=512, soft=0.10):
    c = np.abs((np.arange(n) + 0.5) / n * 2 - 1)
    f = np.clip((1 - c) / soft, 0, 1)
    f = f * f * (3 - 2 * f)
    return f[None] * f[:, None]


def hit(k):
    p, v = load("hit", hit_res, 27 + 2 * (k % 16))
    # The jet itself is drawn separately: leave out water still on its way in.
    way = np.array((np.sin(np.radians(40)), 0, -np.cos(np.radians(40))))
    speed = np.linalg.norm(v, axis=1) + 1e-6
    along = (v @ way) / speed
    off = np.linalg.norm(p - np.outer(p @ way, way), axis=1)
    coming = (along > 0.93) & (off < 0.07) & (p @ way < -0.01)
    p, v = p[~coming], v[~coming]
    # The simulated flank is smooth. Bristles and folds break the sheet and throw part of it off the skin, most of it near the strike.
    rng = np.random.default_rng(100 + k % 16)
    p, v = np.tile(p, (2, 1)), np.tile(v, (2, 1))
    r = np.hypot(p[:, 0], p[:, 1])
    up = rng.random(len(p)) < 0.60 * np.exp(-r / 0.22)
    lift = rng.exponential(1, len(p)) * up
    way_out = np.arctan2(p[:, 1], p[:, 0]) * 3
    lift *= 0.55 + 0.45 * np.sin(way_out * 2 + k % 16 * 1.7) * np.cos(way_out * 3.1 + k % 16)  # it leaves in tongues, not as a ring
    p[:, 2] += lift * (0.035 + 0.35 * r)
    v[:, 2] += lift * 3.0
    p[:, 0] -= up * lift * 0.05
    v[up, :2] *= 0.6
    weight = np.where(up, 1.5, 1.0) * np.exp(-(r / 0.23) ** 2)
    # Drops flung clear of the strike, in strands: each strand shares a direction, and its drops left at different moments.
    n, ways = 1900, 46
    way_ = rng.integers(0, ways, n)
    turn = np.where(rng.random(ways) < 0.6, rng.normal(0, 0.9, ways), rng.uniform(-np.pi, np.pi, ways))[way_] + rng.normal(0, 0.07, n)
    rise = (rng.beta(1.6, 1.8, ways) * 1.35)[way_] + rng.normal(0, 0.06, n)
    fast = (rng.uniform(2.5, 8.0, ways))[way_] * rng.uniform(0.75, 1.15, n)
    vd = np.stack([np.cos(turn) * np.cos(rise), np.sin(turn) * np.cos(rise), np.abs(np.sin(rise))], 1) * fast[:, None]
    pd = vd * rng.beta(1.0, 1.7, n)[:, None] * 0.075 + (rng.normal(0, 1, (ways, 3)) * (0.030, 0.026, 0.004) + (0.02, 0, 0))[way_]
    big = np.minimum(rng.pareto(1.5, n) + 0.6, 9) * 7 * rng.uniform(0.3, 1, n)
    p, v = np.concatenate([p, np.repeat(pd, 5, 0) + rng.normal(0, 0.0016, (5 * n, 3))]), np.concatenate([v, np.repeat(vd, 5, 0)])
    weight = np.concatenate([weight, np.repeat(big, 5) / 5])
    fine = np.concatenate([0.002 + 0.03 * np.linalg.norm(p[:-5 * n], axis=1), np.zeros(5 * n)])
    if k < 16:
        a, s = film(p, v, X, Y, np.array((-0.5, -0.5, 0)), 512, 512, 512, 1 / 260, 0.30, k, fine, weight)
    else:
        a, s = film(p, v, X, Z, np.array((-0.5, 0, -0.25)), 512, 512, 512, 1 / 260, 0.30, k, fine, weight)
    return a * edge(), s


if __name__ == "__main__":
    with ThreadPoolExecutor(8) as ex:
        a, b = ex.map(jet, range(16)), ex.map(hit, range(32))
        pack(list(a), 1, "T_WaterJet.png")
        pack(list(b), 8, "T_WaterHit.png")
