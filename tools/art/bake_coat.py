"""Grow the mud coat of the pig: bristles matted into clumps, laid along the lie of the hair, drawn into the UV map.

blender -b --factory-startup -P tools/art/bake_coat.py [-- --size 4096] [--out DIR]
  T_Pig_Coat.png   R height of the clumps, G how open a spot lies (0 deep in a gap), B order in which clumps let go, A how much mud a body part carries
  T_Pig_CoatN.png  normal of the clumps, DirectX, for clumps DEPTH high
"""
import argparse, pathlib, sys, time
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bpy
import numpy as np
import bake_pig as K
from bake_pig import smooth, unit, waves

DEPTH = 0.0024  # metres from the bottom of a gap to the top of a clump


def lie(p, n, ear, tips):
    """Along the back, then down the sides and legs, up over the face, out along the ears."""
    x, y, z = p.T
    ax = np.abs(x)
    flank = smooth(z, 0.70, 0.50)
    d = np.stack([np.sign(x) * 0.45 * smooth(ax, 0.0, 0.08), np.ones_like(y), -0.15 - 2.1 * flank], 1)
    leg = smooth(z, 0.34, 0.24)[:, None]
    d = d * (1 - leg) + np.array([0, 0.30, -2.0]) * leg
    face = smooth(y, -0.56, -0.68)[:, None]
    d = d * (1 - face) + np.stack([np.sign(x) * 0.5, np.full_like(y, 0.8), 0.45 + 0 * z], 1) * face
    w = smooth(ear, 0.05, 0.35)[:, None]
    d = d * (1 - w) + unit(tips[(x < 0).astype(int)] - p) * w
    d = unit(d - n * (d * n).sum(1, keepdims=True))
    turn = 0.30 * waves(p, 2.6, 3) + 0.20 * waves(p, 8, 4) + 0.12 * waves(p, 24, 5)
    for c, r, s in ((np.array([0.10, 0.26, 0.60]), 0.11, 1.0), (np.array([-0.12, 0.20, 0.56]), 0.10, -0.9), (np.array([-0.17, -0.27, 0.45]), 0.08, 0.9)):
        turn = turn + s * np.exp(-((p - c) ** 2).sum(1) / r ** 2)
    return d * np.cos(turn)[:, None] + np.cross(n, d) * np.sin(turn)[:, None]


def draw(skin, size, f, q, d, half, wide, t, dt, base, tall, rand, phase):
    """Clumps as chains of short pieces: round across, ribbed by their hairs, rising to a blunt tip that ends in a drop. The highest wins."""
    J, side = skin.jac[f], unit(np.cross(skin.fn[f], d))
    A = np.stack([np.einsum("ij,ijk->ik", d, J), np.einsum("ij,ijk->ik", side, J)], 1) / size
    uv = np.einsum("ij,ijk->ik", skin.bary(f, q), skin.uv[f]) * size - 0.5
    good = skin.ok[f] & (np.abs(np.linalg.det(A)) > 1e-14)
    inv = np.zeros_like(A); inv[good] = np.linalg.inv(A[good])
    reach = np.abs(inv[:, :, 0]) * half[:, None] + np.abs(inv[:, :, 1]) * wide[:, None]
    rad = np.ceil(np.where(np.isfinite(reach), reach, 999).max(1)).astype(int)
    good &= rad < 60
    buf = np.zeros(size * size, "u4")
    key = (rand * 65535).astype("u4")
    for r in np.unique(rad[good]):
        idx = np.where(good & (rad == r))[0]
        o = np.stack(np.meshgrid(np.arange(-r, r + 1), np.arange(-r, r + 1), indexing="xy"), -1).reshape(-1, 2)
        n = max(1, 4_000_000 // len(o))
        for s in range(0, len(idx), n):
            i = idx[s:s + n]
            c = np.round(uv[i]).astype("i4")
            off = (c[:, None] + o[None]) - uv[i][:, None]
            a = np.einsum("ij,ikj->ik", A[i, 0], off).astype("f4")
            b = np.einsum("ij,ikj->ik", A[i, 1], off).astype("f4") / wide[i, None].astype("f4")
            u, k = np.nonzero((np.abs(a) < half[i, None]) & (np.abs(b) < 1))
            a, b, i = a[u, k], b[u, k], i[u]
            along = np.clip(t[i] + a * dt[i], 0, 1)
            e = b / np.maximum(np.sqrt(np.clip(1 - np.maximum(along - 0.55, 0) ** 2 / 0.2025, 0, 1)) * (0.72 + 0.28 * smooth(along, 0, 0.3)), 0.02)
            keep = np.abs(e) < 1
            a, b, i, u, k, along, e = (v[keep] for v in (a, b, i, u, k, along, e))
            rib = 0.10 * np.sin(e * 7.5 + phase[i] * 40) * np.sin(e * 3.1 + phase[i] * 17 + along * 2)
            h = base[i] + tall[i] * (np.sqrt(1 - e * e) * (1 + rib) * (0.30 + 0.70 * along))
            px = (c[u] + o[k]) % size
            np.maximum.at(buf, px[:, 1].astype("i8") * size + px[:, 0], ((np.clip(h, 0, 1) * 65535).astype("u4") << 16) | key[i])
    buf = buf.reshape(size, size)
    return (buf >> 16).astype("f4") / 65535, (buf & 65535).astype("f4") / 65535


def grow(skin, size, count, seed):
    rng = np.random.default_rng(seed)
    f, p, ear = skin.scatter(count, rng)
    n = unit(skin.at(skin.nv, f, skin.bary(f, p)))
    y, z = p[:, 1], p[:, 2]
    fine = np.maximum(smooth(y, -0.56, -0.66), np.maximum(0.7 * smooth(z, 0.30, 0.20), smooth(ear, 0.1, 0.4)))  # short hair on face, legs and ears
    d = lie(p, n, ear, skin.tips)
    d = unit(d + np.cross(n, d) * (rng.normal(0, 0.13, count) + 0.10 * waves(p, 40, 9))[:, None])
    bend = np.cross(n, d) * rng.normal(0, 0.09, count)[:, None]
    size_ = rng.lognormal(0, 0.38, count) * (1 - 0.45 * fine) * (1 + 0.18 * waves(p, 13, 8))
    length, wide = 0.0175 * size_, 0.00145 * size_ ** 0.6 * rng.uniform(0.65, 1.45, count)
    base = 0.40 * rng.random(count)
    tall = rng.uniform(0.42, 0.60, count)
    rand, phase, steps = rng.random(count), rng.random(count), 5
    Q = np.stack([p + d * (length * s)[:, None] + bend * (length * s * s)[:, None] for s in np.linspace(0, 1, steps)], 1)
    fq, sq = skin.snap(Q.reshape(-1, 3))
    sq = sq.reshape(Q.shape)
    tan = np.gradient(sq, axis=1).reshape(-1, 3)
    rep = lambda v: np.repeat(v, steps)
    seg = np.minimum(np.linalg.norm(tan, axis=1), rep(length) / 2.5)
    tan = unit(tan - skin.fn[fq] * (tan * skin.fn[fq]).sum(1, keepdims=True))
    return draw(skin, size, fq, sq.reshape(-1, 3), tan, seg * 0.56, rep(wide), np.tile(np.linspace(0, 1, steps), count), 1 / (steps - 1) / np.maximum(seg, 1e-6),
                rep(base), rep(tall), rep(rand), rep(phase))


def build():
    """The game mesh and its ear weights, without the sculpted copy that bake_pig needs."""
    ob = K.P.load()
    ear = K.P.reshape(ob)
    p, e = K.P.coords(ob), K.P.edges(ob)
    for m in K.load_modules(K.SCULPT):
        if hasattr(m, "shape"):
            p = m.shape(p, e)
    K.put(ob, p)
    K.P.finalize(ob)
    return ob, ear


def rank(a, mask):
    v = a[mask]
    r = np.empty(v.size, "f4")
    r[np.argsort(v)] = np.linspace(0, 1, v.size, dtype="f4")
    out = np.zeros_like(a)
    out[mask] = r
    return out


def blur(a, mask, px):
    """Box blur, three times, that ignores what lies outside the islands. Wide ones run at half size."""
    if px >= 6:
        n = a.shape[0] // 2
        half = lambda v: v.reshape(n, 2, n, 2).mean((1, 3))
        m = half(mask.astype("f4"))
        return np.repeat(np.repeat(blur(half(np.where(mask, a, 0)) / np.maximum(m, 1e-4), m > 0.5, px // 2), 2, 0), 2, 1)
    w, a = mask.astype("f4"), np.where(mask, a, 0).astype("f4")
    for _ in range(3):
        for ax in (0, 1):
            for v in (a, w):
                c = np.cumsum(np.concatenate([np.take(v, range(-px - 1, 0), ax), v, np.take(v, range(px), ax)], ax), ax, dtype="f8")
                m = v.shape[ax]
                v[...] = ((np.take(c, range(2 * px + 1, m + 2 * px + 1), ax) - np.take(c, range(m), ax)) / (2 * px + 1)).astype("f4")
    return a / np.maximum(w, 1e-4)


def load_of(p, ear):
    """How much mud a body part carries, 0 to 1."""
    x, y, z = p.T
    s = K.P.SCALE
    m = 0.80 + 0.12 * waves(p, 3.0, 31) + 0.07 * waves(p, 9, 32)
    m = m + 0.16 * smooth(z, 0.52, 0.64) * smooth(y, -0.45, -0.30)          # back and rump lie in it
    m = m + 0.10 * smooth(z, 0.30, 0.16)                                    # legs wade through it
    for c, r, k in (((0.17, 0.30, 0.47), 0.10, 0.40), ((-0.17, 0.33, 0.44), 0.09, 0.34), ((0.18, -0.34, 0.42), 0.09, 0.30), ((-0.18, -0.30, 0.45), 0.10, 0.38)):
        m = m - k * np.exp(-((p - np.array(c)) ** 2).sum(1) / r ** 2) * (0.75 + 0.5 * waves(p, 14, 33))  # hips and shoulders rub it off
    face = smooth(y, -0.54, -0.68)
    m = m * (1 - face) + (0.44 + 0.13 * waves(p, 7, 34)) * face
    snout = smooth(y, (K.SNOUT_Y[0] + 0.05) * s, (K.SNOUT_Y[1] + 0.03) * s)
    m = m * (1 - snout) + 0.10 * snout
    eye = np.linalg.norm(np.stack([np.abs(x), y, z], 1) - K.metres(K.EYE), axis=1)
    m = m * smooth(eye, 0.012, 0.030)
    e = smooth(ear, 0.06, 0.30)
    return np.clip(m * (1 - e) + (0.20 + 0.12 * waves(p, 16, 35)) * e, 0, 1)


def raster(skin, size, vert):
    """Spread values from the vertices over the islands. Returns the values and which texels belong to the pig."""
    out, mask = np.zeros((size, size, vert.shape[1]), "f4"), np.zeros((size, size), bool)
    for f in np.where(skin.ok)[0]:
        q = skin.uv[f] * size - 0.5
        a, b = np.maximum(np.floor(q.min(0)).astype(int), 0), np.minimum(np.ceil(q.max(0)).astype(int), size - 1)
        X, Y = np.meshgrid(np.arange(a[0], b[0] + 1), np.arange(a[1], b[1] + 1))
        (x0, y0), (x1, y1), (x2, y2) = q
        d = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(d) < 1e-9 or not X.size:
            continue
        u = ((y1 - y2) * (X - x2) + (x2 - x1) * (Y - y2)) / d
        v = ((y2 - y0) * (X - x2) + (x0 - x2) * (Y - y2)) / d
        m = (u >= -0.02) & (v >= -0.02) & (u + v <= 1.02)
        t = skin.tri[f]
        out[Y[m], X[m]] = u[m, None] * vert[t[0]] + v[m, None] * vert[t[1]] + (1 - u - v)[m, None] * vert[t[2]]
        mask[Y[m], X[m]] = True
    return out, mask


def save(name, a):
    img = bpy.data.images.new(name, a.shape[1], a.shape[0], alpha=True, float_buffer=False)
    img.colorspace_settings.name, img.alpha_mode = "Non-Color", "CHANNEL_PACKED"
    if a.shape[2] == 3:
        a = np.concatenate([a, np.ones_like(a[..., :1])], 2)
    img.pixels.foreach_set(np.clip(a, 0, 1).astype("f4").ravel())
    img.filepath_raw, img.file_format = str(K.OUT / f"{name}.png"), "PNG"
    img.save()


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--size", type=int, default=4096)
    a.add_argument("--count", type=int, default=150000)
    a.add_argument("--out", default=str(K.OUT))
    o = a.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    K.OUT = pathlib.Path(o.out).resolve()
    K.OUT.mkdir(parents=True, exist_ok=True)
    t0, size = time.time(), o.size
    clock = lambda s: print(f"TIME {s} {time.time() - t0:.0f}s", flush=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    low, ear = build()
    skin = K.Skin(low, ear)
    print("AREA m2", skin.area.sum().round(3), "z", skin.p[:, 2].min().round(3), skin.p[:, 2].max().round(3), "y", skin.p[:, 1].min().round(3), skin.p[:, 1].max().round(3))
    clock("mesh")
    # Metres per texel along U and V, for true slopes.
    per = np.linalg.norm(skin.jac, axis=1) / size
    vert = np.zeros((len(skin.p), 2)); num = np.zeros(len(skin.p))
    for k in range(3):
        np.add.at(vert, skin.tri[:, k], per * skin.area[:, None]); np.add.at(num, skin.tri[:, k], skin.area)
    vert /= np.maximum(num, 1e-12)[:, None]
    grid, mask = raster(skin, size, np.concatenate([vert, load_of(skin.p, ear)[:, None]], 1))
    print("TEXEL mm", (1000 * np.median(grid[..., 0][mask])).round(3), (1000 * np.median(grid[..., 1][mask])).round(3), "island share", mask.mean().round(3))
    clock("body")
    h, r = grow(skin, size, o.count, 11)
    clock("clumps")
    print("BARE between clumps", (h[mask] <= 0.001).mean().round(3), "height", np.percentile(h[mask], (5, 25, 50, 75, 95)).round(2))
    near, mid, wide = (blur(h, mask, max(1, round(size * k))) for k in (0.0003, 0.0009, 0.0024))
    # Spread evenly over 0 to 1, so the shader can pick how many of the gaps are dark.
    open_ = rank(1.6 * (h * 0.5 + near * 0.5 - mid) + 1.0 * (near - wide) + 0.10 * h, mask)
    order = rank(0.62 * r + 0.30 * h + 0.35 * blur(r, mask, size // 512), mask)
    pack = K.dilate(np.stack([h, open_, order, grid[..., 2]], -1), mask)
    save("T_Pig_Coat", pack)
    hs = K.dilate((h * 0.8 + near * 0.2)[..., None], mask)[..., 0]
    gx = (np.roll(hs, -1, 1) - np.roll(hs, 1, 1)) / 2 * DEPTH / np.maximum(grid[..., 0], 5e-5)
    gy = (np.roll(hs, -1, 0) - np.roll(hs, 1, 0)) / 2 * DEPTH / np.maximum(grid[..., 1], 5e-5)   # rows run upwards here
    nrm = unit(np.stack([-gx, gy, np.ones_like(gx)], -1))
    print("SLOPE deg", np.degrees(np.arccos(nrm[..., 2][mask][::50])).mean().round(1))
    save("T_Pig_CoatN", K.dilate((nrm * 0.5 + 0.5).astype("f4"), mask))
    clock("done")


main()
