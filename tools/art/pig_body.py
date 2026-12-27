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
        d = ellipsoid(v, (0.112, 0.425, 0.560), (0.128, 0.216, 0.185))
        # The thigh funnels down and back into the gaskin.
        return smin(d, limb(v, (0.122, 0.448, 0.480), (0.115, 0.484, 0.270), 0.128, 0.050), 0.10)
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


def fold(uv, pts, side, width, step, dip, puff=2.6):
    """One mass lying over another along a curve through pts. The mass on its left (side 1) or right (-1) stands
    `step` proud and rolls under into a `dip`; the skin opposite runs in underneath. Fades at both ends.
    Returns the lift along x, a weight that is 1 in the crease, and the signed distance to it."""
    c = np.array(pts, float)
    t = np.linspace(0, 1, 25)[:, None]
    b = (1 - t) ** 2 * c[0] + 2 * t * (1 - t) * (2 * c[1] - (c[0] + c[2]) / 2) + t * t * c[2]
    best, sd, at = np.full(len(uv), 9.0), np.zeros(len(uv)), np.zeros(len(uv))
    for k in range(24):
        ab, v = b[k + 1] - b[k], uv - b[k]
        h = np.clip(v @ ab / (ab @ ab), 0, 1)
        d = np.linalg.norm(v - h[:, None] * ab, axis=1)
        near = d < best
        best = np.where(near, d, best)
        sd = np.where(near, np.sign(ab[0] * v[:, 1] - ab[1] * v[:, 0]) * d, sd)
        at = np.where(near, (k + h) / 24, at)
    sd = sd * side
    end = np.where((at <= 0) | (at >= 1), np.exp(-(best / (2 * width)) ** 2), 1)
    fade = ss(at, 0, 0.12) * (1 - ss(at, 0.40, 1.0)) * end
    over = np.where(sd > 0, (1 - np.exp(-(sd / width) ** 2)) * np.exp(-(sd / (puff * 2.2 * width)) ** 2), 0)
    groove = np.where(sd > 0, np.exp(-(sd / (0.8 * width)) ** 2), np.exp(-(sd / (2.4 * width)) ** 2))
    return fade * (step * over - dip * groove), fade * np.exp(-(sd / width) ** 2), sd


def underline(p):
    """Carry the belly and brisket higher, so the legs stand clear of the trunk. Joints below the knee stay put."""
    y, z = p[:, 1], p[:, 2]
    up = np.interp(y, [-0.52, -0.42, -0.30, -0.15, 0.00, 0.12, 0.24, 0.34, 0.45, 0.56], [0, 0.026, 0.044, 0.040, 0.034, 0.034, 0.044, 0.046, 0.034, 0.018])
    p[:, 2] += up * ss(z, 0.20, 0.325) * (1 - ss(z, 0.34, 0.66))
    return p


def trunk(p, e):
    x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
    # Scan noise on the shoulder and flank.
    w = window(y, -0.50, -0.42, 0.30, 0.42) * ss(z, 0.36, 0.44)
    p = relax(p, e, 0.5 * w, 10)
    p = fair(p, e, w, 30)
    # The back dips a little behind the shoulder, is highest over the loin and falls away over the rump.
    want = ([-0.50, -0.40, -0.30, -0.10, 0.10, 0.25, 0.35, 0.42, 0.48, 0.54], [0.836, 0.852, 0.860, 0.866, 0.880, 0.881, 0.866, 0.842, 0.812, 0.779])
    x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
    bins = np.arange(-0.52, 0.56, 0.02)
    top = np.array([z[np.abs(y - b) < 0.012].max() for b in bins])
    fit = np.polynomial.Polynomial.fit(bins, np.interp(bins, *want) - top, 7)
    lift = fit(np.clip(y, -0.52, 0.54))
    p[:, 2] += lift * ss(z, 0.55, 0.84) * ss(y, -0.50, -0.42) * (1 - ss(y, 0.46, 0.54))
    # A market hog is slab-sided: narrower over the ribs and loin than at the shoulder and ham.
    y, z = p[:, 1], p[:, 2]
    slim = np.interp(y, [-0.46, -0.32, -0.18, -0.02, 0.12, 0.24, 0.36, 0.48], [0, 0.010, 0.075, 0.110, 0.105, 0.080, 0.025, 0])
    p[:, 0] *= 1 - slim * ss(z, 0.30, 0.42)
    p = underline(p)
    # Loin muscles either side of a shallow groove.
    x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
    up = ss(z, 0.70, 0.80) * window(y, -0.34, -0.05, 0.28, 0.52)
    p[:, 2] += up * (0.0045 * np.exp(-((x - 0.085) / 0.050) ** 2) - 0.0048 * np.exp(-(x / 0.030) ** 2))
    return p


def masses(p, e):
    """Shoulder, ribs, flank and hip as separate masses, after the hams are in place."""
    for c, r, m in (
        ((0.185, -0.350, 0.690), (0.070, 0.070, 0.110), (0.017, 0.000, 0.003)),   # shoulder blade
        ((0.150, -0.330, 0.805), (0.050, 0.050, 0.035), (0.004, 0.000, 0.004)),   # its top edge
        ((0.200, -0.455, 0.660), (0.070, 0.036, 0.110), (-0.009, 0.000, 0.000)),  # hollow in front of the blade
        ((0.230, -0.375, 0.500), (0.080, 0.070, 0.080), (0.014, -0.004, 0.000)),  # point of the shoulder
        ((0.215, -0.300, 0.425), (0.070, 0.045, 0.060), (0.010, 0.008, 0.000)),   # triceps and elbow
        ((0.215, -0.195, 0.620), (0.090, 0.050, 0.170), (-0.011, 0.000, 0.000)),  # hollow behind the shoulder
        ((0.225, 0.000, 0.540), (0.090, 0.120, 0.130), (0.009, 0.000, 0.000)),    # ribs
        ((0.200, 0.215, 0.640), (0.080, 0.060, 0.090), (-0.016, 0.000, 0.000)),   # hollow flank below the loin
        ((0.205, 0.235, 0.500), (0.080, 0.060, 0.090), (-0.010, 0.000, 0.000)),
        ((0.160, 0.310, 0.760), (0.060, 0.062, 0.055), (0.009, 0.000, 0.005)),    # hip point
        ((0.180, 0.420, 0.745), (0.060, 0.050, 0.060), (-0.007, 0.000, -0.002)),  # hollow between hip and pin bone
        ((0.225, 0.350, 0.495), (0.060, 0.055, 0.110), (0.010, -0.007, 0.000)),   # stifle
    ):
        p = push(p, np.array(c), np.array(r), np.array(m))
    # The ham lies over the flank and the upper arm over the ribs.
    x = np.abs(p[:, 0])
    out = ss(x, 0.09, 0.15) * np.sign(p[:, 0])
    for pts, side, width, step, dip, tuck in HAM_FOLD, ARM_FOLD:
        # Slide rows of vertices towards the crease first, so the mesh can hold a tight edge.
        for _ in range(3):
            _, _, sd = fold(p[:, 1:], pts, side, width, step, dip)
            hold = window(p[:, 2], pts[0][1] - 0.01, pts[0][1] + 0.05, pts[2][1] - 0.10, pts[2][1]) * np.abs(out)
            p[:, 1] += side * sd * 0.20 * np.exp(-(sd / 0.045) ** 2) * hold
        d, near, _ = fold(p[:, 1:], pts, side, width, step, dip)
        p[:, 0] += out * d
        p[:, 1] += np.abs(out) * near * side * tuck  # the crease runs in under the mass on top
    return p


HAM_FOLD = ((0.362, 0.395), (0.292, 0.500), (0.268, 0.740)), -1, 0.013, 0.008, 0.020, 0.007
ARM_FOLD = ((-0.268, 0.350), (-0.236, 0.480), (-0.262, 0.720)), 1, 0.013, 0.007, 0.018, 0.007


# Legs: outline of each limb by height. z, front, back, inner, outer.
FORELEG = np.array([
    (0.085, -0.426, -0.340, 0.060, 0.139),
    (0.105, -0.412, -0.346, 0.065, 0.133),   # pastern
    (0.130, -0.409, -0.351, 0.070, 0.127),   # cannon
    (0.155, -0.411, -0.350, 0.070, 0.127),
    (0.180, -0.422, -0.341, 0.065, 0.133),
    (0.205, -0.434, -0.334, 0.062, 0.139),   # knee
    (0.230, -0.434, -0.335, 0.064, 0.140),
    (0.255, -0.430, -0.338, 0.067, 0.142),   # just above it
    (0.285, -0.438, -0.328, 0.067, 0.152),
    (0.315, -0.453, -0.308, 0.064, 0.168),   # forearm swells into the elbow
    (0.350, -0.472, -0.280, 0.060, 0.186),
])
HINDLEG = np.array([
    (0.085, 0.434, 0.520, 0.072, 0.149),
    (0.105, 0.446, 0.514, 0.079, 0.142),
    (0.130, 0.459, 0.514, 0.085, 0.136),     # cannon
    (0.160, 0.462, 0.519, 0.085, 0.136),
    (0.190, 0.457, 0.533, 0.080, 0.143),
    (0.220, 0.447, 0.548, 0.075, 0.149),
    (0.245, 0.438, 0.556, 0.076, 0.150),     # point of the hock
    (0.270, 0.430, 0.543, 0.079, 0.150),
    (0.300, 0.414, 0.540, 0.075, 0.164),     # tendon, hollow in front of it
    (0.330, 0.392, 0.552, 0.064, 0.185),
    (0.360, 0.364, 0.568, 0.046, 0.206),     # gaskin
])


def outline(p, own, z):
    """Front, back, inner and outer extent of a limb at each height, smoothed."""
    x, y = np.abs(p[:, 0]), p[:, 1]
    r = []
    for h in z:
        m = own & (np.abs(p[:, 2] - h) < 0.010)
        r.append((y[m].min(), y[m].max(), x[m].min(), x[m].max()))
    r = np.array(r)
    pad = np.r_[r[:1], r, r[-1:]]
    return (pad[:-2] + 2 * pad[1:-1] + pad[2:]) / 4


def legs(p, e):
    x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
    leg = (1 - ss(z, 0.30, 0.38)) * ss(z, 0.085, 0.115)
    p = relax(p, e, 0.5 * leg, 6)
    p = fair(p, e, leg * (y < 0), 10)
    p = fair(p, e, leg * (y > 0), 45)
    for own, table in ((p[:, 1] < -0.22, FORELEG), (p[:, 1] > 0.33, HINDLEG)):
        own = own & (p[:, 2] < 0.375) & (np.abs(p[:, 0]) > 0.03)
        for _ in range(2):
            x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
            h = np.linspace(table[0, 0], table[-1, 0], 28)
            now = outline(p, own, h)
            w = own * ss(z, 0.080, 0.100) * (1 - ss(z, 0.315, 0.360))
            for k, v in ((0, y), (2, x)):
                a, b = np.interp(z, h, now[:, k]), np.interp(z, h, now[:, k + 1])
                c, d = np.interp(z, table[:, 0], table[:, k + 1]), np.interp(z, table[:, 0], table[:, k + 2])
                to = c + (v - a) / (b - a) * (d - c)
                if k == 0:
                    p[:, 1] = y + w * (to - y)
                else:
                    p[:, 0] = np.sign(p[:, 0]) * (x + w * (to - x))
    p = relax(p, e, 0.5 * leg, 3)
    # Blend the tops of the limbs into the thigh and forearm.
    z = p[:, 2]
    p = relax(p, e, 0.6 * window(z, 0.255, 0.29, 0.36, 0.42) * ((p[:, 1] < -0.22) | (p[:, 1] > 0.40)) * ss(np.abs(p[:, 0]), 0.04, 0.07), 10)
    # Bone and tendon under the skin.
    for c, r, m in (
        ((0.134, -0.362, 0.150), (0.016, 0.009, 0.045), (-0.0050, 0, 0)),     # groove ahead of the flexor tendons
        ((0.140, -0.356, 0.262), (0.018, 0.010, 0.036), (-0.0025, 0, 0)),
        ((0.138, -0.392, 0.212), (0.016, 0.022, 0.016), (0.0040, 0, 0)),      # side of the knee
        ((0.100, -0.336, 0.218), (0.022, 0.014, 0.014), (0, 0.0060, 0)),      # bone behind the knee
        ((0.140, 0.503, 0.165), (0.016, 0.009, 0.045), (-0.0050, 0, 0)),
        ((0.150, 0.512, 0.292), (0.022, 0.014, 0.034), (-0.0120, 0, 0)),      # hollow ahead of the hock tendon
        ((0.080, 0.512, 0.292), (0.022, 0.014, 0.034), (0.0080, 0, 0)),
        ((0.150, 0.480, 0.232), (0.016, 0.022, 0.018), (0.0045, 0, 0)),       # side of the hock
        ((0.112, 0.556, 0.250), (0.024, 0.016, 0.014), (0, 0.0020, 0.002)),   # its point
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
    w = window(y, -0.30, -0.24, 0.30, 0.36) * (1 - ss(z, 0.38, 0.43)) * (1 - ss(x, 0.10, 0.15))
    p = relax(p, e, 0.6 * w, 50)
    for i, (ty, tx) in enumerate(TEATS):
        for side in (1, -1):
            c = np.array([side * (tx + 0.004 * np.sin(5.1 * i + side)), ty + 0.007 * np.sin(3.7 * i + 2 * side)])
            v = p[:, :2] - c
            r = np.linalg.norm(v, axis=1)
            low = p[:, 2] < 0.46
            k = low * 0.52 * np.exp(-(r / 0.017) ** 2)  # gather vertices so the teat has a shape
            p[:, :2] -= v * k[:, None]
            r = r * (1 - k)
            p[:, 2] -= low * (0.0100 * np.exp(-(r / 0.0070) ** 4) + 0.0012 * np.exp(-(r / 0.012) ** 2))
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
    p = rear(p, e, tail)
    p = masses(p, e)
    p = legs(p, e)
    p = dewclaws(p, e)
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
        wide = [0, -0.015, -0.055, -0.060, -0.085, -0.110, -0.110, -0.095, -0.065, -0.060, 0]
        drop = [0, 0, 0, 0, 0.008, 0.020, 0.028, 0.026, 0.008, 0, 0]
        lift = [0, 0, -0.006, -0.013, -0.018, -0.018, -0.012, -0.007, -0.007, -0.003, 0]
    else:
        wide = [0, 0.020, 0.075, 0.080, 0.110, 0.160, 0.180, 0.165, 0.090, 0.060, 0]
        drop = [0, 0, 0, 0, -0.012, -0.030, -0.038, -0.028, -0.004, 0, 0]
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


def fatten(p, s=1.0):
    """Fat where a finished market pig carries it: neck and jowl, back, belly, flanks and hams. Applied after finalize(),
    in source units, so the baked skin still fits. Face, ears, lower legs and hooves stay as they are."""
    q = p + s * 0.75 * (variant(p, 2) - p)
    x, y, z = np.abs(q[:, 0]), q[:, 1], q[:, 2]
    sx = np.tanh(q[:, 0] / 0.03)
    trunk = window(y, -0.60, -0.42, 0.42, 0.62)
    # A broad flat back and full sides.
    dx = 0.020 * trunk * ss(z, 0.44, 0.62) * ss(x, 0.02, 0.14)
    dz = 0.006 * trunk * ss(z, 0.70, 0.84) * ss(x, 0.03, 0.12)
    # The underline runs level from the elbow to the ham instead of rising into a waist.
    under = window(y, -0.30, -0.10, 0.22, 0.42) * window(z, 0.20, 0.29, 0.36, 0.60)
    dz -= 0.030 * under * (0.55 + 0.45 * ss(y, 0.02, 0.24))
    flank = np.exp(-((y - 0.27) / 0.12) ** 2 - ((z - 0.44) / 0.13) ** 2)
    dx += 0.028 * flank * ss(x, 0.03, 0.12)
    # Thick neck running into the shoulder, with a hanging throat.
    neck = np.exp(-((y + 0.53) / 0.10) ** 2)
    dx += 0.022 * neck * ss(z, 0.36, 0.50) * (1 - ss(z, 0.70, 0.86)) * ss(x, 0.02, 0.10)
    dz -= 0.024 * neck * window(z, 0.26, 0.34, 0.42, 0.56) * (1 - ss(x, 0.09, 0.15))
    # Round rump.
    rump = np.exp(-((y - 0.56) / 0.13) ** 2 - ((z - 0.62) / 0.14) ** 2)
    dx += 0.016 * rump * ss(x, 0.04, 0.13)
    dy = 0.014 * rump * ss(x, 0.03, 0.09) * ss(y, 0.45, 0.58)
    return q + s * np.stack([sx * dx, dy, dz], 1)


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


def overlap(uv, pts, width, depth, power=1.0):
    """A sharp fold along a curve: the skin on its left side swells and lies over the right side."""
    c = np.array(pts, float)
    t = np.linspace(0, 1, 25)
    b = np.stack([np.interp(t, np.linspace(0, 1, len(c)), c[:, k]) for k in (0, 1)], 1)
    for _ in range(10):  # round the corners of the guide
        b[1:-1] = 0.25 * b[:-2] + 0.5 * b[1:-1] + 0.25 * b[2:]
    m = np.nonzero(((uv > b.min(0) - 7 * width) & (uv < b.max(0) + 7 * width)).all(1))[0]
    out = np.zeros(len(uv))
    if not len(m):
        return out
    q = uv[m]
    best, sd, at = np.full(len(m), 9.0), np.zeros(len(m)), np.zeros(len(m))
    for k in range(24):
        ab = b[k + 1] - b[k]
        v = q - b[k]
        h = np.clip(v @ ab / (ab @ ab), 0, 1)
        r = np.linalg.norm(v - h[:, None] * ab, axis=1)
        near = r < best
        best = np.where(near, r, best)
        sd = np.where(near, np.sign(ab[0] * v[:, 1] - ab[1] * v[:, 0]) * r, sd)
        at = np.where(near, (k + h) / 24, at)
    fade = (ss(at, 0, 0.22) * (1 - ss(at, 0.55, 1.0))) ** power
    a = np.abs(sd) / width
    over = 0.55 * (1 - np.exp(-(a / 0.60) ** 2)) * np.exp(-(a / 3.6) ** 2) - 0.45 * np.exp(-(a / 0.60) ** 2)
    under = -0.45 * np.exp(-(a / 1.4) ** 1.4)
    out[m] = fade * depth * np.where(sd > 0, over, under)
    return out


# Loose skin gathers in short parallel wrinkles that run down the flank, swing back behind the elbow and fan over the shoulder.
#            y      z      tilt, degrees from vertical, bottom end leaning back
LAY = ((0.270, 0.560, 4), (0.250, 0.420, -6), (0.120, 0.600, 14), (0.120, 0.420, 34), (0.000, 0.600, 26), (0.000, 0.430, 50),
       (-0.150, 0.580, 34), (-0.160, 0.400, 64), (-0.300, 0.620, 30), (-0.330, 0.440, 58), (-0.440, 0.560, 12), (-0.440, 0.400, 30),
       (0.400, 0.360, 78), (0.480, 0.380, 80), (0.500, 0.560, 12), (0.360, 0.560, 8))
#            y      z      radii         strength
LOOSE = ((0.150, 0.565, 0.115, 0.165, 1.00), (0.000, 0.500, 0.120, 0.125, 1.00), (-0.150, 0.450, 0.080, 0.095, 0.95), (-0.350, 0.460, 0.070, 0.110, 0.70),
         (-0.445, 0.480, 0.040, 0.120, 0.65), (0.415, 0.350, 0.060, 0.055, 0.70), (0.520, 0.440, 0.050, 0.110, 0.35))
CELL, Y0, Z0, NY, NZ = 0.0015, -0.55, 0.0, 860, 640
_maps = {}


def _wrinkles(s):
    """Height map of the wrinkles on one flank over (y, z), about -0.6 to 0.4: rounded ridges, sharp valleys, broken and branching."""
    if s in _maps:
        return _maps[s]
    y, z = np.meshgrid(Y0 + CELL * np.arange(NY), Z0 + CELL * np.arange(NZ), indexing="ij")
    flat = np.stack([np.full(y.size, 0.37 * s), y.ravel(), z.ravel()], 1)
    field = lambda scale, seed, n=2: fbm(flat / scale, seed, n).reshape(y.shape)
    w = [np.exp(-((y - a) / 0.09) ** 2 - ((z - b) / 0.09) ** 2) + 1e-9 for a, b, _ in LAY]
    tilt = sum(k * l[2] for k, l in zip(w, LAY)) / sum(w) + 30 * field(0.075, 50) + 14 * field(0.025, 51)
    fy, fz = np.meshgrid(np.fft.fftfreq(NY, CELL), np.fft.fftfreq(NZ, CELL), indexing="ij")
    rng = np.random.default_rng(5 if s > 0 else 8)
    total = 0
    turns = np.arange(-60, 121, 7.5)
    for period, share in ((0.0135, 0.75), (0.0205, 1.0)):
        F = np.fft.fft2(rng.normal(size=y.shape))
        f = 1 / period
        g = np.zeros(y.shape, complex)
        for a in turns:
            c, d = np.cos(np.radians(a)), np.sin(np.radians(a))
            mix = np.clip(1 - np.abs(tilt - a) / 7.5, 0, 1)
            if mix.any():
                along, across = fy * c + fz * d, fz * c - fy * d
                g += mix * np.fft.ifft2(F * np.exp(-((along - f) / (0.24 * f)) ** 2 - (across / (0.27 * f)) ** 2))
        size = np.abs(g) / np.sqrt((np.abs(g) ** 2).mean())
        ang = np.angle(g)
        ang = ang + 0.55 * np.sin(ang + 0.9)  # ridges lean over their valleys
        where = ss(field(0.055, 60 if share < 1 else 63), -0.65, 0.15)
        total = total + share * where * np.clip(size, 0, 1.35) * (np.abs(np.cos(ang / 2)) - 0.64)
    loose = 1 - np.prod([1 - k * np.exp(-(((y - a) / ry) ** 2 + ((z - b) / rz) ** 2) ** 1.4) for a, b, ry, rz, k in LOOSE], 0)
    total = 0.42 * np.tanh(total / 0.42)  # no single valley far deeper than the rest
    total *= loose * (0.45 + 0.75 * ss(field(0.11, 66), -0.5, 0.4))
    total = np.fft.ifft2(np.fft.fft2(total) * np.exp(-2 * (np.pi * 0.0019) ** 2 * (fy ** 2 + fz ** 2))).real  # nothing finer than the mesh can hold
    _maps[s] = total
    return total


def _sample(img, y, z):
    a, b = np.clip((y - Y0) / CELL, 0, NY - 1.001), np.clip((z - Z0) / CELL, 0, NZ - 1.001)
    i, j = a.astype(int), b.astype(int)
    a, b = a - i, b - j
    return (img[i, j] * (1 - a) + img[i + 1, j] * a) * (1 - b) + (img[i, j + 1] * (1 - a) + img[i + 1, j + 1] * a) * b


def _side(p, n, s):
    """Folds on one flank. u runs along the body, v is height."""
    x, y, z = p.T
    ax = np.abs(x)
    big, small = p / 0.075, p / 0.026
    uv = np.stack([y + 0.007 * noise(big, 1) + 0.0016 * noise(small, 2), z + 0.007 * noise(big, 3) + 0.0016 * noise(small, 4)], 1)
    out = ss(np.abs(n[:, 0]), 0.12, 0.45) * ss(ax, 0.05, 0.09)
    thin = 0.80 + 0.35 * fbm(p / 0.045, 5)  # no crease keeps one depth
    d = 0.0088 * _sample(_wrinkles(s), y, z)
    # The shoulder lies over the ribs behind it, down to the elbow. Left of the curve is the upper side.
    d = d + thin * overlap(uv, ((-0.262, 0.300), (-0.243, 0.350), (-0.238, 0.425), (-0.256, 0.500), (-0.275, 0.560)), 0.0085, 0.0190)
    # The flank fold rises from the stifle, with a second line beside it.
    d = d + thin * overlap(uv, ((0.262, 0.600), (0.264, 0.530), (0.284, 0.445), (0.318, 0.385), (0.352, 0.345)), 0.0080, 0.0180, 0.7)
    d = d + thin * overlap(uv, ((0.222, 0.545), (0.232, 0.475), (0.258, 0.410), (0.290, 0.365)), 0.0070, 0.0065)
    # Where the arm leaves the chest, and the notch over the elbow.
    d = d + thin * overlap(uv, ((-0.345, 0.312), (-0.390, 0.318), (-0.430, 0.345), (-0.450, 0.390)), 0.0085, 0.0050)
    d = d + thin * overlap(uv, ((-0.262, 0.318), (-0.295, 0.300), (-0.340, 0.298)), 0.0070, 0.0055)
    d = d * out
    # Lower legs: one fold across the front of the hock, softer ones round the knee, tendons standing clear of the bone.
    f, h = y < -0.25, y > 0.36
    low = 1 - ss(z, 0.30, 0.34)
    wob = 0.009 * noise(p / 0.045, 6) + 0.0022 * noise(p / 0.014, 7)
    front, back = ss(-n[:, 1], -0.35, 0.45), ss(n[:, 1], -0.35, 0.45)
    broken = np.clip(0.60 + 0.9 * noise(p / np.array([0.035, 0.035, 0.016]), 8), 0, 1.2)
    def fold(v, w):
        return -np.exp(-(v / w) ** 2) + 0.75 * np.exp(-((v - 2.2 * w) / (1.6 * w)) ** 2)
    hv, kv = z - 0.60 * (y - 0.44) + wob, z + 0.25 * (y + 0.42) + wob
    d = d + low * h * front * (0.0042 * fold(hv - 0.226, 0.0052) + broken * (0.0024 * fold(hv - 0.247, 0.0042) + 0.0018 * fold(hv - 0.207, 0.0040) + 0.0020 * fold(hv - 0.270, 0.0045)))
    d = d + low * f * broken * (0.0020 * fold(kv - 0.236, 0.0060) + 0.0009 * fold(kv - 0.184, 0.0080) + 0.0013 * fold(kv - 0.206, 0.0040) + 0.0009 * fold(kv - 0.258, 0.0055))
    heel = z + 0.55 * (y - np.where(f, -0.400, 0.465)) + 0.6 * wob
    d = d + (f | h) * ss(z, 0.065, 0.095) * broken * (0.0026 * fold(heel - 0.098, 0.0040) + 0.0016 * fold(heel - 0.116, 0.0038))
    flat = ss(np.abs(n[:, 0]), 0.25, 0.70)
    d = d + flat * 2.0 * (crease(uv, ((0.522, 0.262), (0.524, 0.320), (0.500, 0.400)), 0.0110, 0.0026, 0.6)     # in front of the hamstring tendon
                          + crease(uv, ((0.506, 0.118), (0.508, 0.165), (0.520, 0.215)), 0.0070, 0.0013, 0.6)   # flexor tendon, hind
                          + crease(uv, ((-0.362, 0.110), (-0.358, 0.150), (-0.352, 0.200)), 0.0070, 0.0011, 0.6)  # and fore
                          + crease(uv, ((-0.345, 0.205), (-0.352, 0.255), (-0.375, 0.315)), 0.0120, 0.0013, 0.6))  # muscles of the forearm
    d = d + (f | h) * low * ss(z, 0.06, 0.09) * 0.0016 * fbm(p / 0.028, 34)  # lumpy, never a smooth tube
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
        r[i] = _side(q[i], m[i], s)
    tail = (y > 0.640) & (z > 0.735)
    trunk = ss(z, 0.27, 0.36)
    # Fat and muscle under the skin are never quite even; the skin over them is taut.
    r += trunk * (0.0016 * fbm(q / 0.085, 30) + 0.0003 * fbm(q / 0.030, 32))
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
