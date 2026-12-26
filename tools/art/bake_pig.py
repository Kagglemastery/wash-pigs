"""Paint and bake the pig's textures from 3D fields, so there are no seams.

blender -b --factory-startup -P tools/art/bake_pig.py -- [--size 4096] [--sculpt a.py b.py ...] [--out DIR]
Writes:
  T_Pig_BC.png    clean skin colour, sRGB
  T_Pig_N.png     sculpted folds, crepe, pores and hair, DirectX normal
  T_Pig_ORM.png   occlusion, roughness, metallic, linear
  T_Pig_Mud.png   R wash threshold (0 clears first), G bristle clumps, B thickness, linear

The coat is real strands: guided over the skin, wet-clumped, then drawn into the UV map, crossing seams.
Sculpt modules may define shape(p, e) -> p and detail(p, n) -> displacement, in source units after reshape().
"""
import argparse, importlib.util, sys, time, pathlib
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree
import pig_shape as P

OUT = P.ROOT / "SourceArt" / "textures"
SCULPT = [str(HERE / "pig_head.py"), str(HERE / "pig_body.py")]

# Facial landmarks in source units (as in pig_shape and the sculpt modules), +x side. Update when the head changes.
EYE = (0.0518, -0.8363, 0.6015)   # centre of the eyeball
EYE_R = 0.0092                    # visible eyeball radius
LID_R = (0.0125, 0.028)           # pink lid rim: full inside, gone outside
NOSTRIL = (0.0169, -1.0850, 0.4850)
NOSTRIL_R = (0.0056, 0.0100)
SNOUT_Y = (-0.998, -1.060)        # bare rosy disc starts, is complete
FACE_Y = (-0.70, -0.82)           # yellow face staining starts, is complete
EAR_RUB = (0.13125, -0.68125, 0.6250)  # flushed patch behind the ear base


def metres(v):
    return tuple(float(q) * P.SCALE for q in v)


class Graph:
    """Small helpers for building a shader from math on object position."""

    def __init__(self, tree):
        self.t = tree
        self.pos = self.node("ShaderNodeNewGeometry").outputs["Position"]
        self.x, self.y, self.z = self.node("ShaderNodeSeparateXYZ", self.pos).outputs
        self.ax = self.m("ABSOLUTE", self.x)

    def node(self, kind, *ins, **props):
        n = self.t.nodes.new(kind)
        for k, v in props.items():
            setattr(n, k, v)
        for i, v in enumerate(ins):
            self.put(v, n.inputs[i])
        return n

    def put(self, v, s):
        if isinstance(v, bpy.types.NodeSocket):
            self.t.links.new(v, s)
        elif v is not None:
            s.default_value = v

    def m(self, op, a, b=0.0, c=0.0):
        return self.node("ShaderNodeMath", a, b, c, operation=op).outputs[0]

    def add(self, *v):
        r = v[0]
        for q in v[1:]:
            r = self.m("ADD", r, q)
        return r

    def mul(self, *v):
        r = v[0]
        for q in v[1:]:
            r = self.m("MULTIPLY", r, q)
        return r

    def step(self, v, a, b, lo=0.0, hi=1.0):
        return self.node("ShaderNodeMapRange", v, a, b, lo, hi, interpolation_type="SMOOTHSTEP").outputs[0]

    def noise(self, freq, detail=3, rough=0.5, warp=0.0):
        """freq is cycles per meter on x, y, z."""
        p = self.node("ShaderNodeVectorMath", self.pos, freq if isinstance(freq, tuple) else (freq,) * 3, operation="MULTIPLY").outputs[0]
        n = self.t.nodes.new("ShaderNodeTexNoise")
        for k, v in (("Vector", p), ("Scale", 1.0), ("Detail", detail), ("Roughness", rough), ("Distortion", warp)):
            self.put(v, n.inputs[k])
        return n.outputs[0]

    def mix(self, f, a, b):
        n = self.node("ShaderNodeMix", data_type="RGBA")
        for s, v in zip([i for i in n.inputs if i.enabled], (f, a, b)):
            self.put((*v, 1) if isinstance(v, tuple) and len(v) == 3 else v, s)
        return next(o for o in n.outputs if o.enabled)

    def ball(self, c, r0, r1):
        """1 inside r0, 0 outside r1, mirrored in x."""
        p = self.node("ShaderNodeCombineXYZ", self.ax, self.y, self.z).outputs[0]
        d = self.node("ShaderNodeVectorMath", p, c, operation="DISTANCE").outputs["Value"]
        return self.step(d, r0, r1, 1.0, 0.0)


def smooth(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def waves(p, freq, seed, n=14):
    """Smooth aperiodic field, about -1..1: sines in random directions, one octave wide."""
    r = np.random.default_rng(seed)
    k = unit(r.normal(size=(n, 3))) * (freq * r.uniform(0.55, 1.6, n))[:, None] * 2 * np.pi
    return np.sin(p @ k.T + r.uniform(0, 6.3, n)).sum(1) / np.sqrt(n / 2) / 1.6


def flow(p, n, ear, tips):
    """Lie of the coat: back and down over the trunk, down the legs, out along the ears, with whorls."""
    x, y, z = p.T
    ax = np.abs(x)
    flank = smooth(z, 0.62, 0.40)
    d = np.stack([np.sign(x) * 0.25 * smooth(ax, 0.0, 0.10), np.ones_like(y), -0.18 - 0.95 * flank], 1)
    leg = smooth(z, 0.33, 0.22)[:, None]
    d = d * (1 - leg) + np.array([0, 0.25, -1.0]) * leg
    face = smooth(y, -0.56, -0.68)[:, None]
    d = d * (1 - face) + np.stack([np.sign(x) * 0.5, np.full_like(y, 0.8), 0.45 + 0 * z], 1) * face
    out = unit(tips[(x < 0).astype(int)] - p)
    w = smooth(ear, 0.05, 0.35)[:, None]
    d = d * (1 - w) + out * w
    d = unit(d - n * (d * n).sum(1, keepdims=True))
    side = np.cross(n, d)
    turn = 0.42 * waves(p, 2.6, 3) + 0.24 * waves(p, 8, 4) + 0.10 * waves(p, 24, 5)
    for c, r, s in ((np.array([0.10, 0.26, 0.60]), 0.13, 1.5), (np.array([-0.12, 0.20, 0.56]), 0.11, -1.3), (np.array([-0.17, -0.27, 0.45]), 0.09, 1.2), (np.array([0.165, -0.33, 0.42]), 0.08, -1.1)):
        turn = turn + s * np.exp(-((p - c) ** 2).sum(1) / r ** 2)
    turn = turn * (1 - 0.7 * w[:, 0])
    return d * np.cos(turn)[:, None] + side * np.sin(turn)[:, None]


class Skin:
    """Triangles of the game mesh with their UV frames, for drawing strokes in the texture."""

    def __init__(self, ob, ear):
        me = ob.data
        me.calc_loop_triangles()
        tri = np.empty(len(me.loop_triangles) * 3, "i4"); me.loop_triangles.foreach_get("vertices", tri)
        lp = np.empty_like(tri); me.loop_triangles.foreach_get("loops", lp)
        uv = np.empty(len(me.loops) * 2, "f4"); me.uv_layers.active.data.foreach_get("uv", uv)
        nv = np.empty(len(me.vertices) * 3, "f4"); me.vertices.foreach_get("normal", nv)
        self.p, self.ear = P.coords(ob), ear
        self.tri = tri.reshape(-1, 3)
        self.uv = uv.reshape(-1, 2)[lp.reshape(-1, 3)].astype("f8")
        self.nv = nv.reshape(-1, 3)
        a, b, c = (self.p[self.tri[:, i]] for i in range(3))
        cr = np.cross(b - a, c - a)
        self.area = np.linalg.norm(cr, axis=1) / 2
        self.fn = unit(cr)
        du = np.stack([self.uv[:, 1] - self.uv[:, 0], self.uv[:, 2] - self.uv[:, 0]], 2)
        det = np.linalg.det(du)
        ok = np.abs(det) > 1e-14
        du[~ok] = np.eye(2)
        self.jac = np.stack([b - a, c - a], 2) @ np.linalg.inv(du)  # dp/duv, 3x2
        self.jac[~ok] = 0
        self.ok = ok
        self.bvh = BVHTree.FromPolygons(self.p.tolist(), self.tri.tolist(), all_triangles=True)
        self.tips = np.array([self.p[np.argmax(np.where(self.p[:, 0] * s > 0, ear, -1) - 1e-3 * self.p[:, 2])] for s in (1, -1)])

    def bary(self, f, q):
        a, b, c = (self.p[self.tri[f, i]] for i in range(3))
        n, A = self.fn[f], np.maximum(self.area[f], 1e-14) * 2
        w1 = (np.cross(q - a, c - a) * n).sum(1) / A
        w2 = (np.cross(b - a, q - a) * n).sum(1) / A
        return np.stack([1 - w1 - w2, w1, w2], 1)

    def scatter(self, n, rng):
        f = rng.choice(len(self.tri), n, p=self.area / self.area.sum())
        r = rng.random((n, 2)); s = np.sqrt(r[:, 0])
        w = np.stack([1 - s, s * (1 - r[:, 1]), s * r[:, 1]], 1)
        return f, np.einsum("ij,ijk->ik", w, self.p[self.tri[f]]), self.at(self.ear, f, w)

    def at(self, v, f, w):
        return np.einsum("ij,ij...->i...", w, v[self.tri[f]])

    def snap(self, q):
        f, r = np.empty(len(q), "i4"), np.empty_like(q)
        near = self.bvh.find_nearest
        for i, v in enumerate(q.tolist()):
            c, _, k, _ = near(v)
            f[i], r[i] = k, c
        return f, r


def strokes(skin, size, f, q, d, half, width, t, dt, amp, rand):
    """Draw short capsules, tallest wins. Returns height and the random number of the winner."""
    J = skin.jac[f]
    side = unit(np.cross(skin.fn[f], d))
    A = np.stack([np.einsum("ij,ijk->ik", d, J), np.einsum("ij,ijk->ik", side, J)], 1) / size  # metres per texel
    uv = np.einsum("ij,ijk->ik", skin.bary(f, q), skin.uv[f]) * size - 0.5
    good = skin.ok[f] & (np.abs(np.linalg.det(A)) > 1e-14)
    inv = np.zeros_like(A); inv[good] = np.linalg.inv(A[good])
    texel = np.sqrt(np.abs(np.linalg.det(A)))
    wide = np.maximum(width, 0.75 * texel)
    amp = amp * np.minimum(1, width / wide)
    reach = np.abs(inv[:, :, 0]) * half[:, None] + np.abs(inv[:, :, 1]) * wide[:, None]
    rad = np.ceil(reach.max(1)).astype(int)
    good &= np.isfinite(reach).all(1) & (rad >= 0) & (rad < 60)
    buf = np.zeros(size * size, "u4")
    key = (rand * 65535).astype("u4")
    for r in np.unique(rad[good]):
        idx = np.where(good & (rad == r))[0]
        o = np.stack(np.meshgrid(np.arange(-r, r + 1), np.arange(-r, r + 1), indexing="xy"), -1).reshape(-1, 2)
        for s in range(0, len(idx), max(1, 4_000_000 // len(o))):
            i = idx[s:s + max(1, 4_000_000 // len(o))]
            c = np.round(uv[i]).astype("i4")
            off = (c[:, None] + o[None]) - uv[i][:, None]
            a = np.einsum("ij,ikj->ik", A[i, 0], off).astype("f4")
            b = np.einsum("ij,ikj->ik", A[i, 1], off).astype("f4")
            hit = (np.abs(a) < half[i, None]) & (np.abs(b) < wide[i, None])
            u, k = np.nonzero(hit)
            a, b, i = a[u, k], b[u, k], i[u]
            along = np.clip(t[i] + a * dt[i], 0, 1)
            taper = np.clip((1 - along) / 0.55, 0, 1) * np.clip(along / 0.22 + 0.15, 0, 1)
            h = amp[i] * (1 - (b / wide[i]) ** 2) * taper
            px = (c[u] + o[k]) % size
            np.maximum.at(buf, px[:, 1].astype("i8") * size + px[:, 0], ((np.clip(h, 0, 1) * 65535).astype("u4") << 16) | key[i])
    buf = buf.reshape(size, size)
    return (buf >> 16).astype("f4") / 65535, (buf & 65535).astype("f4") / 65535 * (buf > 65535)


def coat(skin, size, count=420000, seed=7):
    """Grow the wet coat. Returns strand height, strand shade, clump height, each size x size."""
    rng = np.random.default_rng(seed)
    f, p, ear = skin.scatter(count, rng)
    n = unit(skin.at(skin.nv, f, skin.bary(f, p)))
    x, y, z = p.T
    face = smooth(y, -0.56, -0.66)
    leg = smooth(z, 0.30, 0.20)
    snout = smooth(y, *(v * P.SCALE for v in SNOUT_Y))
    eye = np.linalg.norm(np.stack([np.abs(x), y, z], 1) - metres(EYE), axis=1)
    patchy = 0.62 + 0.38 * waves(p, 5, 11) + 0.18 * waves(p, 19, 12)
    keep = np.clip(patchy, 0.25, 1) * (1 - 0.8 * smooth(ear, 0.1, 0.4)) * (1 - 0.95 * snout) * smooth(eye, 0.011, 0.02) * smooth(z, 0.04, 0.06)
    keep *= 0.78 + 0.5 * np.maximum(face, 0.7 * leg)  # finer, denser hair on the face and legs
    keep *= 1 - 0.6 * smooth(z, 0.30, 0.25) * smooth(np.abs(x), 0.11, 0.05) * (np.abs(y) < 0.3)
    k = rng.random(count) < keep
    f, p, n, ear, face, leg = (v[k] for v in (f, p, n, ear, face, leg))
    N = len(p)
    d = flow(p, n, ear, skin.tips)
    length = (0.021 - 0.013 * face - 0.009 * leg - 0.012 * smooth(ear, 0.1, 0.4)) * rng.lognormal(0, 0.28, N)
    # Wet hair gathers into tufts: neighbours lean towards the nearest leader's tip.
    lead = rng.random(N) < 0.085
    L = np.where(lead)[0]
    tree = KDTree(len(L))
    for i, v in enumerate(p[L].tolist()):
        tree.insert(v, i)
    tree.balance()
    own = L[np.array([tree.find(v)[1] for v in p.tolist()])]
    gap = p[own] - p
    pull = np.clip(0.55 + 0.5 * waves(p, 9, 13), 0.05, 0.95) * smooth(np.linalg.norm(gap, axis=1), 0.016, 0.006) * (1 - 0.6 * leg)
    jitter = np.cross(n, d) * rng.normal(0, 0.16, N)[:, None]
    dirn = unit(d + jitter)
    dirn = np.where(pull[:, None] > 0.02, unit(dirn * (1 - 0.6 * pull[:, None]) + d[own] * 0.6 * pull[:, None]), dirn)
    bend = np.cross(n, dirn) * (rng.normal(0, 0.22, N) + 0.22 * waves(p, 14, 15))[:, None]
    steps = 6
    width = rng.uniform(0.00016, 0.00034, N) * (1 + 0.6 * pull) * (1 - 0.42 * np.maximum(face, 0.7 * leg))
    amp = rng.uniform(0.35, 1.0, N) * (1 - 0.30 * np.maximum(face, 0.6 * leg))
    rand = rng.random(N)

    def walk(root, dirn, bend, gap, pull, length, width, amp, rand, name):
        Q = []
        for i in range(steps):
            t = i / (steps - 1)
            Q.append(root + dirn * (length * t)[:, None] + bend * (length * t * t)[:, None] + gap * (0.85 * pull * smooth(t, 0.1, 1.0))[:, None])
        Q = np.stack(Q, 1)
        fq, sq = skin.snap(Q.reshape(-1, 3))
        sq = sq.reshape(Q.shape)
        tan = np.gradient(sq, axis=1).reshape(-1, 3)
        seg = np.linalg.norm(tan, axis=1)
        fn = skin.fn[fq]
        tan = unit(tan - fn * (tan * fn).sum(1, keepdims=True))
        rep = lambda v: np.repeat(v, steps)
        seg = np.minimum(seg, rep(length) / 3)
        t = np.tile(np.linspace(0, 1, steps), len(root))
        return strokes(skin, size, fq, sq.reshape(-1, 3), tan, seg * 0.56, rep(width), t, 1 / (steps - 1) / np.maximum(seg, 1e-6), rep(amp), rep(rand))

    height, shade = walk(p, dirn, bend, gap, pull, length, width, amp, rand, "hair")
    m = lead | (rng.random(N) < 0.09)
    cl = walk(p[m], d[m], bend[m] * 0.5, gap[m] * 0, pull[m] * 0, length[m] * 1.1, 0.0007 + 0.0014 * rng.random(m.sum()) ** 2, rng.uniform(0.25, 1.0, m.sum()), rand[m], "clump")[0]
    return height, shade, cl


def marks(skin, size, seed=21):
    """Ear veins, fresh scratches and healed scratches, each grown as wandering lines over the skin."""
    rng = np.random.default_rng(seed)
    sets = [[], [], []]

    def grow(kind, q, d, n, half, amp, step, wander, fork=0.0, steer=0.0, depth=0):
        for i in range(n):
            (c,), (v,) = skin.snap(q[None])
            nv = skin.fn[c]
            d = d - nv * (d @ nv)
            d = d / max(np.linalg.norm(d), 1e-9)
            fade = min(1, (i + 1) / 3, (n - i) / (0.4 * n))
            sets[kind].append((c, *v, *d, half * (0.45 + 0.55 * (1 - i / n)), amp * fade))
            side = np.cross(nv, d)
            if steer:
                e = skin.at(skin.ear, np.array([c]), skin.bary(np.array([c]), v[None]))
                if e[0] < 0.05 and i > 3:
                    return
                d = d + steer * flow(v[None], nv[None], e, skin.tips)[0]
            if depth < 3 and rng.random() < fork:
                s = rng.choice((-1, 1)) * rng.uniform(0.5, 0.95)
                grow(kind, v, d * np.cos(s) + side * np.sin(s), int((n - i) * rng.uniform(0.5, 0.9)), half * 0.62, amp * 0.85, step, wander, fork, steer * 0.6, depth + 1)
            q = v + d / np.linalg.norm(d) * step
            d = d / np.linalg.norm(d) + side * rng.normal(0, wander)

    w = skin.ear
    base = np.where((w > 0.22) & (w < 0.55))[0]
    for i in rng.choice(base, 30, replace=False):
        d = flow(skin.p[i][None], skin.nv[i][None], w[i][None], skin.tips)[0]
        grow(0, skin.p[i], d, int(rng.integers(30, 64)), rng.uniform(0.0009, 0.0018), rng.uniform(0.35, 1.0), 0.0026, 0.13, 0.07, 0.12)
    p = skin.p
    trunk = np.where((p[:, 2] > 0.30) & (p[:, 1] > -0.52) & (w < 0.02))[0]
    for k in range(46):
        i = rng.choice(trunk)
        n = skin.nv[i].astype("f8")
        d = flow(p[i][None], n[None], w[i][None], skin.tips)[0]
        a = rng.normal(0, 0.7)
        side = np.cross(n, d)
        d = d * np.cos(a) + side * np.sin(a)
        side = np.cross(n, d)
        kind = 1 if rng.random() < 0.45 else 2
        length = int(rng.gamma(2.2, 8) + 5)
        for j in range(rng.choice((1, 1, 2, 3))):
            root = p[i] + side * (j * rng.uniform(0.005, 0.013)) + d * rng.normal(0, 0.008)
            grow(kind, root, d + side * rng.normal(0, 0.06), max(4, int(length * rng.uniform(0.5, 1))), rng.uniform(0.0005, 0.0011), rng.uniform(0.4, 1.0), 0.0022, 0.05)
    out = []
    for rows in sets:
        a = np.array(rows)
        k = len(a)
        out.append(strokes(skin, size, a[:, 0].astype(int), a[:, 1:4], a[:, 4:7], np.full(k, 0.0018), a[:, 7], np.full(k, 0.3), np.zeros(k), a[:, 8], np.zeros(k))[0])
    return out


def wounds(skin, size, seed=5):
    """Colour only: grazes a few millimetres wide that survive at footage resolution. Red, brown crust, pale."""
    rng = np.random.default_rng(seed)
    rows = [[], [], []]
    p, w = skin.p, skin.ear
    trunk = np.where((p[:, 2] > 0.26) & (p[:, 1] > -0.56) & (w < 0.02))[0]
    for k in range(34):
        i = rng.choice(trunk)
        d = rng.normal(size=3)
        kind = rng.choice(3, p=(0.55, 0.2, 0.25))
        n = int(rng.gamma(2.0, 6) + 5)
        wide = rng.uniform(0.0020, 0.0052) * (0.7 if kind == 1 else 1.0)
        for j in range(rng.choice((1, 1, 2, 3))):
            q, e = p[i] + rng.normal(0, 0.007, 3), d + rng.normal(0, 0.10, 3)
            amp = rng.uniform(0.45, 1.0)
            for t in range(n):
                (c,), (v,) = skin.snap(q[None])
                nv = skin.fn[c]
                e = e - nv * (e @ nv)
                e = e / max(np.linalg.norm(e), 1e-9)
                rows[kind].append((c, *v, *e, wide * (0.35 + 0.65 * np.sin(np.pi * (t + 0.5) / n)), amp * min(1, (t + 1) / 3, (n - t) / 4)))
                q = v + e * 0.003
                e = e + np.cross(nv, e) * rng.normal(0, 0.07)
    out = []
    for r in rows:
        a = np.array(r)
        k = len(a)
        out.append(strokes(skin, size, a[:, 0].astype(int), a[:, 1:4], a[:, 4:7], np.full(k, 0.0026), a[:, 7], np.full(k, 0.3), np.zeros(k), a[:, 8], np.zeros(k))[0])
    return out


def fields(g, tex, lines, sores):
    f = {}
    ear = g.node("ShaderNodeVertexColor", layer_name="Ear").outputs[0]
    cavity = g.node("ShaderNodeVertexColor", layer_name="Cavity").outputs[0]
    f["cavity"], f["ridge"], _ = g.node("ShaderNodeSeparateColor", cavity).outputs
    eye, nose = metres(EYE), metres(NOSTRIL)
    leg = g.step(g.z, 0.30, 0.18)
    f["hoof"] = g.step(g.add(g.z, g.mul(g.add(g.noise(25), -0.5), 0.012)), 0.040, 0.034)
    f["eye"] = g.ball(eye, EYE_R * P.SCALE * 0.95, EYE_R * P.SCALE * 1.15)
    lid = g.ball(eye, *metres(LID_R))
    ragged = g.add(g.y, g.mul(g.add(g.noise(30, 3), -0.5), 0.020))
    snout = g.step(ragged, *metres(SNOUT_Y))
    nostril = g.ball(nose, *metres(NOSTRIL_R))
    belly = g.mul(g.step(g.z, 0.36, 0.28), g.step(g.ax, 0.13, 0.06), g.step(g.y, -0.35, -0.25))
    face = g.step(ragged, *metres(FACE_Y))
    f.update(ear=ear, leg=leg, lid=lid, snout=snout, nostril=nostril, belly=belly, face=face)
    bald = g.m("MAXIMUM", g.m("MAXIMUM", g.mul(ear, 0.75), snout), g.m("MAXIMUM", f["hoof"], f["eye"]))
    f["hairy"] = g.m("SUBTRACT", 1.0, bald)
    s = g.node("ShaderNodeSeparateColor", g.node("ShaderNodeTexImage", image=tex, interpolation="Linear").outputs[0]).outputs
    f["hair"], f["shade"], f["clump"] = s
    # The coat shows on the flanks, chest and hams and lies almost invisibly smooth over the back.
    f["show"] = g.step(g.add(g.noise(4.5, 4, 0.55), g.mul(g.step(g.z, 0.64, 0.40), 0.34), g.mul(leg, 0.05)), 0.42, 0.84, 0.36, 1.0)
    f["show"] = g.mul(f["show"], f["hairy"])
    # Crepe: fine irregular cells stretched round the body, strongest where the skin bends.
    def cells(freq, warp):
        q = g.node("ShaderNodeVectorMath", g.pos, freq, operation="MULTIPLY").outputs[0]
        off = g.node("ShaderNodeTexNoise")
        g.put(g.pos, off.inputs["Vector"]); off.inputs["Scale"].default_value = 70
        q = g.node("ShaderNodeVectorMath", q, g.node("ShaderNodeVectorMath", off.outputs[1], (warp,) * 3, operation="MULTIPLY").outputs[0], operation="ADD").outputs[0]
        v = g.node("ShaderNodeTexVoronoi", feature="DISTANCE_TO_EDGE")
        g.put(q, v.inputs["Vector"]); v.inputs["Scale"].default_value = 1.0
        return v.outputs[0]
    bend = g.m("MAXIMUM", g.m("MAXIMUM", g.mul(g.step(g.y, -0.30, -0.24), g.step(g.y, -0.08, -0.17), g.step(g.z, 0.52, 0.36)), g.mul(leg, 0.8)), g.m("MAXIMUM", g.mul(lid, 0.9), g.mul(face, 0.4)))
    f["bend"] = bend
    f["crepe"] = g.add(g.mul(g.step(cells((230, 330, 190), 2.0), 0.0, 0.50), 0.5), g.mul(g.step(cells((95, 170, 75), 1.6), 0.0, 0.42), g.add(0.25, g.mul(bend, 0.7))))
    f["pores"] = g.noise(900, 2)
    # Follicles: sparse pinpricks. Scabs: a few crusts. Scratches: thin broken lanes, some healed pale.
    def dots(freq, r0, r1, chance):
        v = g.node("ShaderNodeTexVoronoi")
        wob = g.node("ShaderNodeTexNoise")
        g.put(g.pos, wob.inputs["Vector"]); wob.inputs["Scale"].default_value = freq * 3.5; wob.inputs["Detail"].default_value = 3
        wob = g.node("ShaderNodeVectorMath", g.node("ShaderNodeVectorMath", wob.outputs[1], (0.5,) * 3, operation="SUBTRACT").outputs[0], (0.30 / freq,) * 3, operation="MULTIPLY").outputs[0]
        g.put(g.node("ShaderNodeVectorMath", g.pos, wob, operation="ADD").outputs[0], v.inputs["Vector"]); v.inputs["Scale"].default_value = freq
        pick = g.node("ShaderNodeSeparateColor", v.outputs["Color"]).outputs
        return g.mul(g.step(g.m("DIVIDE", v.outputs["Distance"], g.add(0.35, g.mul(pick[1], pick[1], 1.5))), r0, r1, 1.0, 0.0), g.step(pick[0], 1 - chance, 1 - chance + 0.02))
    f["follicle"] = g.mul(dots(260, 0.10, 0.26, 0.34), f["hairy"], g.step(g.noise(13, 3), 0.40, 0.62))
    rag = g.add(0.6, g.mul(g.noise(420, 3), 0.8))
    f["scab"] = g.mul(g.m("MAXIMUM", dots(30, 0.05, 0.12, 0.20), g.mul(dots(64, 0.06, 0.15, 0.20), 0.8)), g.step(rag, 0.75, 1.0), f["hairy"], g.step(g.noise(5, 2), 0.42, 0.58), g.m("SUBTRACT", 1.0, g.mul(f["face"], 0.8)))
    drawn = g.node("ShaderNodeSeparateColor", g.node("ShaderNodeTexImage", image=lines, interpolation="Cubic").outputs[0]).outputs
    broken = g.step(g.noise(120, 3), 0.36, 0.56)
    f["vein"] = g.mul(drawn[0], g.step(g.noise(26, 2), 0.25, 0.60, 0.35, 1.0))
    f["fresh"], f["healed"] = g.mul(drawn[1], broken, f["hairy"]), g.mul(drawn[2], broken, f["hairy"])
    f["graze"], f["crust"], f["scar"] = (g.mul(v, g.step(g.noise(150, 3), 0.30, 0.55), f["hairy"]) for v in
                                         g.node("ShaderNodeSeparateColor", g.node("ShaderNodeTexImage", image=sores, interpolation="Cubic").outputs[0]).outputs)
    # What the wash leaves behind. All torn by fine noise and combed by the coat, so the edges are sharp and uneven.
    fine = g.add(g.mul(g.add(g.noise(70, 5, 0.7), -0.5), 0.34), g.mul(g.add(f["clump"], -0.3), 0.10))
    leg_y = g.step(g.z, 0.34, 0.04, -0.17, 0.09)
    f["boot"] = g.mul(g.step(g.add(g.noise((17, 17, 10), 5, 0.62, 0.6), leg_y, g.mul(fine, 0.8)), 0.50, 0.56), g.step(g.z, 0.36, 0.28))
    f["splash"] = g.mul(g.m("MAXIMUM", dots(34, 0.10, 0.17, 0.30), dots(80, 0.12, 0.22, 0.26)), g.step(g.add(g.noise(7, 3), g.step(g.z, 0.50, 0.12, -0.12, 0.14)), 0.52, 0.60))
    f["fleck"] = g.mul(g.m("MAXIMUM", dots(24, 0.045, 0.085, 0.16), g.mul(dots(55, 0.07, 0.14, 0.22), g.m("MAXIMUM", g.step(g.noise(4, 2), 0.52, 0.60), g.mul(g.step(f["ear"], 0.2, 0.5), g.step(g.noise(9, 2), 0.36, 0.46))))), g.step(g.z, 0.25, 0.32), g.m("SUBTRACT", 1.0, f["snout"]))
    f["fold"] = g.mul(g.step(g.add(g.mul(f["cavity"], 0.18), g.mul(f["bend"], 0.55), g.mul(g.add(g.noise(9, 5, 0.65), -0.5), 1.5), g.mul(fine, 1.6)), 0.50, 0.62), f["hairy"])
    f["soil"] = g.mul(g.step(g.add(g.noise(4.2, 5, 0.6, 0.8), g.mul(fine, 0.7)), 0.600, 0.632), f["hairy"], g.step(g.z, 0.30, 0.36))
    f["thin"] = g.mul(g.step(g.node("ShaderNodeSeparateColor", g.node("ShaderNodeVertexColor", layer_name="Rim").outputs[0]).outputs[0], 0.04, 0.30), g.step(ear, 0.05, 0.4))
    near = g.node("ShaderNodeAmbientOcclusion", samples=24)
    near.inputs["Distance"].default_value = 0.022
    f["ao"] = near.outputs["AO"]
    return f


def tint(g, c, v):
    return g.node("ShaderNodeVectorMath", c, v, operation="MULTIPLY").outputs[0]


def skin_colour(g, f):
    """Clean wet skin under neutral light."""
    # Zones first: yellow-tan along the spine and nape, pink sides, mauve hams and shoulders, greyish patches.
    up = g.step(g.add(g.z, g.mul(g.add(g.noise(2.7, 4, 0.55, 0.5), -0.5), 0.75), g.step(g.y, -0.30, -0.55, 0.0, 0.06)), 0.44, 0.62)
    c = g.mix(up, (0.655, 0.258, 0.212), (0.690, 0.395, 0.215))
    c = g.mix(g.mul(g.step(g.noise(2.9, 4, 0.55, 0.9), 0.49, 0.59), g.m("SUBTRACT", 1.0, g.mul(up, 0.55)), 0.80), c, (0.510, 0.170, 0.185))
    c = g.mix(g.mul(g.step(g.noise((3.6, 2.8, 4.4), 5, 0.6, 0.7), 0.54, 0.60), 0.62), c, (0.420, 0.255, 0.185))
    c = g.mix(g.mul(g.step(g.noise(5.2, 4, 0.55, 0.8), 0.55, 0.68), 0.35), c, (0.730, 0.440, 0.330))
    # Marbling only here and there.
    marble = g.m("ABSOLUTE", g.add(g.noise(24, 4, 0.6, 1.2), -0.5))
    c = g.mix(g.mul(g.step(marble, 0.09, 0.0), g.step(g.noise(4, 3), 0.52, 0.64), 0.30), c, (0.570, 0.235, 0.215))
    c = g.mix(g.mul(g.m("MAXIMUM", f["belly"], g.mul(f["bend"], 0.75)), 0.45), c, (0.620, 0.270, 0.235))
    # Face: ochre from the wallow, held in drifts.
    stain = g.mul(g.step(g.noise(9, 5, 0.6, 0.5), 0.34, 0.60, 0.25, 1.0), f["face"], g.m("SUBTRACT", 1.0, g.mul(f["ear"], 0.9)))
    c = g.mix(g.mul(stain, 0.62), c, (0.560, 0.305, 0.130))
    # Shins: rosy skin under blotches of brown with torn edges.
    c = g.mix(g.mul(g.step(g.z, 0.30, 0.12), 0.45), c, (0.560, 0.255, 0.185))
    c = g.mix(g.mul(f["boot"], g.step(g.noise(34, 4, 0.6), 0.36, 0.60, 0.50, 0.92)), c, (0.215, 0.105, 0.052))
    # Leftover dirt: folds, elbows, and torn films on the trunk.
    c = g.mix(g.mul(f["fold"], g.step(f["hair"], 0.7, 0.0, 0.35, 0.75)), c, (0.330, 0.165, 0.080))
    c = g.mix(g.mul(f["soil"], g.step(f["hair"], 0.7, 0.0, 0.40, 0.78)), c, (0.320, 0.180, 0.088))
    # Sunburnt, rubbed skin behind and under the ears.
    rub = g.mul(g.ball(metres(EAR_RUB), 0.045, 0.110), g.step(g.noise(14, 4, 0.6), 0.34, 0.50))
    c = g.mix(g.mul(rub, 0.90), c, (0.640, 0.165, 0.175))
    # Ears: cooler lilac pink, blood showing at the thin rim.
    c = g.mix(g.mul(g.step(f["ear"], 0.05, 0.55), 0.85), c, g.mix(g.noise(22, 4), (0.600, 0.240, 0.262), (0.670, 0.345, 0.340)))
    c = g.mix(g.mul(f["thin"], 0.55), c, (0.660, 0.235, 0.205))
    c = g.mix(g.mul(f["vein"], 0.68), c, (0.430, 0.150, 0.185))
    c = g.mix(g.mul(f["snout"], 0.80), c, g.mix(g.step(g.noise(48, 4), 0.35, 0.65), (0.600, 0.250, 0.225), (0.660, 0.345, 0.305)))
    c = g.mix(g.mul(f["lid"], 0.55), c, (0.380, 0.205, 0.160))
    # Creases hold colour, ridges are stretched pale.
    c = g.mix(g.mul(f["cavity"], 0.36), c, (0.400, 0.150, 0.115))
    c = g.mix(g.mul(f["ridge"], 0.22), c, (0.740, 0.530, 0.430))
    # Coat: rosy wet skin in the partings, pale strands over it.
    gap = g.mul(g.step(f["clump"], 0.35, 0.0), g.step(f["hair"], 0.25, 0.0), f["show"])
    grime = g.step(g.add(g.noise(6.5, 5, 0.6, 0.4), g.mul(f["bend"], 0.12)), 0.44, 0.64)  # low flank and elbows hold a brown film
    c = g.mix(g.mul(gap, g.add(0.10, g.mul(grime, 0.48)), g.m("SUBTRACT", 1.0, g.mul(g.m("MAXIMUM", f["face"], f["leg"]), 0.65))), c, (0.440, 0.200, 0.125))
    hair = g.mix(f["shade"], (0.570, 0.370, 0.250), (0.860, 0.720, 0.580))
    c = g.mix(g.mul(g.step(f["hair"], 0.05, 0.75), f["show"], g.m("SUBTRACT", 0.50, g.mul(g.m("MAXIMUM", f["face"], f["leg"]), 0.16))), c, hair)
    c = g.mix(g.mul(f["follicle"], 0.42), c, (0.36, 0.150, 0.110))
    c = g.mix(g.mul(f["fresh"], 0.78), c, (0.460, 0.120, 0.095))
    c = g.mix(g.mul(f["healed"], 0.60), c, (0.760, 0.560, 0.470))
    c = g.mix(g.mul(f["scab"], 0.72), c, g.mix(g.noise(300, 2), (0.200, 0.065, 0.045), (0.330, 0.130, 0.085)))
    c = g.mix(g.mul(f["scar"], 0.55), c, (0.800, 0.590, 0.500))
    c = g.mix(g.mul(f["graze"], 0.90), c, (0.500, 0.075, 0.070))
    c = g.mix(g.mul(f["crust"], 0.85), c, (0.210, 0.075, 0.050))
    c = g.mix(g.mul(f["splash"], 0.80), c, (0.270, 0.150, 0.080))
    c = g.mix(g.mul(f["fleck"], 0.85), c, (0.110, 0.055, 0.035))
    c = g.mix(f["hoof"], c, g.mix(g.noise((60, 60, 14), 4), (0.200, 0.140, 0.095), (0.520, 0.400, 0.290)))
    c = g.mix(g.mul(f["hoof"], g.step(g.noise(40, 5, 0.65), 0.42, 0.62), 0.45), c, (0.100, 0.062, 0.038))
    c = g.mix(f["nostril"], c, (0.110, 0.028, 0.022))
    iris = g.ball(metres(EYE), EYE_R * P.SCALE * 0.44, EYE_R * P.SCALE * 0.55)
    return g.mix(f["eye"], c, g.mix(iris, (0.030, 0.016, 0.010), (0.003, 0.003, 0.003)))


def height(g, f):
    """Metres."""
    hair = g.add(g.mul(f["hair"], g.step(f["show"], 0, 1, 0.00005, 0.00013)), g.mul(f["clump"], f["show"], 0.00032))
    skin = g.add(g.mul(f["pores"], 0.00006), g.mul(f["crepe"], g.add(0.00009, g.mul(f["bend"], 0.00010), g.mul(f["ear"], 0.00004))),
                 g.mul(g.noise(110, 4, 0.55), 0.00045), g.mul(g.noise(38, 3, 0.5), 0.0009),
                 g.mul(f["follicle"], -0.00010), g.mul(f["scab"], 0.00035), g.mul(f["fresh"], 0.00014), g.mul(f["healed"], -0.00010), g.mul(f["vein"], 0.00035),
                 g.mul(f["snout"], g.noise(260, 3), 0.00050))
    return g.mul(g.add(hair, skin), g.m("SUBTRACT", 1.0, g.m("MAXIMUM", f["eye"], g.mul(f["hoof"], 0.6))))


def mud(g, f):
    """Raw threshold (ranked later), clumps, thickness."""
    patch = g.add(g.mul(g.noise(7, 6, 0.6, 0.4), 1.0), g.mul(g.noise(38, 4, 0.6), 0.36))
    hang = g.mul(g.step(g.z, 0.34, 0.08), 0.10)  # legs hold on longest
    back = g.mul(g.step(g.z, 0.52, 0.66), 0.05)
    face = g.mul(g.m("MAXIMUM", f["ear"], g.step(g.y, -0.58, -0.70)), -0.10)
    ragged = g.step(g.noise(170, 3, 0.6), 0.34, 0.60)  # tufts let go in crumbs, not whole
    comb = g.add(g.mul(f["clump"], ragged, 0.62), g.mul(f["hair"], g.step(g.noise(90, 2), 0.35, 0.65), 0.55))
    grip = g.mul(g.add(comb, -0.25), 0.18, f["hairy"])  # hangs in the coat, clears from the partings
    fleck = g.mul(g.step(g.noise(190, 3, 0.6, 0.6), 0.52, 0.66), g.step(g.noise(13, 3), 0.36, 0.60), 0.17)  # stray flecks stay behind
    fold = g.mul(f["cavity"], 0.08)
    thick = g.step(g.add(g.noise(11, 5, 0.6), hang, back), 0.35, 0.72)
    clump = g.step(g.add(g.mul(f["clump"], 0.7), g.mul(f["hair"], 0.45), g.mul(g.add(g.noise(120, 3), -0.5), 0.7)), 0.05, 0.75)
    raw = g.m("MULTIPLY_ADD", g.add(patch, hang, back, face, grip, fleck, fold), 0.5, 0.05)
    return g.node("ShaderNodeCombineColor", raw, clump, thick).outputs[0]


def bake(ob, name, size, kind, colour=False, samples=1):
    img = bpy.data.images.new(name, size, size, alpha=True, float_buffer=not colour)
    img.colorspace_settings.name = "sRGB" if colour else "Non-Color"
    img.generated_color = (0, 0, 0, 0)
    t = ob.data.materials[0].node_tree
    n = t.nodes.new("ShaderNodeTexImage")
    n.image = img
    t.nodes.active = n
    s = bpy.context.scene
    s.cycles.samples = samples
    b = s.render.bake
    b.margin, b.margin_type = 0, "EXTEND"
    if kind == "NORMAL":
        b.normal_r, b.normal_g, b.normal_b = "POS_X", "NEG_Y", "POS_Z"  # DirectX
    bpy.ops.object.bake(type=kind)
    px = np.empty(size * size * 4, "f4")
    img.pixels.foreach_get(px)
    t.nodes.remove(n)
    bpy.data.images.remove(img)
    return px.reshape(size, size, 4)


def dilate(rgb, mask, n=24):
    """Grow islands outwards so mip-maps never pick up the background."""
    rgb, mask = rgb.copy(), mask.copy()
    fill = rgb[mask].mean(0)
    for _ in range(n):
        for ax, d in ((0, 1), (0, -1), (1, 1), (1, -1)):
            m = np.roll(mask, d, ax) & ~mask
            rgb[m] = np.roll(rgb, d, ax)[m]
            mask |= m
    rgb[~mask] = fill
    return rgb


def save(name, rgb, colour=False):
    h, w = rgb.shape[:2]
    img = bpy.data.images.new(name, w, h, alpha=False, float_buffer=False)
    img.colorspace_settings.name = "sRGB" if colour else "Non-Color"
    img.pixels.foreach_set(np.concatenate([np.clip(rgb, 0, 1), np.ones((h, w, 1), "f4")], 2).astype("f4").ravel())
    img.filepath_raw, img.file_format = str(OUT / f"{name}.png"), "PNG"
    img.save()


def load_modules(files):
    ms = []
    for i, file in enumerate(files):
        spec = importlib.util.spec_from_file_location(f"sculpt_{i}", file)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        ms.append(m)
    return ms


def put(ob, p):
    assert np.isfinite(p).all()
    ob.data.vertices.foreach_set("co", p.astype("f4").ravel())
    ob.data.update()


def build(files):
    """The game mesh, its ear weights, and the subdivided mesh carrying the sculpted detail. Metres."""
    ob = P.load()
    ear = P.reshape(ob)
    ms = load_modules(files)
    p, e = P.coords(ob), P.edges(ob)
    for m in ms:
        if hasattr(m, "shape"):
            q = m.shape(p, e)
            assert q.shape == p.shape, "shape() must keep the vertex count"
            p = q
    put(ob, p)
    col = ob.data.color_attributes.new("Ear", "FLOAT_COLOR", "POINT")
    col.data.foreach_set("color", np.repeat(ear.astype("f4")[:, None], 4, 1).ravel())
    # Rim of the ear: where the normals of the two sides meet.
    n = np.empty(p.size, "f4")
    ob.data.vertices.foreach_get("normal", n)
    rim = 1 - np.linalg.norm(P.relax(n.reshape(-1, 3).astype("f8"), e, np.ones(len(p)), 3), axis=1)
    ob.data.color_attributes.new("Rim", "FLOAT_COLOR", "POINT").data.foreach_set("color", np.repeat(rim.astype("f4")[:, None], 4, 1).ravel())
    print("RIM", np.percentile(rim[ear > 0.3], (50, 80, 90, 98)).round(3))
    # Two Catmull-Clark levels. UVs stay linear, so a texel is the same spot of skin on both meshes.
    md = ob.modifiers.new("s", "SUBSURF")
    md.levels = md.render_levels = 2
    md.uv_smooth = "NONE"
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    ob.modifiers.clear()
    hi = bpy.data.objects.new("Hi", me)
    bpy.context.scene.collection.objects.link(hi)
    q = P.coords(hi)
    n = np.empty(q.size, "f4")
    me.vertices.foreach_get("normal", n)
    n = n.reshape(-1, 3).astype("f8")
    d = np.zeros(len(q))
    for m in ms:
        if hasattr(m, "detail"):
            d += m.detail(q, n)
    # Cavity: how far the surface lies under its own blurred neighbourhood, at two scales.
    cav = np.zeros((len(q), 4), "f4")
    if d.any():
        E = P.edges(hi)
        deg = np.bincount(E.ravel(), minlength=len(q))
        s, done = d.copy(), 0
        for rounds, scale in ((12, 0.0010), (90, 0.0026)):
            while done < rounds:
                s += 0.8 * ((np.bincount(E[:, 0], s[E[:, 1]], len(q)) + np.bincount(E[:, 1], s[E[:, 0]], len(q))) / deg - s)
                done += 1
            cav[:, 0] = np.maximum(cav[:, 0], np.clip((s - d) / scale, 0, 1))
            cav[:, 1] = np.maximum(cav[:, 1], np.clip((d - s) / scale, 0, 1))
        print("DETAIL", round(float(d.min()), 5), round(float(d.max()), 5), "source units")
    low = p[:, 2].min()
    q = (q + n * d[:, None]) * P.SCALE
    q[:, 2] -= low * P.SCALE
    put(hi, q)
    me.color_attributes.new("Cavity", "FLOAT_COLOR", "POINT").data.foreach_set("color", cav.ravel())
    P.finalize(ob)
    return ob, ear, hi


def image(name, planes):
    h, w = planes[0].shape
    rgba = np.ones((h, w, 4), "f4")
    for i, v in enumerate(planes):
        rgba[..., i] = v
    img = bpy.data.images.new(name, w, h, alpha=False, float_buffer=True)
    img.colorspace_settings.name = "Non-Color"
    img.pixels.foreach_set(rgba.ravel())
    img.update()
    img.pack()
    return img


def gpu():
    s = bpy.context.scene
    s.render.engine, s.cycles.device = "CYCLES", "GPU"
    p = bpy.context.preferences.addons["cycles"].preferences
    p.compute_device_type = "OPTIX"
    p.get_devices()
    for d in p.devices:
        d.use = d.type == "OPTIX"


def only(ob):
    bpy.context.view_layer.objects.active = ob
    for o in bpy.context.scene.objects:
        o.select_set(o is ob)
        o.hide_render = o is not ob


def tangent_basis(ob, size):
    """Bake the game mesh's interpolated normal, tangent and bitangent sign."""
    me = ob.data
    me.calc_tangents()
    k = len(me.loops)
    n, t, s = np.empty(k * 3, "f4"), np.empty(k * 3, "f4"), np.empty(k, "f4")
    me.loops.foreach_get("normal", n); me.loops.foreach_get("tangent", t); me.loops.foreach_get("bitangent_sign", s)
    me.free_tangents()
    r = []
    mat = bpy.data.materials.new("Basis")
    mat.use_nodes = True
    me.materials.append(mat)
    g = Graph(mat.node_tree)
    g.t.nodes.clear()
    out, emit, at = g.node("ShaderNodeOutputMaterial"), g.node("ShaderNodeEmission"), g.node("ShaderNodeVertexColor", layer_name="B")
    g.t.links.new(emit.outputs[0], out.inputs[0]); g.t.links.new(at.outputs[0], emit.inputs[0])
    only(ob)
    b = me.color_attributes.new("B", "FLOAT_COLOR", "CORNER")
    for v in (n.reshape(-1, 3), t.reshape(-1, 3), np.repeat(s[:, None], 3, 1)):
        b.data.foreach_set("color", np.concatenate([v * 0.5 + 0.5, np.ones((k, 1), "f4")], 1).astype("f4").ravel())
        r.append(bake(ob, "b", size, "EMIT")[..., :3] * 2 - 1)
    me.color_attributes.remove(me.color_attributes["B"])
    me.materials.clear()
    return unit(r[0]), r[1], np.sign(r[2][..., :1])


def main():
    global OUT
    a = argparse.ArgumentParser()
    a.add_argument("--size", type=int, default=4096)
    a.add_argument("--sculpt", nargs="*", default=SCULPT)
    a.add_argument("--out", default=str(OUT))
    o = a.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    OUT = pathlib.Path(o.out).resolve()
    OUT.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    clock = lambda s: print(f"TIME {s} {time.time() - t0:.0f}s", flush=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    low, ear, ob = build(o.sculpt)
    clock("mesh")
    skin = Skin(low, ear)
    tex = image("coat", coat(skin, o.size))
    lines = image("lines", marks(skin, o.size))
    sores = image("sores", wounds(skin, o.size))
    clock("coat")
    gpu()
    only(ob)
    mat = bpy.data.materials.new("Paint")
    mat.use_nodes = True
    ob.data.materials.clear()
    ob.data.materials.append(mat)
    t = mat.node_tree
    t.nodes.clear()
    g = Graph(t)
    f = fields(g, tex, lines, sores)
    out, emit = g.node("ShaderNodeOutputMaterial"), g.node("ShaderNodeEmission")
    t.links.new(emit.outputs[0], out.inputs[0])

    g.put(skin_colour(g, f), emit.inputs[0])
    bc = bake(ob, "bc", o.size, "EMIT", samples=8)
    mask = bc[..., 3] > 0.5
    lin = np.clip(dilate(bc[..., :3], mask), 0, 1)
    del bc
    save("T_Pig_BC", np.where(lin <= 0.0031308, lin * 12.92, 1.055 * lin ** (1 / 2.4) - 0.055), True)
    print("MEAN", lin[mask].mean(0).round(3))
    del lin
    clock("colour")

    g.put(mud(g, f), emit.inputs[0])
    md = bake(ob, "mud", o.size, "EMIT", samples=4)[..., :3]
    v = md[..., 0][mask]
    r = np.empty(v.size, "f4")
    r[np.argsort(v)] = np.linspace(0, 1, v.size, dtype="f4")
    md[..., 0][mask] = r
    save("T_Pig_Mud", dilate(md, mask))
    del md, v, r
    clock("mud")

    # Wet: films pool in drifts and between tufts, hair tips and stretched ridges are drier.
    film = g.step(g.noise(8, 5, 0.6, 0.5), 0.34, 0.66)
    rough = g.add(0.62, g.mul(film, -0.07), g.mul(g.add(g.noise(55, 4, 0.6), -0.5), 0.26), g.mul(f["hair"], f["show"], 0.14), g.mul(f["clump"], -0.06), g.mul(f["ear"], 0.03),
                  g.mul(f["cavity"], -0.10), g.mul(f["scab"], 0.18), g.mul(f["snout"], -0.17), g.mul(f["lid"], -0.10), g.mul(f["eye"], -0.45), g.mul(f["hoof"], 0.06),
                  g.mul(f["boot"], 0.12), g.mul(f["fold"], 0.08), g.mul(f["soil"], 0.14), g.mul(f["fleck"], 0.10), g.mul(f["graze"], -0.06), g.mul(f["crust"], 0.15))
    ao = g.mul(g.step(f["ao"], 0.10, 0.90, 0.60, 1.0), g.m("SUBTRACT", 1.0, g.mul(f["cavity"], 0.22)))
    g.put(g.node("ShaderNodeCombineColor", ao, rough, 0.0).outputs[0], emit.inputs[0])
    save("T_Pig_ORM", dilate(bake(ob, "orm", o.size, "EMIT", samples=8)[..., :3], mask))
    clock("orm")

    bump, bsdf = g.node("ShaderNodeBump"), g.node("ShaderNodeBsdfDiffuse")
    bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = 1.0, 1.0
    g.put(height(g, f), bump.inputs["Height"])
    g.put(bump.outputs[0], bsdf.inputs["Normal"])
    t.links.new(bsdf.outputs[0], out.inputs[0])
    b = bpy.context.scene.render.bake
    b.normal_space = "OBJECT"
    hi = bake(ob, "n", o.size, "NORMAL", samples=8)[..., :3] * 2 - 1
    hi[..., 1] *= -1  # bake() asks for a flipped green, which in object space is just -y
    N, T, S = tangent_basis(low, o.size)
    B = S * np.cross(N, T)
    ts = unit(np.stack([(hi * T).sum(-1), (hi * B).sum(-1), np.maximum((hi * N).sum(-1), 0.05)], -1))
    ts[..., 1] *= -1  # DirectX
    slope = np.degrees(np.arccos(np.clip(ts[..., 2][mask], 0, 1)))
    print("SLOPE deg median, 95%", np.percentile(slope, (50, 95)).round(1), "mean xy", ts[mask].mean(0).round(3))
    save("T_Pig_N", dilate((ts * 0.5 + 0.5).astype("f4"), mask))
    print("COVER", round(float(mask.mean()), 3))
    clock("done")


if __name__ == "__main__":
    main()
