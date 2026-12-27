"""Load the source hog and reshape it to the pigs in refs/. Imported by build_pig.py.

Source: "Domestic Pig - male" by NoaSeller, CC Attribution, SourceArt/pig/male.glb.
Working units are the source's own: head towards -Y, feet at z=0, about 1.7 long. finalize() applies SCALE.
"""
import math, pathlib
import bpy, bmesh
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCALE = 0.80
EAR_BASE = np.array([0.098, -0.775, 0.700])


def smooth(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def load():
    bpy.ops.import_scene.gltf(filepath=str(ROOT / "SourceArt/pig/male.glb"))
    src = next(o for o in bpy.data.objects if o.type == "MESH")
    bm = bmesh.new()
    bm.from_mesh(src.data)
    bm.transform(src.matrix_world)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    for f in bm.faces:
        f.smooth, f.material_index = True, 0
    me = bpy.data.meshes.new("SK_Pig")
    bm.to_mesh(me)
    bm.free()
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    ob = bpy.data.objects.new("SK_Pig", me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def coords(ob):
    p = np.empty(len(ob.data.vertices) * 3, "f4")
    ob.data.vertices.foreach_get("co", p)
    return p.reshape(-1, 3).astype("f8")


def edges(ob):
    e = np.empty(len(ob.data.edges) * 2, "i4")
    ob.data.edges.foreach_get("vertices", e)
    return e.reshape(-1, 2)


def relax(p, e, w, n):
    """Laplacian smoothing, scaled per vertex by w."""
    deg = np.bincount(e.ravel(), minlength=len(p))[:, None]
    for _ in range(n):
        s = np.zeros_like(p)
        np.add.at(s, e[:, 0], p[e[:, 1]])
        np.add.at(s, e[:, 1], p[e[:, 0]])
        p = p + w[:, None] * (s / deg - p)
    return p


def surface_distance(p, e, sources, limit):
    """Shortest distance along mesh edges from the source vertices."""
    d = np.full(len(p), np.inf)
    d[sources] = 0
    length = np.linalg.norm(p[e[:, 0]] - p[e[:, 1]], axis=1)
    while True:
        n = d.copy()
        np.minimum.at(n, e[:, 1], d[e[:, 0]] + length)
        np.minimum.at(n, e[:, 0], d[e[:, 1]] + length)
        n[n > limit] = np.inf
        if np.array_equal(n, d):
            return d
        d = n


def ear_weight(p, e):
    """0 on the head, 1 at the ear tip, by distance along the skin so the skull is never picked up."""
    tips = []
    for side in (1, -1):
        c = np.where((p[:, 0] * side > 0.09) & (p[:, 1] < -0.70) & (p[:, 1] > -0.95), p[:, 2], -1)
        tips.append(int(c.argmax()))
    d = surface_distance(p, e, tips, 0.30)
    return smooth(np.where(np.isfinite(d), 0.235 - d, 0), 0.0, 0.17)


def rump(p, e):
    """Replace the scrotum with a fitted rounded surface and a shallow cleft."""
    def ramp(v, k):
        x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
        return smooth(y, 0.50, 0.56) * smooth(0.13 - x, 0, 0.04) * smooth(z, 0.36, 0.43) * smooth(0.66 - z, 0, k)

    w = ramp(p, 0.04)
    p = relax(p, e, w, 400)
    x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
    ring = (y > 0.50) & (x < 0.19) & (z > 0.46) & (z < 0.74) & (w < 0.02) & ~((x < 0.045) & (z > 0.68))
    basis = lambda x, z: np.stack([np.ones_like(x), x ** 2, x ** 4, z, z ** 2, z ** 3, x ** 2 * z], 1)
    k = np.linalg.lstsq(basis(x[ring], z[ring]), y[ring], rcond=None)[0]
    cleft = 0.016 * np.exp(-(x / 0.013) ** 2) * smooth(z, 0.42, 0.50) * smooth(0.66 - z, 0, 0.05)
    p[:, 1] += w * (basis(x, z) @ k - cleft - y)
    return relax(p, e, 0.6 * smooth(w, 0, 0.1) * smooth(1.001 - w, 0, 0.05), 40)


def reshape(ob):
    p, e = coords(ob), edges(ob)
    side = np.where(p[:, 0] >= 0, 1.0, -1.0)
    # Castrated market hog: let a membrane replace the scrotum, and soften the sheath.
    p = rump(p, e)
    x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
    w = smooth(0.09 - x, 0, 0.03) * smooth(y, -0.02, 0.03) * smooth(0.24 - y, 0, 0.05) * smooth(0.40 - z, 0, 0.05)
    p = relax(p, e, w * 0.9, 120)
    # Heavier barrel, belly and jowl.
    x, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
    trunk = smooth(z, 0.26, 0.42)
    barrel = np.exp(-((y - 0.02) / 0.36) ** 2)
    p[:, 0] *= 1 + trunk * (0.07 + 0.11 * barrel)
    p[:, 2] -= 0.022 * barrel * smooth(0.55 - z, 0, 0.2) * smooth(z, 0.27, 0.31) * smooth(0.20 - x, 0, 0.12)
    jowl = np.exp(-((y + 0.72) / 0.09) ** 2) * smooth(0.55 - z, 0, 0.14)
    p[:, 0] *= 1 + 0.10 * jowl
    p[:, 2] -= 0.008 * jowl
    # Lop ears: larger, and folded forward and out over the eyes, more towards the tip.
    w = ear_weight(p, e)
    q = np.stack([np.abs(p[:, 0]), p[:, 1], p[:, 2]], 1) - EAR_BASE
    # Broad leaves rather than long strips: a little shorter and much wider than the source.
    tip = q[np.argmax(np.linalg.norm(q, axis=1) * (w > 0.9))].copy()
    tip /= np.linalg.norm(tip)
    along = np.outer(q @ tip, tip)
    far = np.clip((q @ tip) / (q[w > 0.5] @ tip).max(), 0, 1)
    wide = (1 + 0.65 * np.sin(np.pi * far)) * np.sqrt(1 - (0.96 * smooth(far, 0.35, 1.0)) ** 2)  # a rounded end
    q = along * (1 + 0.12 * w)[:, None] + (q - along) * (1 + (wide - 1) * smooth(w, 0.05, 0.3))[:, None]
    for axis, amount in ((0, 88.0), (1, 30.0)):
        a = np.radians(amount) * w
        i, j = ((1, 2), (2, 0))[axis]
        u, v = q[:, i].copy(), q[:, j].copy()
        q[:, i], q[:, j] = np.cos(a) * u - np.sin(a) * v, np.sin(a) * u + np.cos(a) * v
    q += EAR_BASE
    q[:, 0] *= side
    p = np.where(w[:, None] > 0, q, p)
    p = relax(p, e, 0.5 * smooth(w, 0.0, 0.05) * smooth(0.75 - w, 0, 0.3), 6)
    p = relax(p, e, 0.6 * smooth(w, 0.55, 0.85), 10)  # round off the tips
    ob.data.vertices.foreach_set("co", p.astype("f4").ravel())
    ob.data.update()
    return w


def sculpt(ob):
    """After reshape(): the sculpted head and body. Vertex count, order and UVs stay the same."""
    import pig_body, pig_head
    e = edges(ob)
    put(ob, pig_body.shape(pig_head.shape(coords(ob), e), e))
    pig_head.thin(ob, e)


def fatten(ob):
    """After finalize() and the rig: put market weight on the average pig. The other shapes start from it."""
    import pig_body
    put(ob, pig_body.fatten(coords(ob) / SCALE, 1.4) * SCALE)


def variant(ob, k):
    """After finalize(): turn the average pig into body shape k."""
    import pig_body
    p = coords(ob) / SCALE
    put(ob, (p + 0.5 * (pig_body.variant(p, k) - p)) * SCALE)  # half strength: the average pig is already fat


def put(ob, p):
    ob.data.vertices.foreach_set("co", p.astype("f4").ravel())
    ob.data.update()


def finalize(ob):
    p = coords(ob) * SCALE
    p[:, 2] -= p[:, 2].min()
    ob.data.vertices.foreach_set("co", p.astype("f4").ravel())
    ob.data.update()
