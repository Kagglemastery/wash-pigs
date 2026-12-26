"""Head, ears, jowl and neck front of the pig (only y < -0.42 is touched). shape() for the silhouette, detail() for the folds.

Ears: the source's natural ears are recovered, parameterised as leaves (u along, v across, h through) on a flat frame at
the root, then laid on a designed centreline whose frame turns from the source's upright ear to a forward and outward lop.
"""
import bpy, bmesh, pathlib, sys
import numpy as np
from mathutils import Vector, Matrix, Quaternion
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import pig_shape as P

S = P.smooth
unit = lambda a: np.asarray(a, float) / np.linalg.norm(a)
ROOT = np.array([.100, -.772, .703])                       # root of the ear leaf, source shape
D0 = np.array([.51999969, -.30689381, .79713017])          # root towards the tip
N0 = unit([.2645, -.8295, -.4919])                         # out of the concave face
V0 = np.cross(D0, N0)                                      # across the leaf, towards the rear lower lobe
LEN = .1535

# Centreline keys: (u / LEN, direction, normal of the concave face), written for a left ear. No two ears hang alike:
# the left one stands out sideways and dips at the tip, the right one lops forward and down over the cheek.
KEYS = {1: [(0.00, None, None),
            (0.28, (.66, -.46, .55), (.20, -.62, -.76)),
            (0.60, (.80, -.56, .02), (.02, -.30, -.95)),
            (1.05, (.62, -.60, -.50), (-.38, -.12, -.92))],
        -1: [(0.00, None, None),
             (0.26, (.56, -.66, .45), (.14, -.50, -.85)),
             (0.55, (.50, -.82, -.22), (-.10, .20, -.97)),
             (1.05, (.34, -.52, -.78), (-.42, .66, -.62))]}
# Outline: across-the-leaf scale of the source outline, front edge and rear edge, by u / LEN.
WIDE_U = [0, .15, .30, .50, .70, .85, .95, 1.1]
FRONT = [1.0, 1.10, 1.36, 1.58, 1.60, 1.24, 0.78, 0.45]
REAR = [1.0, 1.12, 1.38, 1.58, 1.52, 1.12, 0.70, 0.42]
LOBE = .023
SOFT = .4
STRETCH = 1.52


def bump(p, c, r):
    """Gaussian falloff around c; r is a radius or one per axis."""
    return np.exp(-(((p - np.asarray(c, float)) / np.asarray(r, float)) ** 2).sum(-1))


def natural():
    """Source vertices before pig_shape lops the ears, in the same order. Leaves the scene as it was."""
    before = set(bpy.data.objects)
    active, chosen = bpy.context.view_layer.objects.active, list(bpy.context.selected_objects)
    bpy.ops.import_scene.gltf(filepath=str(P.ROOT / 'SourceArt/pig/male.glb'))
    new = [o for o in bpy.data.objects if o not in before]
    src = next(o for o in new if o.type == 'MESH')
    bm = bmesh.new(); bm.from_mesh(src.data); bm.transform(src.matrix_world)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    p = np.array([v.co[:] for v in bm.verts], float)
    bm.free()
    for o in new:
        bpy.data.objects.remove(o)
    for o in chosen:
        o.select_set(True)
    bpy.context.view_layer.objects.active = active
    return p


def frame(d, n):
    d = unit(d); n = np.asarray(n, float); n = unit(n - d * (n @ d))
    return np.stack([d, np.cross(n, d), n], 1)     # right handed; the leaf's v axis is minus the second column


def ear(p, tip, e, seed, side):
    """New positions and blend weight for the left ear (mirror first for the right one)."""
    ln = np.linalg.norm(p[e[:, 0]] - p[e[:, 1]], axis=1)
    g = P.surface_distance(p, e, [tip], .26)
    w = S(np.where(np.isfinite(g), .235 - g, 0), 0, .035)
    k = np.nonzero(w > 0)[0]
    q = (p[k] - ROOT) @ np.stack([D0, V0, N0], 1)
    u, v, h = q.T
    rng = np.random.default_rng(seed); j = rng.uniform(-1, 1, 8)
    # The centreline: integrate the turning frame.
    n = 160; us = np.linspace(0, LEN * 1.15, n)
    R0 = np.stack([D0, -V0, N0], 1)
    keys = [(a, Matrix((frame(np.add(d, .055 * j[3:6] * min(1, a)), m) if d else R0).tolist()).to_quaternion()) for a, d, m in KEYS[side]]
    qs = []
    for x in us / LEN:
        i = max(0, min(len(keys) - 2, sum(x >= a for a, _ in keys) - 1))
        a, b = keys[i], keys[i + 1]
        t = min(1, max(0, (x - a[0]) / (b[0] - a[0])))
        qs.append(a[1].slerp(b[1], t))
    qa = np.array([list(x) for x in qs])
    for i in range(1, n):
        if qa[i] @ qa[i - 1] < 0: qa[i] *= -1
    ker = np.hanning(33); ker /= ker.sum()
    qa = np.stack([np.convolve(np.pad(c, 16, mode='edge'), ker, 'valid') for c in qa.T], 1)
    R = np.array([np.array(Quaternion(x).normalized().to_matrix()) for x in qa])
    stretch = 1 + (STRETCH - 1) * S(us / LEN, .05, .4) + .7 * S(us / LEN, .78, .95)     # drawn out to a point
    C = np.zeros((n, 3)); C[1:] = np.cumsum(R[:-1, :, 0] * (stretch[:-1] * np.diff(us))[:, None], 0)
    # The rear lobe hangs below the root: it starts to turn earlier, so the rim does not buckle at the hinge.
    lead = u + .015 * S(v, .015, .075) * S(u, -.065, -.01) * S(.10 - u, 0, .07)
    f = np.clip(lead / us[1], 0, n - 1.001); i = f.astype(int); t = (f - i)[:, None]
    c = C[i] * (1 - t) + C[i + 1] * t
    r = R[i] * (1 - t[..., None]) + R[i + 1] * t[..., None]
    un = np.clip(u / LEN, 0, 1.1)
    on = np.maximum(S(un, 0, .4), .8 * S(v, .02, .08) * S(u, -.04, .01))
    m = S(v, -.02, .03)
    vv = v * (np.interp(un, WIDE_U, FRONT) * (1 - m) + np.interp(un, WIDE_U, REAR) * m) + .016 * S(un, .35, 1)   # the tip sits mid leaf
    hh = h.copy()
    # Leaf shape: the source cup opens a little, the rims wander, the middle sags.
    half = .088 - .062 * un ** 1.6
    e_ = np.clip(np.abs(v - .014 * (1 - un)) / half, 0, 1.2)
    phase = un * 6.5 + j[0] * 2 + np.sign(v) * 1.7
    hh = hh * (1 - .35 * on * S(e_, .2, 1))
    lobe = S(v, .025, .080) * S(u, -.045, .005) * S(.12 - u, 0, .06)
    hh -= lobe * LOBE * (1 - 5 * np.clip(u, 0, .1))        # and lies flat instead of hanging as a flap; thickness is kept
    hh += on * S(1.02 - un, 0, .3) * S(e_, .40, 1.05) * (.0060 * np.sin(phase) + .003 * np.sin(1.9 * phase + j[1] * 3))
    hh += on * .004 * np.sin(vv * 38 + j[2] * 2) * S(un, .3, .8)
    hh += on * .013 * S(e_, .50, 1.05) * S(-v, 0, .02) * S(un, .12, .4) * S(1.0 - un, 0, .25)      # the front rim rolls in
    along = (u - np.maximum(lead, 0))
    out = ROOT + c + r[:, :, 0] * along[:, None] + r[:, :, 1] * -vv[:, None] + r[:, :, 2] * hh[:, None]
    return k, out, w[k], np.maximum(.34 * S(un, .55, .85), SOFT * S(v, .03, .07) * S(u, -.05, -.01))


def settle(new, k, wt, e, n):
    """Even out the crowded rim at the tip and at the rear lobe."""
    at = np.full(n, -1); at[k] = np.arange(len(k)); f = at[e]; f = f[(f >= 0).all(1)]
    return P.relax(new, f, wt, 12)


def widen(a):
    """The x scale reshape() gives the head and trunk."""
    return 1 + S(a[:, 2], .26, .42) * (.07 + .11 * np.exp(-((a[:, 1] - .02) / .36) ** 2))


def ears(p, e):
    global EARW
    EARW = np.zeros(len(p))
    s = natural()
    x, y, z = np.abs(s[:, 0]), s[:, 1], s[:, 2]
    raw = s.copy()
    for m, seed in ((1, 3), (-1, 8)):
        q = raw * (m, 1, 1)
        tip = int(np.where((q[:, 0] > .09) & (y < -.70) & (y > -.95), z, -1).argmax())
        k, out, w, u_ = ear(q, tip, e, seed, m)
        base = q[k] * np.stack([widen(q[k]), np.ones(len(k)), np.ones(len(k))], 1); out = base + (out - q[k])
        new = base + (out - base) * w[:, None]
        new = settle(new, k, u_, e, len(p))
        p[k] = new * (m, 1, 1); EARW[k] = S(w, 0, .6)
    return p


GROW = .055                                                # the face is this much longer than the source's
_Y = np.linspace(-1.2, 0, 2401)


def longer(y):
    """Longer nasal bone and jaw between the eye and the disc; the disc itself moves as one piece."""
    return y - GROW * S(-y, .850, 1.0)


def shorter(y):
    return np.interp(y, longer(_Y), _Y)


# Folds deep enough to be modelled in the mesh, as (y, z) polylines in the short face: points, width, depth.
FOLDS = [([(-.880, .604), (-.866, .622), (-.842, .630), (-.815, .624), (-.792, .606)], .0060, .0050),    # over the upper lid
         ([(-.874, .592), (-.855, .578), (-.830, .574), (-.804, .582), (-.782, .598)], .0060, .0045),    # bag under the eye
         ([(-.888, .580), (-.872, .560), (-.846, .546), (-.812, .540)], .0100, .0028),                   # tear groove to the cheek
         ([(-.884, .628), (-.860, .648), (-.828, .652), (-.796, .636)], .0080, .0035),                   # brow
         ([(-.905, .470), (-.882, .480), (-.864, .496), (-.856, .520)], .0060, .0050),                   # mouth corner
         ([(-.850, .440), (-.832, .470), (-.826, .505), (-.836, .535)], .0100, .0040),
         ([(-.790, .400), (-.762, .440), (-.748, .490), (-.752, .540)], .0120, .0035),                   # jowl
         ([(-.690, .375), (-.668, .430), (-.655, .490), (-.655, .560), (-.668, .615)], .0110, .0065),    # behind the jaw
         ([(-.640, .375), (-.618, .430), (-.606, .500), (-.610, .570)], .0100, .0055)]


def skull(p):
    """Skull, snout, jowl and throat. x is treated as mirrored; the ears are skipped by the caller."""
    q = p.copy(); side = np.where(q[:, 0] >= 0, 1., -1.); q[:, 0] = np.abs(q[:, 0]); o = q.copy()
    x, y, z = o.T
    # Snout: thicker, a broader disc, and a longer dished bridge.
    c = np.interp(y, [-1.03, -.90, -.84], [.488, .492, .50])
    a = .045 * S(-y, .90, .99) - .045 * np.exp(-((y + .935) / .030) ** 2)     # waisted behind the disc: no swollen ring     # fuller just behind the rim, so it is no trumpet
    a = a * S(np.hypot(x, z - c), .015, .035)
    q[:, 0] += x * a * .9
    q[:, 2] += (z - c) * a
    q[:, 2] -= .006 * bump(o, (.03, -.870, .405), (.06, .05, .035))           # deeper chin and lower jaw
    q[:, 1] += .010 * S(-y, .985, 1.03) * S(z, .475, .52)                     # the top rim stands less proud
    q[:, 2] += .005 * bump(o, (0, -.998, .525), (.05, .020, .020))
    q[:, 2] -= .008 * np.exp(-((y + .905) / .035) ** 2) * S(z, .50, .56) * S(.075 - x, 0, .05)
    # Forehead slightly fuller between the eyes and the poll.
    q += np.array([0, -.35, .9]) * (.009 * bump(o, (0, -.80, .725), (.055, .05, .06)))[:, None]
    # Cheekbone from under the eye back to the ear, with hollows above the muzzle and behind the eye.
    q += np.array([.9, -.3, .1]) * (.010 * bump(o, (.125, -.775, .565), (.05, .055, .024)))[:, None]
    q += np.array([.9, -.3, .1]) * (.006 * bump(o, (.105, -.835, .555), (.04, .035, .020)))[:, None]
    q -= np.array([1., -.1, 0]) * (.009 * bump(o, (.075, -.885, .528), (.04, .030, .028)))[:, None]
    # Upper lip and lower lip volumes.
    q += np.array([.9, 0, -.4]) * (.002 * bump(o, (.066, -.93, .478), (.03, .035, .018)))[:, None]
    # The muzzle runs straight back from the disc: take out the pouch beside it.
    q -= np.array([1., 0, -.2]) * (.011 * bump(o, (.068, -.918, .487), (.035, .030, .032)))[:, None]
    # Jowl: full, but the jaw runs on in one line into neck and brisket, with only a shallow crease behind it.
    q += np.array([.55, 0, -.85]) * (.013 * bump(o, (.105, -.705, .425), (.085, .070, .070)))[:, None]
    q += np.array([.8, 0, .1]) * (.007 * bump(o, (.16, -.70, .50), (.06, .07, .07)))[:, None]
    line = np.interp(z, [.34, .42, .50, .58, .66], [-.628, -.612, -.603, -.606, -.625])
    dip = np.exp(-((y - line) / .017) ** 2) * S(.64 - z, 0, .14)
    q[:, 0] -= .003 * dip * S(x, .04, .12)
    q[:, 2] += .006 * dip * S(.47 - z, 0, .08)
    q += np.array([.6, 0, -.7]) * (.005 * bump(o, (.10, -.555, .40), (.09, .036, .075)))[:, None]
    # Lids a little apart, so the eye reads as open from hosing distance.
    q[:, 2] += np.where(side > 0, 1, .7) * (.0032 * bump(o, (.064, -.832, .610), (.030, .017, .0065)) - .0036 * bump(o, (.064, -.832, .592), (.030, .017, .0060)))
    # The eye lies in a socket: brow and cheekbone stand out round it, and the lids sink between them.
    q[:, 0] -= .0100 * bump(o, (.062, -.834, .600), (.05, .030, .020))
    q += np.array([.8, -.2, .5]) * (.0075 * bump(o, (.062, -.828, .642), (.032, .048, .017)))[:, None]
    q += np.array([.9, -.3, .1]) * (.0025 * bump(o, (.085, -.810, .563), (.05, .050, .018)))[:, None]
    # A longer, bonier muzzle: flat sides, a firm edge along the bridge.
    q[:, 2] += .006 * bump(o, (0, -.905, .580), (.040, .045, .035))
    # Folds, unequal left and right.
    near = S(x, .035, .06) * S(.24 - x, 0, .03)
    wy, wz = o[:, 1] + .006 * wobble(p, 7, 71), o[:, 2] + .006 * wobble(p, 7, 72)
    d = np.zeros(len(q))
    for i, (pts, w, h) in enumerate(FOLDS):
        d += crease(wy, wz, pts, w, h) * np.clip(.95 + .45 * wobble(p, 5, 80 + i), .3, 1.5)
    q[:, 0] += d * near
    q[:, 1] = longer(q[:, 1])
    q[:, 0] *= side
    return q


def shape(p, e):
    p0 = p; p = p.copy()
    p = ears(p, e)
    on = S(-p0[:, 1], .42, .50)[:, None]
    return p + (skull(p0) - p0) * on * (1 - EARW)[:, None]


def thin(ob, e):
    """Bring the two faces of each ear leaf together, never by more than a third of the way through."""
    from mathutils.bvhtree import BVHTree
    me = ob.data; me.update()
    p = P.coords(ob)
    tree = BVHTree.FromPolygons([tuple(v) for v in p], [list(f.vertices) for f in me.polygons])
    n = np.array([v.normal[:] for v in me.vertices], float)
    d = np.zeros(len(p))
    for i in np.nonzero(EARW > .01)[0]:
        inward = Vector(-n[i])
        hit = tree.ray_cast(Vector(p[i]) + inward * 1e-4, inward, .05)
        if hit[3] is not None:
            d[i] = min(.0060, .38 * (hit[3] + 1e-4))
    q = P.relax(p - n * (d * EARW)[:, None], e, .4 * EARW, 3)
    P.put(ob, q)


def wobble(p, f, s):
    """Smooth pseudo-random field in about -1..1; f is roughly cycles per unit, s a seed."""
    r = np.random.default_rng(s); o = 0
    for i in range(5):
        k = r.normal(size=3); k *= f * 6.283 * r.uniform(.6, 1.5) / np.linalg.norm(k)
        o = o + np.sin(p @ k + r.uniform(0, 6.28))
    return o / 3


# Creases on the side of the head as (y, z) polylines: points, width, depth.
SIDE = [([(-.874, .610), (-.858, .625), (-.838, .629), (-.815, .622), (-.797, .607)], .0032, .0030),    # upper lid fold
        ([(-.868, .634), (-.845, .643), (-.818, .637), (-.798, .624)], .0040, .0022),
        ([(-.866, .588), (-.848, .580), (-.828, .580), (-.808, .588)], .0030, .0026),                   # under the eye
        ([(-.872, .578), (-.850, .567), (-.824, .565), (-.798, .574)], .0050, .0014),
        ([(-.806, .603), (-.788, .606), (-.768, .604)], .0030, .0013),                                  # crow's feet
        ([(-.806, .596), (-.786, .592), (-.764, .584)], .0034, .0012),
        ([(-.902, .474), (-.884, .481), (-.868, .490), (-.858, .503)], .0036, .0036),                   # mouth corner
        ([(-.872, .468), (-.856, .482), (-.850, .502), (-.856, .522)], .0060, .0022),
        ([(-.846, .455), (-.832, .475), (-.830, .500)], .0060, .0018),
        ([(-.640, .350), (-.616, .400), (-.603, .470), (-.603, .540), (-.618, .600)], .0065, .0030),    # behind the jowl
        ([(-.596, .350), (-.578, .400), (-.568, .460), (-.570, .520)], .0060, .0022),
        ([(-.660, .372), (-.640, .420), (-.628, .480), (-.632, .530)], .0050, .0032),
        ([(-.555, .360), (-.540, .410), (-.535, .470)], .0060, .0032),
        ([(-.735, .392), (-.700, .398), (-.665, .412)], .0060, .0025)]


def crease(a, b, pts, w, depth, taper=True):
    """Pinched groove with raised lips along a 2D polyline; it fades at both ends."""
    pts = np.array(pts, float); t = np.linspace(0, 1, len(pts)); f = np.linspace(0, 1, 4 * len(pts))
    kn = np.stack([np.interp(f, t, pts[:, i]) for i in (0, 1)], 1)
    for _ in range(4):
        kn[1:-1] = (kn[:-2] + 2 * kn[1:-1] + kn[2:]) / 4
    best = np.full(len(a), 9.); at = np.zeros(len(a)); q = np.stack([a, b], 1)
    for i in range(len(kn) - 1):
        s = kn[i + 1] - kn[i]; u = np.clip(((q - kn[i]) @ s) / (s @ s), 0, 1)
        d = np.linalg.norm(q - kn[i] - u[:, None] * s, axis=1); m = d < best
        best[m] = d[m]; at[m] = (i + u[m]) / (len(kn) - 1)
    end = S(at, 0, .3) * S(1 - at, 0, .3)
    r = best / w
    return depth * end * (-1 / (1 + r ** 2) ** 1.5 + .45 * np.exp(-((r - 2.2) / 1.2) ** 2))


def detail(p, n):
    p = p.copy(); p[:, 1] = shorter(p[:, 1])                  # the creases are placed on the short face
    d = np.zeros(len(p))
    k = np.nonzero(p[:, 1] < -.42)[0]
    q, m = p[k], n[k]
    x, y, z = np.abs(q[:, 0]), q[:, 1], q[:, 2]
    o = np.zeros(len(k))
    wy, wz = q[:, 1] + .0045 * wobble(q, 11, 1), q[:, 2] + .0045 * wobble(q, 11, 2)
    lateral = S(x, .035, .055) * S(.205 - x, 0, .02) * S(np.abs(m[:, 0]), .15, .45)
    gain = .95 + .35 * wobble(q, 9, 3)
    for pts, w, h in SIDE:
        o += crease(wy, wz, pts, w, h) * gain * lateral
    # Loose skin round the socket: broken arcs under and behind the eye, and across the cheek below them.
    ey, ez = wy + .834, wz - .600
    rad, ang = np.hypot(ey, 1.25 * ez), np.arctan2(-ez, ey)                       # 0 to the rear, pi / 2 straight down
    f = np.abs(np.sin(np.pi * (rad ** .8 * .55 + .0085 * wobble(q, 8, 90)) / .0125))
    arcs = S(rad, .021, .031) * S(.092 - rad, 0, .035) * S(ang, -.7, -.1) * S(3.0 - ang, 0, .6)
    o += lateral * arcs * .0030 * (.45 - np.exp(-(f / .42) ** 2)) * np.clip(.35 + 1.1 * wobble(q, 14, 91), 0, 1.4)
    # Creases that run from the cheek to the corner of the jaw.
    f = np.abs(np.sin(np.pi * (.80 * y - .60 * z + .012 * wobble(q, 8, 92)) / .021))
    slack = S(-y, .66, .72) * S(y, -.89, -.84) * S(z, .40, .45) * S(.585 - z, 0, .05)
    o += lateral * slack * .0022 * (.35 - np.exp(-(f / .36) ** 2)) * np.clip(.15 + 1.0 * wobble(q, 9, 93), 0, 1.3)
    # Snout bridge: a few separate transverse wrinkles, each with its own depth, length and wander.
    band = S(m[:, 2], .15, .5) * S(z, .50, .515)
    for i, (at, w, h, half) in enumerate([(-1.021, .0024, .0014, .040), (-1.010, .0030, .0024, .046), (-.996, .0028, .0016, .034), (-.984, .0036, .0026, .044),
                                          (-.967, .0040, .0017, .030), (-.950, .0050, .0018, .038), (-.926, .0065, .0014, .034)]):
        c = q[:, 0] - .012 * np.sin(i * 2.4)
        r = np.abs(y - at + 3.2 * c ** 2 + .0055 * wobble(q, 12, 20 + i)) / w
        o += .65 * band * S(half - np.abs(c), 0, .022) * h * (.75 + .4 * wobble(q, 16, 40 + i)) * (.4 * np.exp(-((r - 2) / 1.1) ** 2) - 1 / (1 + r ** 2) ** 1.5)
    # Loose skin on jowl and throat: broad, broken folds running up and back.
    loose = S(-y, .50, .56) * S(y, -.80, -.70) * S(.56 - z, 0, .10) * S(x, .02, .06)
    s = y * .93 + z * .30 + .012 * wobble(q, 7, 10)
    f = np.sin(s * 6.283 / .026 + 1.6 * wobble(q, 9, 11))
    o += loose * .0013 * (.35 - np.abs(f) ** .7) * np.clip(.4 + wobble(q, 10, 12), 0, 1.3)
    # Ear: faint branching ridges on the skin of the leaf, and a slightly uneven surface.
    leaf = S(x, .185, .215) * S(z, .60, .64) * S(-y, .66, .70)
    f = np.abs(wobble(q * (.55, 1, 1), 16, 60))
    o += leaf * (.0004 * np.exp(-(f / .22) ** 2) + .0007 * wobble(q, 13, 61))
    # Brow: two or three oblique furrows between the eyes, unequal left and right.
    fx = q[:, 0] + .005 * wobble(q, 9, 13); fz = z + .005 * wobble(q, 9, 14); up = S(-m[:, 1], .2, .6)
    for pts, w, h in [([(.020, .625), (.024, .650), (.034, .672), (.040, .690)], .0055, .0024), ([(-.018, .632), (-.026, .655), (-.032, .680)], .0060, .0022),
                      ([(.046, .640), (.050, .662), (.062, .680)], .0050, .0016), ([(-.046, .636), (-.054, .662), (-.060, .688)], .0055, .0018),
                      ([(-.022, .612), (.002, .606), (.024, .614)], .0055, .0016)]:
        o += .55 * crease(fx, fz, pts, w, h) * up * S(-y, .74, .78) * S(y, -.93, -.90)
    d[k] = o * S(-y, .42, .50)
    return d
