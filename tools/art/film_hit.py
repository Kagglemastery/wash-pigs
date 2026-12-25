"""Hit film: the burst where the hose strikes skin. python film_hit.py            -> T_FilmHit.png
     In pieces: python film_hit.py part 0 1 2 ... then python film_hit.py pack
One set of 3D points per burst (meters, impact at 0, skin normal +Z, jet travels along +X), filmed from above and from the side:
  sheet    the simulated particles running off along the skin, torn into fingers and holes
  core     dense churned foam at the contact
  tongues  the rebound off the bristles: torn sheets, ligaments that bead up, child drops, fine spray, all flung ballistically
A point carries: position, velocity, optical depth at its middle, radius, brightness. Streak length and faintness follow from its speed.
Out: 4096x2048, 8x4 cells of 512. Rows 1-2 from above, rows 3-4 the same 16 bursts from the side. R alpha, G shade.
"""
import pathlib, sys
import numpy as np
from concurrent.futures import ThreadPoolExecutor
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[2]
SIM = ROOT / "Saved/Sim/hit_150"
TMP = ROOT / "Saved/Sim/film_hit"
N, SS = 512, 2                       # cell size, supersampling
SHUTTER, SUB = 1 / 150, 26
JET_SPEED = 18.0
WAY = np.array((np.sin(np.radians(40)), 0, -np.cos(np.radians(40))))
SIGMAS = np.array((0.42, 0.62, 0.9, 1.35, 2.1, 3.3, 5.5, 9.0)) / 512  # drawn radii, meters


def smooth(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def noise(q, seed):
    """Smooth random field at points q (n,3) in cells, about -1..1."""
    g = np.random.default_rng(seed).normal(0, 1, (32, 32, 32))
    i = np.floor(q).astype(int)
    f = q - i
    f = f * f * (3 - 2 * f)
    out = 0
    for c in range(8):
        d = np.array((c & 1, c >> 1 & 1, c >> 2))
        a = (i + d) & 31
        out = out + np.where(d, f, 1 - f).prod(1) * g[a[:, 0], a[:, 1], a[:, 2]]
    return out


def sheet(k, rng):
    z = np.load(SIM / f"p_{27 + 2 * k:04d}.npz")
    p, v = z["p"].astype(float), z["v"].astype(float)
    speed = np.linalg.norm(v, axis=1) + 1e-6
    along = (v @ WAY) / speed
    off = np.linalg.norm(p - np.outer(p @ WAY, WAY), axis=1)
    coming = (along > 0.93) & (off < 0.07) & (p @ WAY < -0.01)
    v *= JET_SPEED / np.median(speed[coming])
    p, v = p[~coming], v[~coming]
    p, v = np.tile(p, (2, 1)), np.tile(v, (2, 1))
    n = len(p)
    r = np.hypot(p[:, 0], p[:, 1]) + 1e-6
    a = np.arctan2(p[:, 1], p[:, 0])
    # Fingers: noise that is long along the flow and narrow across it. Water is pulled from the gaps to the ridges.
    c, s = np.cos(a), np.sin(a)
    def finger(turn, reach, seed):
        a2 = a + 0.25 * noise(np.stack([c * 3, s * 3, r / 0.05], 1), seed + 7)
        return noise(np.stack([np.cos(a2) * turn, np.sin(a2) * turn, r / reach], 1), seed)
    big, mid, fine = finger(2.6, 0.16, 1000 + k), finger(8, 0.07, 2000 + k), finger(22, 0.045, 3000 + k)
    holes = noise(p / 0.017, 4000 + k) + 0.9 * noise(p / 0.0075, 4500 + k)
    d = 0.9 * big + 0.8 * mid + 0.55 * fine + 0.35 * holes
    torn = smooth(r, 0.02, 0.12)
    reach = 0.19 + 0.07 * big + 0.03 * mid + 0.05 * c
    w = np.exp(1.9 * torn * (d - 0.75)) * np.exp(-(r / np.maximum(reach, 0.05)) ** 2)
    w *= smooth(d, -0.5, 0.6) * torn + 1 - torn
    p = p + rng.normal(0, 1, (n, 3)) * (0.0012 + 0.010 * r)[:, None]
    p[:, 2] += rng.exponential(1, n) * 0.05 * r * smooth(big, -0.3, 1.0)  # ridges stand up off the skin
    v = v * 0.5
    w = w / (1 + w * (0.25 + 1.0 * smooth(r, 0.10, 0.28)))  # far out only a thin torn film is left, never a lump
    w *= np.exp(0.9 * smooth(r, 0.08, 0.25) * (holes - 0.6))
    keep = w > 0.03
    m = keep.sum()
    size = rng.lognormal(0, 0.9, m)
    return p[keep], v[keep], 0.088 * w[keep] * size, np.where(rng.random(m) < 0.8, 0.0012, 0.0022), np.clip(0.46 + 0.17 * d[keep], 0.15, 0.85)


def core(k, rng):
    n = 11000
    p = rng.normal(0, 1, (n, 3)) * (0.021, 0.018, 0.013) + (0.006, 0, 0.008)
    p[:, 2] = np.where(p[:, 2] < 0, -0.45 * p[:, 2], p[:, 2])
    d = noise(p / 0.012, 5000 + k) + 0.7 * noise(p / 0.006, 6000 + k)
    v = p / 0.03 * 2.0 + rng.normal(0, 1.2, (n, 3))
    return p, v, 0.10 * np.exp(1.1 * d), np.full(n, 0.0014), np.clip(0.80 + 0.20 * d, 0.3, 1)


def fly(start, v0, age, drag):
    """Thrown at v0, slowed by the air, pulled down."""
    e = np.exp(-drag * age)[:, None]
    p = start + v0 * (1 - e) / drag[:, None]
    p[:, 2] -= 4.9 * age ** 2
    v = v0 * e
    v[:, 2] -= 9.81 * age
    return p, v


def heading(turn, rise):
    return np.stack([np.cos(turn) * np.cos(rise), np.sin(turn) * np.cos(rise), np.sin(rise)], 1)


def tongues(k, rng):
    out = []
    def add(p, v, tau, rad, b):
        # Churning air bends the paths: neighbors drift together, so strands wander and clump instead of pointing at one center.
        far = np.linalg.norm(p, axis=1)[:, None]
        gust = np.stack([noise(p / 0.07, 9100 + k + 40 * i) + 0.7 * noise(p / 0.028, 9400 + k + 40 * i) for i in range(3)], 1)
        p = p + gust * np.minimum(0.16 * far, 0.022)
        v = v + gust * 1.5 * smooth(far, 0.01, 0.10)
        p = np.concatenate([p[:, :2], np.abs(p[:, 2:])], 1)
        out.append((p, v, np.broadcast_to(tau, len(p)), np.broadcast_to(rad, len(p)), np.broadcast_to(b, len(p))))
    T = rng.integers(10, 15)
    turn = np.where(rng.random(T) < 0.62, rng.normal(0, 0.95, T), rng.uniform(-np.pi, np.pi, T))
    rise = np.clip(rng.normal(0.90, 0.30, T), 0.3, 1.45)
    speed = rng.lognormal(np.log(7.5), 0.33, T)
    mass = rng.lognormal(0, 0.6, T)
    mass /= mass.mean()
    wide = rng.uniform(0.09, 0.30, T)
    root = rng.normal(0, 1, (T, 3)) * (0.027, 0.025, 0.004) + (0.014, 0, 0.006)

    def pick(n, spread=1.0):
        t = rng.choice(T, n, p=mass / mass.sum())
        th, ri = turn[t] + rng.normal(0, 1, n) * wide[t] * spread / np.maximum(np.cos(rise[t]), 0.35), rise[t] + rng.normal(0, 1, n) * wide[t] * spread
        ri = np.where(ri < 0.04, 0.08 - ri, ri)
        return t, heading(th, ri)

    # Ligaments: stretched threads, thick at the root, beading and breaking toward the tip
    n, m = 230, 60
    t, h = pick(n)
    v0 = h * (speed[t] * rng.uniform(0.35, 1.25, n))[:, None]
    age = rng.beta(1.1, 2.0, n) * 0.030 + 0.002
    long_ = rng.uniform(0.15, 0.75, n)
    side = np.cross(h, rng.normal(0, 1, (n, 3)))
    side /= np.linalg.norm(side, axis=1)[:, None]
    fat = np.minimum(rng.lognormal(np.log(0.0010), 0.5, n), 0.0034)
    s = np.sort(rng.random((n, m)), 1)
    vv = (v0[:, None] * (1 - long_[:, None, None] * s[..., None])).reshape(-1, 3)
    ph = rng.uniform(0, 6.28, (n, 3, 1))
    bend = (np.sin(s * 5 + ph[:, 0]) * 0.0055 + np.sin(s * 13 + ph[:, 1]) * 0.0022) * rng.uniform(0.3, 1.8, (n, 1))
    bead = np.clip(0.55 + 0.75 * np.sin(s * rng.uniform(14, 40, (n, 1)) + ph[:, 2]) + 0.4 * rng.normal(0, 1, (n, m)), 0, 1.6)
    p, v = fly(np.repeat(root[t], m, 0) + rng.normal(0, 0.006, (n, 1, 3)).repeat(m, 1).reshape(-1, 3), vv, np.repeat(age, m), np.full(n * m, 2.0))
    p += (bend[..., None] * side[:, None]).reshape(-1, 3)
    add(p, v, 0.80 * bead.ravel(), np.repeat(fat, m) * (0.6 + 0.5 * bead.ravel()), np.repeat(rng.uniform(0.45, 1.0, n), m))

    # Torn sheets: webs between the threads near the root
    n = 26000
    t, h = pick(n, 0.9)
    q = rng.beta(1.0, 2.0, n)
    p, v = fly(root[t] + rng.normal(0, 0.005, (n, 3)), h * (speed[t] * rng.uniform(0.7, 1.1, n))[:, None], q * 0.032, np.full(n, 3.0))
    d = noise(h * 9 + (t * 5.3)[:, None], 7000 + k) + 0.8 * noise(h * 26 + (t * 5.3)[:, None], 7500 + k) + 0.6 * noise(p / 0.012, 8000 + k)
    add(p, v * 0.8, 0.036 * np.exp(1.35 * d) * smooth(d, -0.2, 1.0) * (1 - q), 0.0011, np.clip(0.55 + 0.22 * d, 0.15, 1))

    # Drops: heavy-tailed sizes. Most stay near, the big ones carry far.
    n = 3400
    t, h = pick(n, 1.7)
    loose = rng.random(n) < 0.22
    h[loose] = heading(rng.uniform(-np.pi, np.pi, loose.sum()), np.arcsin(rng.uniform(0.03, 1, loose.sum())))
    rad = np.minimum(0.00055 * (1 + rng.pareto(2.6, n)), 0.0042)
    p, v = fly(root[t] + rng.normal(0, 0.008, (n, 3)), h * (speed[t] * rng.lognormal(0, 0.38, n))[:, None], rng.beta(0.9, 2.3, n) * 0.15, 0.0025 / rad)
    b = np.clip(rng.normal(0.78, 0.22, n), 0.2, 1)
    for _ in range(3):   # a wobbling drop is not a disc
        j = rng.normal(0, 0.55, (n, 3)) * rad[:, None]
        add(p + j, v, 2.2 * rng.uniform(0.3, 1, n), rad * rng.uniform(0.55, 0.9, n), b)

    # Spray: too fine to see one by one, follows the tongues and thins out in wisps
    n = 42000
    t, h = pick(n, 1.5)
    p, v = fly(root[t], h * (speed[t] * rng.lognormal(-0.1, 0.4, n))[:, None], rng.beta(1.0, 2.0, n) * 0.11, np.full(n, 9.0))
    p += rng.normal(0, 1, (n, 3)) * 0.05 * np.linalg.norm(p, axis=1)[:, None]
    d = noise(p / 0.05, 8500 + k) + 0.8 * noise(p / 0.020, 9000 + k)
    add(p, v, 0.030 * np.exp(1.25 * d), np.where(rng.random(n) < 0.70, 0.0011, 0.007), 0.68)
    return [np.concatenate(c) for c in zip(*out)]


def burst(k):
    rng = np.random.default_rng(100 + k)
    film_ = sheet(k, rng)
    pts = [np.concatenate(c) for c in zip(film_, core(k, rng), tongues(k, rng))]
    q = pts[0]
    q[:, 2] += (0.009 * noise(np.stack([q[:, 0] / 0.030, q[:, 1] / 0.030, 0 * q[:, 0]], 1), 9900 + k) - 0.004) * np.exp(-q[:, 2].clip(0) / 0.03)
    q[:, 2] -= 0.10 * (q[:, 0] ** 2 + q[:, 1] ** 2) / 0.2 * np.exp(-q[:, 2].clip(0) / 0.05) * (np.arange(len(q)) >= len(film_[0]))  # the back of a pig curves away
    return pts + [np.arange(len(pts[0])) < len(film_[0])]


def splat(x, y, weights, n):
    """Nearest pixel, additive. Every point is blurred by its own radius afterward, so nothing finer is needed."""
    a, b = np.floor(x).astype(np.int32), np.floor(y).astype(np.int32)
    ok = np.flatnonzero((a >= 0) & (a < n) & (b >= 0) & (b < n))
    at = b[ok] * n + a[ok]
    return [np.bincount(at, w[ok], n * n).reshape(n, n) for w in weights]


def gauss(a, sigma):
    f = np.exp(-2 * (np.pi * sigma * np.fft.fftfreq(a.shape[0])) ** 2)
    g = np.exp(-2 * (np.pi * sigma * np.fft.rfftfreq(a.shape[1])) ** 2)
    return np.fft.irfft2(np.fft.rfft2(a) * f[:, None] * g, a.shape)


def film(pts, side, seed):
    p, v, tau, rad, b, cling = pts
    tau = tau * np.where(cling, 0.12, 1) if side else tau
    rng = np.random.default_rng(seed)
    n, scale = N * SS, N * SS / 1.0
    up, low = (2, -0.25) if side else (1, -0.5)
    which = np.abs(np.log(rad[:, None] / SIGMAS)).argmin(1)
    T, B = np.zeros((n, n)), np.zeros((n, n))
    for i in np.unique(which):
        o = np.flatnonzero(which == i)
        sg = SIGMAS[i] * scale
        w = tau[o] * 2 * np.pi * sg ** 2 / SUB
        wb = w * b[o]
        t, l = np.zeros((n, n)), np.zeros((n, n))
        for j in range(SUB):
            u = (j + rng.random(len(o))) / SUB
            s = np.where(u < 0.5, np.sqrt(2 * u) - 1, 1 - np.sqrt(np.maximum(2 - 2 * u, 0))) * 0.8 * SHUTTER
            x, y = (p[o, 0] + v[o, 0] * s + 0.5) * scale, n - (p[o, up] + v[o, up] * s - low) * scale
            dt, dl = splat(x, y, (w, wb), n)
            t += dt
            l += dl
        T += gauss(t, sg)
        B += gauss(l, sg)
    T, B = np.maximum(T, 0), np.maximum(B, 0)
    alpha = 1 - np.exp(-T)
    # Light comes from above: the upper edge of every clump is bright, its underside and the gaps behind are gray.
    a1, a2 = gauss(alpha, 1.6 * SS), gauss(alpha, 5 * SS)
    lit = (a1 - np.roll(a1, 3 * SS, 0)) * 1.3 + (a2 - np.roll(a2, 9 * SS, 0)) * 0.7
    L = np.log1p(T)  # strands stay readable where they pile up: thick ones bright, the gaps between them gray
    strands = 0.36 * (gauss(L, 0.6 * SS) - gauss(L, 5 * SS)) + 0.16 * (gauss(L, 2 * SS) - gauss(L, 14 * SS))
    middle = np.exp(-(((np.arange(n) + 0.5) / scale - 0.51) ** 2 + ((n - np.arange(n)[:, None]) / scale + low - 0.02) ** 2) / (2 * 0.045 ** 2))
    G = np.clip(B / (T + 1e-6) - 0.14 + 0.20 * middle + lit * 0.4 + strands, 0.30, 1)
    alpha = gauss(alpha, 0.45 * SS) * 0.97
    pool = lambda q: q.reshape(N, SS, N, SS).mean((1, 3))
    a = pool(alpha)
    g = pool(alpha * G) / (a + 1e-6)
    g = np.where(a < 0.004, 0.7, g)
    c = np.abs((np.arange(N) + 0.5) / N * 2 - 1)
    f = smooth(1 - c, 0.01, 0.20)
    return np.clip(a * f[None] * f[:, None], 0, 1), np.clip(g, 0, 1)


def shot(k):
    pts = burst(k)
    return film(pts, False, k), film(pts, True, k)


if __name__ == "__main__":
    TMP.mkdir(exist_ok=True)
    sheet_only = sys.argv[1:2] == ["pack"]
    todo = [] if sheet_only else [int(i) for i in sys.argv[2:]] if sys.argv[1:2] == ["part"] else range(16)
    with ThreadPoolExecutor(3) as ex:
        for k, s in zip(todo, ex.map(shot, todo)):
            np.save(TMP / f"burst_{k:02d}.npy", np.array(s))
    if sys.argv[1:2] == ["part"]:
        sys.exit()
    shots = [np.load(TMP / f"burst_{k:02d}.npy") for k in range(16)]
    g = (np.arange(N) + 0.5) / N - 0.5
    round_ = 1 - smooth(np.hypot(g[None], g[:, None]), 0.33, 0.5)  # the frame must never show as a box
    for s in shots:
        s[:, 0] *= round_
    cells = [s[0] for s in shots] + [s[1] for s in shots]
    S = np.zeros((4 * N, 8 * N, 3), np.uint8)
    for i, (a, g) in enumerate(cells):
        r, c = divmod(i, 8)
        S[r * N:(r + 1) * N, c * N:(c + 1) * N, 0] = np.round(a * 255)
        S[r * N:(r + 1) * N, c * N:(c + 1) * N, 1] = np.round(g * 255)
    Image.fromarray(S).save(ROOT / "SourceArt/textures/T_FilmHit.png")
