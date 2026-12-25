"""Body sculpt for the wash pig: everything behind the head (y > -0.50), the legs and the tail.

shape(p, e)    silhouette on the 33k mesh, after pig_shape.reshape()
detail(p, n)   folds, wrinkles and skin crepe as displacement along the normal, for the baked normal map
variant(p, k)  three individuals from the same mesh, applied after shape()
"""
import numpy as np


def ss(v, a, b):
    t = np.clip((v - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def window(v, a, b, c, d):
    """0 before a, 1 from b to c, 0 after d."""
    return ss(v, a, b) * (1 - ss(v, c, d))


def relax(p, e, w, n):
    deg = np.maximum(np.bincount(e.ravel(), minlength=len(p)), 1)[:, None]
    i, j = np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]]
    w = w[:, None]
    for _ in range(n):
        s = np.stack([np.bincount(i, p[j, k], len(p)) for k in range(3)], 1)
        p = p + w * (s / deg - p)
    return p


def spread(v, e, n):
    """Blur a per-vertex value over the mesh."""
    return relax(np.repeat(v[:, None], 3, 1), e, np.full(len(v), 0.6), n)[:, 0]


def reach(p, e, sources, limit):
    d = np.full(len(p), np.inf)
    d[sources] = 0
    l = np.linalg.norm(p[e[:, 0]] - p[e[:, 1]], axis=1)
    while True:
        n = d.copy()
        np.minimum.at(n, e[:, 1], d[e[:, 0]] + l)
        np.minimum.at(n, e[:, 0], d[e[:, 1]] + l)
        n[n > limit] = np.inf
        if np.array_equal(n, d):
            return d
        d = n


def push(p, c, r, move, power=1.0):
    """Move brush with a Gaussian ellipsoid falloff, mirrored in x."""
    q = np.stack([np.abs(p[:, 0]), p[:, 1], p[:, 2]], 1)
    f = np.exp(-(((q - c) / r) ** 2).sum(1) ** power)
    m = np.outer(f, move)
    m[:, 0] *= np.tanh(p[:, 0] / 0.01)
    return p + m


# Rear: the hams, rump and thighs as blended ellipsoids

def ellipsoid(q, c, r):
    v = (q - np.array(c)) / np.array(r)
    k0 = np.linalg.norm(v, axis=1)
    k1 = np.linalg.norm(v / np.array(r), axis=1) + 1e-9
    return k0 * (k0 - 1) / k1


def limb(q, a, b, ra, rb):
    a, b = np.array(a), np.array(b)
    ab = b - a
    t = np.clip((q - a) @ ab / (ab @ ab), 0, 1)
    return np.linalg.norm(q - a - np.outer(t, ab), axis=1) - (ra + (rb - ra) * t * t * (3 - 2 * t))


def smin(a, b, k):
    h = np.maximum(k - np.abs(a - b), 0) / k
    return np.minimum(a, b) - h * h * k * 0.25


def hind_field(p):
    q = np.stack([np.abs(p[:, 0]), p[:, 1], p[:, 2]], 1)
    o = p.copy()
    o[:, 0] = -q[:, 0]  # the other side, so the cleft stays a soft valley
    def side(v):
        d = ellipsoid(v, (0.112, 0.425, 0.530), (0.130, 0.222, 0.215))
        return smin(d, limb(v, (0.118, 0.470, 0.420), (0.112, 0.490, 0.270), 0.100, 0.052), 0.07)
    d = smin(side(q), side(o), 0.014)
    d = smin(d, ellipsoid(q, (0, 0.360, 0.625), (0.200, 0.285, 0.225)), 0.05)
    return d + 0.013 * np.exp(-(q[:, 0] / 0.016) ** 2) * window(q[:, 2], 0.40, 0.48, 0.60, 0.70) * ss(q[:, 1], 0.45, 0.55)


def to_field(p, w, field, steps=1):
    for _ in range(steps):
        h = 1e-3
        g = np.stack([field(p + h * a) - field(p - h * a) for a in np.eye(3)], 1) / (2 * h)
        g /= np.maximum((g * g).sum(1, keepdims=True), 0.25)
        p = p - (w * np.clip(field(p), -0.03, 0.03))[:, None] * g
    return p


def rear(p, e, tail):
    x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
    w = ss(y, 0.40, 0.54) * window(z, 0.27, 0.35, 0.66, 0.74) * (1 - tail)
    w = np.maximum(w, ss(y, 0.36, 0.44) * window(z, 0.30, 0.34, 0.42, 0.48) * (1 - ss(x, 0.06, 0.12)))
    w = spread(w, e, 8) * (1 - tail)
    for i in range(14):
        p = relax(p, e, 0.7 * w, 6 if i < 10 else 1)
        p = to_field(p, w, hind_field, 2)
    # Let the hip and loin flow into the new ham.
    x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
    w = window(y, 0.20, 0.32, 0.56, 0.64) * ss(z, 0.44, 0.66) * ss(x, 0.05, 0.10) * (1 - tail)
    return relax(p, e, 0.6 * w, 45)


def fair(p, e, w, n):
    """Smooth without shrinking (Taubin)."""
    for _ in range(n):
        p = relax(p, e, 0.55 * w, 1)
        p = relax(p, e, -0.57 * w, 1)
    return p


def trunk(p, e):
    x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
    # Scan noise on the shoulder and flank.
    w = window(y, -0.50, -0.42, 0.30, 0.42) * ss(z, 0.36, 0.44)
    p = relax(p, e, 0.5 * w, 10)
    p = fair(p, e, w, 30)
    # A long level back that slopes away over the rump.
    want = ([-0.50, -0.40, -0.30, -0.10, 0.10, 0.25, 0.35, 0.42, 0.48, 0.54], [0.836, 0.854, 0.865, 0.878, 0.886, 0.884, 0.871, 0.849, 0.822, 0.789])
    x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
    bins = np.arange(-0.52, 0.56, 0.02)
    top = np.array([z[np.abs(y - b) < 0.012].max() for b in bins])
    fit = np.polynomial.Polynomial.fit(bins, np.interp(bins, *want) - top, 7)
    lift = fit(np.clip(y, -0.52, 0.54))
    p[:, 2] += lift * ss(z, 0.55, 0.84) * ss(y, -0.50, -0.42) * (1 - ss(y, 0.46, 0.54))
    # Loin muscles either side of a shallow groove.
    x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
    up = ss(z, 0.70, 0.80) * window(y, -0.34, -0.05, 0.28, 0.52)
    p[:, 2] += up * (0.0045 * np.exp(-((x - 0.085) / 0.050) ** 2) - 0.0048 * np.exp(-(x / 0.030) ** 2))
    for c, r, m in (
        ((0.165, -0.350, 0.655), (0.080, 0.075, 0.120), (0.014, 0.000, 0.003)),   # shoulder blade
        ((0.225, -0.335, 0.480), (0.080, 0.070, 0.095), (0.015, 0.004, 0.000)),   # upper arm
        ((0.210, -0.215, 0.560), (0.090, 0.040, 0.170), (-0.006, 0.000, 0.000)),  # hollow behind the shoulder
        ((0.225, -0.040, 0.560), (0.090, 0.130, 0.160), (0.008, 0.000, 0.000)),   # ribs
        ((0.205, 0.225, 0.490), (0.080, 0.070, 0.120), (-0.003, 0.000, 0.000)),   # flank hollow
        ((0.150, 0.265, 0.775), (0.040, 0.050, 0.040), (0.005, 0.000, 0.003)),    # hip point
        ((0.215, 0.345, 0.430), (0.060, 0.045, 0.085), (0.009, -0.006, 0.000)),   # stifle
    ):
        p = push(p, np.array(c), np.array(r), np.array(m))
    # The two folds deep enough to show in the outline: behind the elbow and in front of the stifle.
    x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
    uv = p[:, 1:]
    d = crease(uv, ((-0.272, 0.315), (-0.240, 0.430), (-0.258, 0.620)), 0.020, 0.0085) + crease(uv, ((0.342, 0.365), (0.278, 0.455), (0.255, 0.630)), 0.021, 0.0080)
    p[:, 0] += np.sign(p[:, 0]) * d * ss(x, 0.08, 0.13)
    return p


def legs(p, e):
    x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
    hind, front = ss(y, 0.30, 0.36), 1 - ss(y, -0.30, -0.24)
    leg = (1 - ss(z, 0.27, 0.36)) * ss(z, 0.085, 0.115)
    p = relax(p, e, 0.5 * leg, 6)
    p = fair(p, e, leg * front, 10)
    p = fair(p, e, leg * hind, 45)
    # Slimmer cannons between the joints and the hoof.
    x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
    for m, c in ((y < -0.25, (0.099, -0.378)), (y > 0.36, (0.110, 0.488))):
        k = 1 - m * (0.150 * window(z, 0.085, 0.120, 0.150, 0.200) + 0.050 * window(z, 0.215, 0.255, 0.270, 0.330))
        p[:, 0] = np.sign(p[:, 0]) * (c[0] + (x - c[0]) * k)
        p[:, 1] = c[1] + (y - c[1]) * k
    for c, r, m in (
        ((0.100, -0.425, 0.215), (0.030, 0.022, 0.026), (0, -0.005, 0)),      # knee
        ((0.100, -0.330, 0.205), (0.020, 0.020, 0.018), (0, 0.004, 0)),       # its back edge
        ((0.112, 0.552, 0.262), (0.034, 0.024, 0.026), (0, -0.004, 0.004)),   # point of the hock
        ((0.112, 0.535, 0.330), (0.030, 0.030, 0.030), (0, -0.006, 0)),       # hollow under the tendon
    ):
        p = push(p, np.array(c), np.array(r), np.array(m, float))
    return p


def dewclaws(p, e):
    """The source's dewclaws touch the floor. Lift them clear."""
    x, y, z = p.T
    for c in ((0.056, -0.366, 0.014), (0.144, -0.366, 0.012), (0.070, 0.488, 0.008), (0.152, 0.488, 0.006)):
        for side in (1, -1):
            i = np.argmin(((p - np.array(c) * (side, 1, 1)) ** 2).sum(1))
            d = reach(p, e, [i], 0.09)
            w = 1 - ss(d, 0.020, 0.088)
            p[:, 2] += w * 0.27 * np.maximum(0.090 - p[:, 2], 0)
    return p


TEATS = [(-0.238, 0.070), (-0.158, 0.068), (-0.071, 0.071), (0.012, 0.069), (0.092, 0.066), (0.181, 0.062), (0.262, 0.056)]


def belly(p, e):
    x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
    w = window(y, -0.30, -0.24, 0.30, 0.36) * (1 - ss(z, 0.35, 0.40)) * (1 - ss(x, 0.10, 0.15))
    p = relax(p, e, 0.6 * w, 50)
    for i, (ty, tx) in enumerate(TEATS):
        for side in (1, -1):
            c = np.array([side * (tx + 0.004 * np.sin(5.1 * i + side)), ty + 0.007 * np.sin(3.7 * i + 2 * side)])
            v = p[:, :2] - c
            r = np.linalg.norm(v, axis=1)
            low = p[:, 2] < 0.42
            k = low * 0.52 * np.exp(-(r / 0.017) ** 2)  # gather vertices so the teat has a shape
            p[:, :2] -= v * k[:, None]
            r = r * (1 - k)
            p[:, 2] -= low * (0.0135 * np.exp(-(r / 0.0062) ** 4) + 0.0012 * np.exp(-(r / 0.012) ** 2))
    return p


def new_tail(p, dist, tail):
    """Sweep the tail's rings along a thinner curve that ends in a loose curl."""
    m = dist < 0.215
    t = np.clip(1 - dist / 0.215, 0, 1)  # 0 in the rump, 1 at the tip
    knots = np.linspace(0, 1, 12)
    c = np.array([p[m][np.abs(t[m] - k) < 0.06].mean(0) for k in knots])
    c[:, 0] = 0
    s = np.linspace(0, 1, 200)
    old = np.stack([np.interp(s, knots, c[:, k]) for k in range(3)], 1)
    ker = np.exp(-(np.arange(-15, 16) / 7.0) ** 2)
    ker /= ker.sum()
    pad = np.r_[2 * old[:1] - old[15:0:-1], old, 2 * old[-1:] - old[-2:-17:-1]]
    old = np.stack([np.convolve(pad[:, k], ker, "valid") for k in range(3)], 1)
    # New curve: follow the old root, then curl forward and to one side.
    to = np.gradient(old, axis=0)
    step = np.linalg.norm(to, axis=1)
    to /= step[:, None]
    bend = ss(s, 0.42, 0.62)
    pitch = np.unwrap(np.arctan2(to[:, 2], to[:, 1])) + np.cumsum(bend * (4.3 / 200) / 0.48)
    yaw = 0.75 * ss(s, 0.40, 0.95)
    d = np.stack([np.sin(yaw), np.cos(yaw) * np.cos(pitch), np.cos(yaw) * np.sin(pitch)], 1)
    length = step * (1 + 0.60 * bend)
    new = old[0] + np.cumsum(d * length[:, None], 0) - d[0] * length[0]
    def frame(d):
        a = np.cross(d, np.array([1.0, 0, 0]))
        a /= np.linalg.norm(a, axis=1)[:, None]
        return a, np.cross(a, d)
    i = np.clip((t * 199).round().astype(int), 0, 199)
    f = t * 199 - i
    q = p - (old[i] + to[i] * (f * step[i])[:, None])
    a, b = frame(to)
    a2, b2 = frame(d)
    along = (q * to[i]).sum(1)
    thin = np.interp(t, [0, 0.10, 0.35, 0.8, 1], [1, 0.95, 0.72, 0.62, 0.62])
    r = new[i] + d[i] * (f * length[i] + along * thin)[:, None] + a2[i] * ((q * a[i]).sum(1) * thin)[:, None] + b2[i] * ((q * b[i]).sum(1) * thin)[:, None]
    w = ss(t, 0.02, 0.20)[:, None]
    return np.where(m[:, None], p + (r - p) * w, p)


def shape(p, e):
    p0 = p.copy()
    p = p.copy()
    tip = np.argmax(np.where(p[:, 1] > 0.68, p[:, 2], -1))
    dist = reach(p, e, [tip], 0.40)
    tail = 1 - ss(dist, 0.165, 0.200)
    p = trunk(p, e)
    p = belly(p, e)
    p = legs(p, e)
    p = dewclaws(p, e)
    p = rear(p, e, tail)
    p = new_tail(p, dist, tail)
    keep = ss(p0[:, 1], -0.50, -0.42)[:, None]
    return p0 + (p - p0) * keep



def variant(p, k):
    """0 average, 1 longer and leaner, 2 heavier and deeper. Hooves, eyes and ears keep their shape."""
    if k == 0:
        return p.copy()
    p = p.copy()
    x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
    sx = np.sign(p[:, 0])
    ys = [-0.80, -0.66, -0.52, -0.40, -0.25, -0.05, 0.12, 0.25, 0.40, 0.55, 0.70]
    # Per station along the body: width factor, belly drop and back lift.
    if k == 1:
        wide = [0, -0.015, -0.065, -0.070, -0.115, -0.165, -0.170, -0.135, -0.080, -0.070, 0]
        drop = [0, 0, 0, 0, 0.018, 0.040, 0.056, 0.058, 0.014, 0, 0]
        lift = [0, 0, -0.006, -0.013, -0.018, -0.018, -0.012, -0.007, -0.007, -0.003, 0]
    else:
        wide = [0, 0.020, 0.075, 0.080, 0.110, 0.160, 0.180, 0.165, 0.090, 0.060, 0]
        drop = [0, 0, 0, 0, -0.014, -0.038, -0.050, -0.040, -0.006, 0, 0]
        lift = [0, 0, 0.005, 0.009, 0.010, 0.016, 0.022, 0.020, 0.010, 0.003, 0]
    knots = np.linspace(-0.80, 0.70, 61)
    ker = np.exp(-(np.arange(-6, 7) / 2.6) ** 2)
    ker /= ker.sum()
    def along(v):
        return np.interp(y, knots, np.convolve(np.pad(np.interp(knots, ys, v), 6, "edge"), ker, "valid"))
    body = ss(z, 0.24, 0.46)
    neck = ss(y, -0.69, -0.56)
    dx = x * along(wide) * body * neck
    dz = along(lift) * ss(z, 0.55, 0.80) * neck
    dz += along(drop) * (1 - ss(z, 0.32, 0.62)) * window(y, -0.34, -0.18, 0.24, 0.37) * ss(z, 0.20, 0.27)
    dy = 0
    s = 1.0 if k == 2 else -1.0
    # Ham, jowl and forearm.
    ham = np.exp(-((x - 0.150) / 0.090) ** 2 - ((y - 0.510) / 0.130) ** 2 - ((z - 0.500) / 0.130) ** 2)
    dx += s * 0.015 * ham * np.tanh(x / 0.02)
    dy = dy + (0.018 if k == 2 else -0.013) * ham
    jowl = np.exp(-((y + 0.655) / 0.075) ** 2) * (1 - ss(z, 0.40, 0.52)) * (1 - ss(x, 0.150, 0.180) * (1 - ss(y, -0.72, -0.62)))
    dx += (0.130 if k == 2 else -0.080) * x * jowl
    dz += (-0.024 if k == 2 else 0.012) * jowl * (1 - ss(z, 0.33, 0.47)) * (1 - ss(x, 0.09, 0.15))
    if k == 1:  # head forward and hams back, as rigid ends with the stretch spread over the trunk
        dy = dy - 0.013 * (1 - ss(y, -0.62, -0.05)) * ss(z, 0.10, 0.45) + 0.012 * ss(y, -0.05, 0.40) * ss(z, 0.10, 0.45)
    p[:, 0] += sx * dx
    p[:, 1] += dy
    p[:, 2] += dz
    return p


# Fine skin

def _hash(i, j, k, seed):
    h = (i * 374761393 + j * 668265263 + k * 2147483647 + seed * 1274126177) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1103515245) & 0xFFFFFFFF
    h = ((h ^ (h >> 16)) * 40503 + 12345) & 0xFFFFFFFF
    return ((h ^ (h >> 11)) & 0xFFFF) / 32767.5 - 1


def noise(q, seed=0):
    """Smooth value noise, about -1 to 1, one feature per unit."""
    f = np.floor(q)
    i = f.astype(np.int64)
    t = q - f
    t = t * t * t * (t * (t * 6 - 15) + 10)
    r = 0
    for a in (0, 1):
        for b in (0, 1):
            for c in (0, 1):
                w = (t[:, 0] if a else 1 - t[:, 0]) * (t[:, 1] if b else 1 - t[:, 1]) * (t[:, 2] if c else 1 - t[:, 2])
                r = r + w * _hash(i[:, 0] + a, i[:, 1] + b, i[:, 2] + c, seed)
    return r


def fbm(q, seed=0, n=2):
    return sum(noise(q * 2.03 ** i + 17.3 * i, seed + i) * 0.5 ** i for i in range(n)) / (2 - 2 * 0.5 ** n)


def crease(uv, pts, width, depth, lip=0.45):
    """A groove along a curve through pts, with the skin puffed on its left side. Fades at both ends."""
    c = np.array(pts, float)
    t = np.linspace(0, 1, 15)[:, None]
    b = (1 - t) ** 2 * c[0] + 2 * t * (1 - t) * (2 * c[1] - (c[0] + c[2]) / 2) + t * t * c[2]
    lo, hi = b.min(0) - 6 * width, b.max(0) + 6 * width
    m = np.nonzero(((uv > lo) & (uv < hi)).all(1))[0]
    out = np.zeros(len(uv))
    if not len(m):
        return out
    q = uv[m]
    best, sd, at = np.full(len(m), 9.0), np.zeros(len(m)), np.zeros(len(m))
    for k in range(14):
        ab = b[k + 1] - b[k]
        v = q - b[k]
        h = np.clip(v @ ab / (ab @ ab), 0, 1)
        r = v - h[:, None] * ab
        d = np.hypot(r[:, 0], r[:, 1])
        near = d < best
        best = np.where(near, d, best)
        sd = np.where(near, np.sign(ab[0] * v[:, 1] - ab[1] * v[:, 0]) * d, sd)
        at = np.where(near, (k + h) / 14, at)
    fade = ss(at, 0, 0.18) * (1 - ss(at, 0.45, 1.0))
    w = width * (0.55 + 0.45 * fade)
    out[m] = fade * depth * (-np.exp(-(sd / w) ** 2) + lip * np.exp(-((sd - 2.1 * w) / (1.5 * w)) ** 2) + 0.35 * lip * np.exp(-((sd + 2.4 * w) / (1.7 * w)) ** 2))
    return out


def bundle(uv, first, last, n, width, depth, rng):
    """n creases between two guide curves, unevenly spaced, each with its own length and depth."""
    a, b = np.array(first, float), np.array(last, float)
    gap = np.cumsum(rng.uniform(0.55, 1.6, n))
    gap = (gap - gap[0]) / (gap[-1] - gap[0]) if n > 1 else [0]
    d = 0
    for k in range(n):
        c = a + (b - a) * gap[k] + rng.normal(0, 0.005, (3, 2))
        c[2] = c[0] + (c[2] - c[0]) * rng.uniform(0.60, 1.10)
        c[1] += (c[0] + c[2] - a[0] - a[2] - (b[0] + b[2] - a[0] - a[2]) * gap[k]) * 0.25
        d = d + crease(uv, c, width * rng.uniform(0.7, 1.3), depth * rng.uniform(0.45, 1.1))
    return d


def rings(v, centres, width, rng):
    """Uneven wrinkles across a joint."""
    d = 0
    for c in centres:
        w = width * rng.uniform(0.7, 1.3)
        r = v - c - rng.normal(0, 0.0015)
        d = d + rng.uniform(0.5, 1.0) * (-np.exp(-(r / w) ** 2) + 0.4 * np.exp(-((r - 2 * w) / (1.4 * w)) ** 2))
    return d


def _side(p, n, s):
    """Folds on one flank. u runs along the body, v is height."""
    rng = np.random.default_rng(11 if s > 0 else 29)
    x, y, z = p.T
    ax = np.abs(x)
    big, small = p / 0.075, p / 0.026
    uv = np.stack([y + 0.010 * noise(big, 1) + 0.0026 * noise(small, 2), z + 0.010 * noise(big, 3) + 0.0026 * noise(small, 4)], 1)
    out = ss(np.abs(n[:, 0]), 0.12, 0.45)
    thin = 0.70 + 0.45 * fbm(p / 0.045, 5)  # no crease keeps one depth
    d = 0
    # Behind the elbow and shoulder: one deep fold, and a fan of lesser ones from the armpit.
    d = d + crease(uv, ((-0.268, 0.325), (-0.243, 0.425), (-0.262, 0.590)), 0.0080, 0.0080)
    d = d + bundle(uv, ((-0.252, 0.330), (-0.215, 0.420), (-0.222, 0.555)), ((-0.215, 0.320), (-0.140, 0.375), (-0.095, 0.455)), 6, 0.0056, 0.0050, rng)
    d = d + bundle(uv, ((-0.300, 0.350), (-0.292, 0.425), (-0.320, 0.490)), ((-0.345, 0.335), (-0.362, 0.390), (-0.395, 0.425)), 4, 0.0050, 0.0026, rng)
    # Flank: skin gathers from the stifle up and forward.
    d = d + crease(uv, ((0.335, 0.375), (0.277, 0.455), (0.262, 0.610)), 0.0085, 0.0070)
    d = d + bundle(uv, ((0.300, 0.375), (0.245, 0.440), (0.222, 0.560)), ((0.262, 0.350), (0.165, 0.385), (0.105, 0.450)), 6, 0.0062, 0.0046, rng)
    d = d + bundle(uv, ((0.345, 0.410), (0.318, 0.480), (0.322, 0.570)), ((0.378, 0.400), (0.374, 0.460), (0.392, 0.520)), 3, 0.0056, 0.0028, rng)
    # Ham: shallow folds above the hock and low across the back of the thigh.
    d = d + bundle(uv, ((0.575, 0.395), (0.510, 0.372), (0.430, 0.372)), ((0.558, 0.325), (0.505, 0.312), (0.450, 0.318)), 4, 0.0052, 0.0022, rng)
    d = d + bundle(uv, ((0.560, 0.690), (0.520, 0.640), (0.505, 0.560)), ((0.600, 0.650), (0.575, 0.590), (0.565, 0.500)), 3, 0.0080, 0.0010, rng)
    # Neck, fading out where the head begins.
    neck = ss(y, -0.500, -0.455)
    d = d + neck * bundle(uv, ((-0.468, 0.395), (-0.450, 0.480), (-0.462, 0.600)), ((-0.405, 0.400), (-0.392, 0.480), (-0.410, 0.570)), 4, 0.0072, 0.0034, rng)
    d = d * out * thin * ss(ax, 0.05, 0.09)
    # Knees, hocks and pasterns, on the side where each joint folds.
    f, h = y < -0.25, y > 0.36
    low = 1 - ss(z, 0.30, 0.34)
    wob = 0.006 * noise(p / 0.035, 6) + 0.0018 * noise(p / 0.012, 7)
    broken = np.clip(0.55 + 0.8 * noise(p / np.array([0.030, 0.030, 0.012]), 8), 0, 1)
    knee = rings(z + 0.25 * (y + 0.42) + wob, (0.180, 0.193, 0.203, 0.218, 0.234), 0.0032, rng) * (0.35 + 0.65 * ss(-n[:, 1], -0.3, 0.6))
    hock = rings(z - 0.55 * (y - 0.44) + wob, (0.205, 0.219, 0.236, 0.248, 0.266), 0.0036, rng) * (0.25 + 0.75 * ss(-n[:, 1], -0.3, 0.6))
    heel = rings(z + 0.55 * (y - np.where(f, -0.400, 0.465)) + wob * 0.6, (0.094, 0.104, 0.118), 0.0030, rng)
    d = d + low * broken * (0.0021 * f * knee + 0.0021 * h * hock + 0.0014 * ss(z, 0.065, 0.095) * (f | h) * heel)
    return d


def detail(p, n):
    p = np.asarray(p, float)
    d = np.zeros(len(p))
    own = np.nonzero(p[:, 1] > -0.50)[0]
    q, m = p[own], np.asarray(n, float)[own]
    x, y, z = q.T
    ax = np.abs(x)
    r = np.zeros(len(q))
    for s in (1, -1):
        i = np.nonzero(x * s > 0)[0]
        r[i] = 2.3 * _side(q[i], m[i], s)  # shallower folds vanish at hosing distance
    tail = (y > 0.640) & (z > 0.735)
    skin = ss(z, 0.050, 0.075)
    trunk = ss(z, 0.27, 0.36)
    # Crepe: fine broken ridges that run round the body, denser where the skin is loose.
    warp = np.stack([noise(q / 0.055, 20), noise(q / 0.055, 21), noise(q / 0.055, 22)], 1) * 0.011
    w = q + warp
    lean = w[:, 1] + 0.30 * (w[:, 2] - 0.55) * np.sign(0.05 - y)
    a = np.stack([w[:, 0] / 0.050, lean / 0.0115, w[:, 2] / 0.050], 1)
    b = np.stack([w[:, 0] / 0.030, (w[:, 1] + 0.55 * w[:, 2]) / 0.0085, (w[:, 2] - 0.55 * w[:, 1]) / 0.026], 1)
    ridge = (1 - np.abs(noise(a, 23)) * 2.2) * 0.65 + (1 - np.abs(noise(b, 24)) * 2.2) * 0.35
    loose = 0.28 + 0.55 * (1 - ss(z, 0.62, 0.80))
    loose = loose + 0.45 * np.exp(-((y - 0.24) / 0.09) ** 2 - ((z - 0.47) / 0.14) ** 2) + 0.45 * np.exp(-((y + 0.20) / 0.08) ** 2 - ((z - 0.45) / 0.14) ** 2)
    patch = np.clip(0.55 + 0.75 * fbm(q / 0.16, 25), 0.12, 1.2)
    r += 0.00150 * trunk * loose * patch * ridge
    # Fat and muscle under the skin are never quite even.
    r += trunk * (0.0016 * fbm(q / 0.085, 30) + 0.0007 * fbm(q / 0.030, 32))
    # Crease under the tail root and faint puckers beside it.
    u2 = np.stack([ax + 0.006 * noise(q / 0.03, 40), z + 0.006 * noise(q / 0.03, 42)], 1)
    behind = ss(y, 0.54, 0.60) * (1 - tail)
    r += behind * (crease(u2, ((0.012, 0.712), (0.034, 0.690), (0.040, 0.640)), 0.0050, 0.0014) + crease(u2, ((0.022, 0.722), (0.056, 0.704), (0.078, 0.662)), 0.0055, 0.0011))
    r -= behind * 0.0022 * np.exp(-(x / 0.009) ** 2 - ((z - 0.690) / 0.012) ** 2)
    # Coronet: the skin rolls slightly over the hoof wall.
    edge = 0.043 + 0.005 * noise(q / 0.030, 41)
    r += 0.0011 * np.exp(-((z - edge - 0.004) / 0.0045) ** 2) - 0.0011 * np.exp(-((z - edge + 0.003) / 0.0035) ** 2)
    r = r * np.where(tail, 0.35, 1.0)
    d[own] = r * ss(y, -0.500, -0.430)
    return d
