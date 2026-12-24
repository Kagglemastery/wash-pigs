"""Textures the game needs besides the scans.

blender -b --factory-startup -P tools/art/make_fx.py
T_Pig_Pos.png   rest-pose position per texel (16 bit, 0..1 over the pig's bounds), so water can paint in 3D without seams
T_Noise.png     tileable noise: R broad, G medium, B fine, each ranked to a uniform distribution
T_Ripple_N.png  tileable normal map of wind and splash ripples on a thin film of water (DirectX)
PigSamples.inl  C++ list of points spread over the skin, for measuring how clean a pig is
PigSkin.inl     a denser list with normals, for water to run over
PigShapes.inl   the same spots on the other body shapes
SourceArt/pig/bounds.json  the bounds T_Pig_Pos covers, in Unreal's axes, for materials.py
T_Spray.png     4x4 sprites. Rows from the top: jet clumps, mist, splash bursts, droplet streaks. R opacity, G light and shade
"""
import json, pathlib
import bpy
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "SourceArt/textures"
rng = np.random.default_rng(7)


def save(name, a, depth=8):
    """a: HxWx3, row 0 at the top."""
    h, w = a.shape[:2]
    im = bpy.data.images.new(name, w, h, alpha=False, float_buffer=depth > 8)
    im.colorspace_settings.name = "Non-Color"
    px = np.ones((h, w, 4), "f")
    px[..., :3] = np.clip(a, 0, 1)[::-1]
    im.pixels.foreach_set(px.ravel())
    s = bpy.context.scene
    s.render.image_settings.file_format, s.render.image_settings.color_mode = "PNG", "RGB"
    s.render.image_settings.color_depth = str(depth)
    s.view_settings.view_transform = "Raw"
    im.save_render(str(OUT / name), scene=s)
    print("SAVED", name)


def spectrum(n, power, lo=0, hi=1e9, stretch=(1, 1)):
    f = np.fft.fftfreq(n) * n
    r = np.hypot(f[None] * stretch[0], f[:, None] * stretch[1])
    amp = np.where((r > lo) & (r < hi), np.maximum(r, 1e-6) ** -power, 0)
    a = np.fft.ifft2(np.fft.fft2(rng.standard_normal((n, n))) * amp).real
    return (a - a.mean()) / a.std()


def rank(a):
    r = np.empty(a.size)
    r[np.argsort(a, None)] = np.linspace(0, 1, a.size)
    return r.reshape(a.shape)


def pig_positions(size=1024):
    bpy.ops.wm.open_mainfile(filepath=str(ROOT / "SourceArt/pig/pig.blend"))
    me = bpy.data.objects["SK_Pig"].data
    me.calc_loop_triangles()
    co = np.array([v.co for v in me.vertices])
    uv = np.array([d.uv for d in me.uv_layers[0].data])
    lo, hi = co.min(0), co.max(0)
    print("BOUNDS", lo.round(5).tolist(), hi.round(5).tolist())
    (ROOT / "SourceArt/pig/bounds.json").write_text(json.dumps([[100 * float(v) for v in (lo[0], -hi[1], lo[2])], [100 * float(v) for v in (hi[0], -lo[1], hi[2])]]))
    # Area-weighted surface points in Unreal's axes and centimeters.
    tri = co[np.array([t.vertices for t in me.loop_triangles])]
    area = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    u, v = rng.random((2, 420))
    u, v = np.where(u + v > 1, 1 - u, u), np.where(u + v > 1, 1 - v, v)
    t = tri[rng.choice(len(tri), 420, p=area / area.sum())]
    q = (t[:, 0] + u[:, None] * (t[:, 1] - t[:, 0]) + v[:, None] * (t[:, 2] - t[:, 0])) * (100, -100, 100)
    (ROOT / "Source/WashPigs/PigSamples.inl").write_text("".join(f"\t\t{{ {a:.1f}f, {b:.1f}f, {c:.1f}f }},\n" for a, b, c in q), newline="\n")
    # The same with normals and much denser, for water to run over.
    r2, num = np.random.default_rng(5), 5200
    pick = r2.choice(len(tri), num, p=area / area.sum())
    u, v = r2.random((2, num))
    u, v = np.where(u + v > 1, 1 - u, u), np.where(u + v > 1, 1 - v, v)
    w = np.stack([1 - u - v, u, v], 1)
    vn = np.array([v.normal for v in me.vertices])[np.array([t.vertices for t in me.loop_triangles])[pick]]
    q = np.einsum("ij,ijk->ik", w, tri[pick]) * (100, -100, 100)
    n = np.einsum("ij,ijk->ik", w, vn) * (1, -1, 1)
    n /= np.linalg.norm(n, axis=1)[:, None]
    (ROOT / "Source/WashPigs/PigSkin.inl").write_text("".join("\t\t{ %.1ff, %.1ff, %.1ff, %.2ff, %.2ff, %.2ff },\n" % (*a, *b) for a, b in zip(q, n)), newline="\n")
    idx = np.array([t.vertices for t in me.loop_triangles])[pick]
    shapes = []
    for k in (1, 2):
        c = np.array([x.co for x in bpy.data.objects[f"SK_Pig_{k}"].data.vertices])
        q = np.einsum("ij,ijk->ik", w, c[idx]) * (100, -100, 100)
        shapes.append("\t\t{\n" + "".join("\t\t\t{ %.1ff, %.1ff, %.1ff },\n" % tuple(a) for a in q) + "\t\t},\n")
    (ROOT / "Source/WashPigs/PigShapes.inl").write_text("".join(shapes), newline="\n")
    p = (co - lo) / (hi - lo)
    out, hit = np.zeros((size, size, 3)), np.zeros((size, size), bool)
    for t in me.loop_triangles:
        q = uv[list(t.loops)] * size - 0.5
        a, b = np.floor(q.min(0)).astype(int) - 1, np.ceil(q.max(0)).astype(int) + 1
        x, y = np.meshgrid(np.arange(max(a[0], 0), min(b[0], size - 1) + 1), np.arange(max(a[1], 0), min(b[1], size - 1) + 1))
        d = (q[1, 1] - q[2, 1]) * (q[0, 0] - q[2, 0]) + (q[2, 0] - q[1, 0]) * (q[0, 1] - q[2, 1])
        if abs(d) < 1e-9 or not x.size:
            continue
        w0 = ((q[1, 1] - q[2, 1]) * (x - q[2, 0]) + (q[2, 0] - q[1, 0]) * (y - q[2, 1])) / d
        w1 = ((q[2, 1] - q[0, 1]) * (x - q[2, 0]) + (q[0, 0] - q[2, 0]) * (y - q[2, 1])) / d
        w2 = 1 - w0 - w1
        m = (w0 > -0.35) & (w1 > -0.35) & (w2 > -0.35)
        v = p[list(t.vertices)]
        out[y[m], x[m]] = w0[m, None] * v[0] + w1[m, None] * v[1] + w2[m, None] * v[2]
        hit[y[m], x[m]] = True
    for _ in range(10):
        s, n = np.zeros_like(out), np.zeros(hit.shape)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            h = np.roll(hit, (dy, dx), (0, 1))
            s += np.roll(out, (dy, dx), (0, 1)) * h[..., None]
            n += h
        m = ~hit & (n > 0)
        out[m] = s[m] / n[m, None]
        hit |= m
    save("T_Pig_Pos.png", out[::-1], 16)


def coat(n=1024):
    """Wet, matted bristles on 30 cm of skin, lying along x. R: height, G: clumps, B: rank of each spot, evenly spread."""
    lean = 14 * spectrum(n, 2.0, 1, 12)  # the lie of the hair wanders
    y, x = np.mgrid[0:n, 0:n]
    out = np.zeros((n, n))
    for stretch, lo, hi, w in (((9.0, 1.0), 60, 330, 0.62), ((5.0, 1.0), 14, 80, 0.38)):
        a = spectrum(n, 0.9, lo, hi, stretch)
        out += w * a[(y + lean).astype(int) % n, x]
    clump = spectrum(n, 1.4, 5, 40, (2.6, 1.0))
    save("T_Coat.png", np.stack([rank(out), rank(clump), rank(out + 0.55 * clump)], -1))


def ripples(n=1024):
    # A narrow band of wavelengths: smooth wavelets that give crisp, separate glints. Fine noise here turns the glare to frost.
    h = spectrum(n, 0.8, 14, 58, (1.0, 0.8))
    dx, dy = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) / 2, (np.roll(h, -1, 0) - np.roll(h, 1, 0)) / 2
    k = 0.30 / np.sqrt((dx ** 2 + dy ** 2).mean())
    nrm = np.stack([-dx * k, -dy * k, np.full_like(h, 1.0)], -1)
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
    save("T_Ripple_N.png", nrm * 0.5 + 0.5)


def blur(a, sx, sy):
    f = np.fft.fftfreq(a.shape[0])
    g = np.exp(-2 * (np.pi ** 2) * ((f[None] * sx) ** 2 + (f[:, None] * sy) ** 2))
    return np.fft.ifft2(np.fft.fft2(a) * g).real


def drops(n, x, y, size, length, angle, level):
    """Splat motion-streaked droplets."""
    a = np.zeros((n, n))
    for px, py, s, l, t, v in zip(x, y, size, length, angle, level):
        for u in np.linspace(-0.5, 0.5, max(2, int(l * 1.5))):
            cx, cy = px + np.cos(t) * l * u, py + np.sin(t) * l * u
            r = int(s * 2.5) + 1
            ix, iy = int(cx), int(cy)
            if r < ix < n - r - 1 and r < iy < n - r - 1:
                gx, gy = np.arange(ix - r, ix + r + 1), np.arange(iy - r, iy + r + 1)
                k = np.exp(-((gx[None] - cx) ** 2 + (gy[:, None] - cy) ** 2) / (s * s)) * v
                a[iy - r:iy + r + 1, ix - r:ix + r + 1] = np.maximum(a[iy - r:iy + r + 1, ix - r:ix + r + 1], k)
    return a


def spray(n=512):
    c = (np.arange(n) + 0.5) / n * 2 - 1
    x, y = np.meshgrid(c, c)
    r = np.hypot(x, y)
    fade = np.clip((1 - np.maximum(abs(x), abs(y))) / 0.10, 0, 1)
    sheet = np.zeros((4 * n, 4 * n, 3))
    for i in range(4):
        # Jet clump: torn water moving along +x, soft at both ends, ragged at the sides.
        torn = rank(spectrum(n, 1.5, 1, 200, (1.0, 0.35)))
        fine = rank(spectrum(n, 0.9, 12, 256, (1.0, 0.3)))
        edge = np.clip(1.15 - (abs(y) * 1.55 + 0.75 * (torn - 0.5)) - 0.55 * abs(x) ** 3, 0, 1)
        thread = rank(spectrum(n, 1.1, 6, 256, (1.0, 0.10)))  # long threads of white water with clear water between them
        q = (np.cos(np.clip(x, -1, 1) * np.pi / 2) ** 0.8) * np.clip(edge * 1.8, 0, 1) ** 1.2 * (0.12 + 0.88 * thread ** 1.6) * (0.7 + 0.3 * fine)
        m = 420
        px, py = rng.normal(0, 0.42, m), rng.normal(0, 0.36, m)
        d = drops(n, (px + 1) * n / 2, (py + 1) * n / 2, rng.uniform(0.7, 1.5, m), rng.uniform(6, 24, m), rng.normal(0, 0.10, m), rng.uniform(0.3, 1, m))
        cell = [np.maximum(q, d * 0.8), 0.45 + 0.55 * rank(blur(torn * 0.7 + fine * 0.5, 2, 2))]
        rows = [cell]
        # Mist: fine droplets too small to see, with soft billows.
        b = rank(spectrum(n, 1.9, 1, 120))
        g = rank(spectrum(n, 0.3, 40, 256))
        rows.append([np.clip(1 - r, 0, 1) ** 1.3 * np.clip(b * 1.1 + 0.12, 0, 1) * (0.82 + 0.18 * g), 0.55 + 0.45 * b])
        # Burst: a crown seen from the side. Rays of fine streaks leave a root near the left edge and fan out along +x.
        m = 1100
        ways, reach = rng.normal(0, 0.48, 13), rng.uniform(0.35, 1.1, 13)
        way = rng.integers(0, 13, m)
        t = ways[way] + rng.normal(0, 0.10, m)
        k = 0.05 + 1.75 * rng.beta(1.0, 2.0, m) * (0.6 + 0.4 * np.cos(t)) * reach[way]
        d = drops(n, (np.cos(t) * k - 0.88 + 1) * n / 2, (np.sin(t) * k + 1) * n / 2, 0.7 + 5.0 * rng.random(m) ** 4, 3 + 30 * rng.random(m) ** 3, t + rng.normal(0, 0.24, m), rng.uniform(0.2, 1, m) * np.clip(1.25 - k * 0.55, 0.2, 1))
        rr, tt = np.hypot(x + 0.88, y), np.arctan2(y, x + 0.88)
        ray = np.interp(tt, np.linspace(-1.6, 1.6, 90), rng.uniform(0, 1, 90))
        sheet_ = np.clip(1 - rr / (0.35 + 0.75 * ray), 0, 1) * np.clip(1.1 - abs(tt) / 0.95, 0, 1) * (0.35 + 0.65 * fine)
        rows.append([np.maximum(d, sheet_ * 0.8), 0.6 + 0.4 * g])
        # Loose droplets streaked along +x.
        # A few big ones, many specks, gathered in two or three clusters with gaps between.
        m = 34
        where = rng.uniform(0.12, 0.88, (m, 2)) * n
        big = rng.random(m) ** 6
        d = drops(n, where[:, 0], where[:, 1], 0.8 + 3.0 * big, 3 + 60 * rng.random(m) ** 3, rng.normal(0, 0.22, m), 0.15 + 0.85 * rng.random(m) ** 1.8)
        rows.append([d, np.full((n, n), 0.9)])
        for j, (a, s) in enumerate(rows):
            sheet[j * n:(j + 1) * n, i * n:(i + 1) * n, 0] = a * fade
            sheet[j * n:(j + 1) * n, i * n:(i + 1) * n, 1] = s
    save("T_Spray.png", sheet)


save("T_Black.png", np.zeros((8, 8, 3)))  # stands in for the wash map until the game supplies one
pig_positions()
save("T_Noise.png", np.stack([rank(spectrum(1024, p, lo)) for p, lo in ((1.9, 1), (1.6, 4), (1.2, 16))], -1), 8)
ripples()
coat()
spray()
