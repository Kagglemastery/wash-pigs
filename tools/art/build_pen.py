"""Build the concrete pig pen, matched to refs/, and render or export it.

blender -b --factory-startup -P tools/art/build_pen.py -- [--render out.png] [--samples 96] [--save pen.blend] [--export dir]
Units are meters, Z up. The pen interior spans x 0..W, y 0..L. The player stands near y=0.
"""
import argparse, math, pathlib, sys
import bpy, bmesh
import numpy as np
from mathutils import Vector, noise

ROOT = pathlib.Path(__file__).resolve().parents[2]
TEX = ROOT / "SourceArt" / "textures"
W, L, H, T = 6.0, 9.0, 1.1, 0.14


# ---------- geometry ----------
def fbm(p, scale, octaves=4, seed=0.0):
    return noise.fractal(Vector((p[0] * scale + seed, p[1] * scale, p[2] * scale)), 1.0, 2.0, octaves)


def lines(a, b, step, r):
    n = max(1, round((b - a - 2 * r) / step))
    return [a, a + r * 0.4, *np.linspace(a + r, b - r, n + 1), b - r * 0.4, b]


def slab(name, lo, hi, step=0.05, r=0.015, chip=0.6, rough=0.004, seed=0.0):
    """A cast concrete block: rounded edges worn unevenly, faces slightly out of true."""
    ax = [lines(lo[i], hi[i], step, min(r, (hi[i] - lo[i]) / 3)) for i in range(3)]
    bm = bmesh.new()
    cache = {}

    def vert(i, j, k):
        key = (i, j, k)
        if key not in cache:
            p = Vector((ax[0][i], ax[1][j], ax[2][k]))
            rr = r * (1 + chip * max(0.0, fbm(p, 5, 3, seed) * 3))
            q = Vector(min(max(p[a], lo[a] + rr), hi[a] - rr) for a in range(3))
            d = p - q
            if d.length > 1e-9:
                n = d.normalized()
                p = q + n * rr + n * rough * fbm(p, 2.3, 4, seed + 9)
            cache[key] = bm.verts.new(p)
        return cache[key]

    n = [len(a) - 1 for a in ax]
    for a in range(3):
        b, c = (a + 1) % 3, (a + 2) % 3
        for side in (0, n[a]):
            for u in range(n[b]):
                for v in range(n[c]):
                    ids = []
                    for du, dv in ((0, 0), (1, 0), (1, 1), (0, 1)):
                        idx = [0, 0, 0]
                        idx[a], idx[b], idx[c] = side, u + du, v + dv
                        ids.append(vert(*idx))
                    if side == 0:
                        ids.reverse()
                    bm.faces.new(ids)
    return finish(name, bm)


def finish(name, bm, tile=2.0, smooth=True):
    """Box-project UVs at a fixed real-world scale so every texture keeps its true size."""
    bm.normal_update()
    uv = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        f.smooth = smooth
        a = max(range(3), key=lambda i: abs(f.normal[i]))
        for lp in f.loops:
            p = lp.vert.co
            lp[uv].uv = ((p.y, p.z), (p.x, p.z), (p.x, p.y))[a]
            lp[uv].uv /= tile
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def floor(name, x0, x1, y0, y1, step=0.03):
    """Hand-trowelled floor: shallow dips that hold water, and sludge banked against the walls."""
    nx, ny = round((x1 - x0) / step), round((y1 - y0) / step)
    bm = bmesh.new()
    sludge = []
    grid = []
    for j in range(ny + 1):
        row = []
        for i in range(nx + 1):
            x, y = x0 + (x1 - x0) * i / nx, y0 + (y1 - y0) * j / ny
            p = (x, y, 0)
            edge = min(x - x0, x1 - x, y - y0, y1 - y)
            bank = max(0.0, 1 - edge / (0.10 + 0.10 * max(0, 0.5 + fbm(p, 1.7, 3, 3))))
            bank *= max(0.0, 0.55 + 1.3 * fbm(p, 2.5, 4, 7))
            clump = max(0.0, fbm(p, 9, 4, 5)) * bank
            z = 0.010 * fbm(p, 0.55, 3) + 0.0025 * fbm(p, 4, 3, 2) + 0.022 * bank ** 1.5 + 0.03 * clump
            row.append(bm.verts.new((x, y, z)))
            sludge.append(min(1.0, bank * 1.6))
        grid.append(row)
    for j in range(ny):
        for i in range(nx):
            bm.faces.new((grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]))
    ob = finish(name, bm)
    col = ob.data.color_attributes.new("Sludge", "FLOAT_COLOR", "POINT")
    col.data.foreach_set("color", np.repeat(np.array(sludge, "f")[:, None], 4, 1).ravel())
    uv2 = ob.data.uv_layers.new(name="Unique")
    co = np.array([v.co[:2] for v in ob.data.vertices])
    vi = np.empty(len(ob.data.loops), "i")
    ob.data.loops.foreach_get("vertex_index", vi)
    uv2.data.foreach_set("uv", ((co[vi] - (x0, y0)) / (x1 - x0, y1 - y0)).astype("f").ravel())
    return ob


def bar(name, pts, radius=0.007, sag=0.0):
    """Hand-bent iron rod through pts."""
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions, cu.bevel_depth, cu.bevel_resolution, cu.use_fill_caps = "3D", radius, 3, True
    dense = []
    for a, b in zip(pts, pts[1:]):
        a, b = Vector(a), Vector(b)
        n = max(2, int((b - a).length / 0.15))
        for i in range(n + (b == Vector(pts[-1]))):
            t = i / n
            p = a.lerp(b, t)
            p += 0.006 * Vector((fbm(p, 1.5, 2, 1), fbm(p, 1.5, 2, 2), fbm(p, 1.5, 2, 3)))
            p.z -= sag * 4 * t * (1 - t)
            dense.append(p)
    sp = cu.splines.new("POLY")
    sp.points.add(len(dense) - 1)
    for q, p in zip(sp.points, dense):
        q.co = (*p, 1)
    tmp = bpy.data.objects.new(name, cu)
    bpy.context.scene.collection.objects.link(tmp)
    me = bpy.data.meshes.new_from_object(tmp.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(tmp)
    bm = bmesh.new()
    bm.from_mesh(me)
    while bm.loops.layers.uv:
        bm.loops.layers.uv.remove(bm.loops.layers.uv[0])
    return finish(name, bm, tile=0.5)


def sheet_roof(name, x0, x1, y0, y1, z0, z1):
    """Corrugated steel sheet, 76 mm pitch, sloping from z0 at x0 to z1 at x1."""
    bm = bmesh.new()
    ny = int((y1 - y0) / 0.0095)
    rows = []
    for i in range(25):
        t = i / 24
        x = x0 + (x1 - x0) * t
        rows.append([bm.verts.new((x, y0 + (y1 - y0) * j / ny,
                                   z0 + (z1 - z0) * t + 0.009 * math.sin(2 * math.pi * (y1 - y0) * j / ny / 0.076)))
                     for j in range(ny + 1)])
    for a, b in zip(rows, rows[1:]):
        for j in range(ny):
            bm.faces.new((a[j], a[j + 1], b[j + 1], b[j]))
    return finish(name, bm)


# ---------- materials ----------
class Nodes:
    def __init__(self, name):
        self.mat = bpy.data.materials.new(name)
        self.mat.use_nodes = True
        self.t = self.mat.node_tree
        self.bsdf = next(n for n in self.t.nodes if n.type == "BSDF_PRINCIPLED")

    def add(self, kind, **props):
        ins = props.pop("ins", {})
        n = self.t.nodes.new(kind)
        for k, v in props.items():
            setattr(n, k, v)
        for k, v in ins.items():
            self.put(v, n.inputs[k])
        return n

    def put(self, v, sock):
        if isinstance(v, bpy.types.NodeSocket):
            self.t.links.new(v, sock)
        else:
            sock.default_value = v

    def tex(self, file, scale=1.0, data=False, uv="UVMap"):
        img = bpy.data.images.load(str(TEX / file), check_existing=True)
        if data:
            img.colorspace_settings.name = "Non-Color"
        m = self.add("ShaderNodeMapping", ins={0: self.add("ShaderNodeUVMap", uv_map=uv).outputs[0], 3: (scale,) * 3})
        return self.add("ShaderNodeTexImage", image=img, ins={0: m.outputs[0]}).outputs[0]

    def math(self, op, a, b=0.0, clamp=False):
        return self.add("ShaderNodeMath", operation=op, use_clamp=clamp, ins={0: a, 1: b}).outputs[0]

    def ramp(self, v, lo, hi, a=0.0, b=1.0):
        return self.add("ShaderNodeMapRange", interpolation_type="SMOOTHSTEP", ins={0: v, 1: lo, 2: hi, 3: a, 4: b}).outputs[0]

    def noise(self, scale, detail=5, rough=0.55, stretch=(1, 1, 1), distortion=0.0):
        g = self.add("ShaderNodeNewGeometry").outputs["Position"]
        m = self.add("ShaderNodeMapping", ins={0: g, 3: stretch})
        return self.add("ShaderNodeTexNoise", ins={"Vector": m.outputs[0], "Scale": scale, "Detail": detail,
                                                   "Roughness": rough, "Distortion": distortion}).outputs[0]

    def mix(self, f, a, b, mode="MIX"):
        n = self.add("ShaderNodeMix", data_type="RGBA", blend_type=mode)
        s = [i for i in n.inputs if i.enabled]
        for v, k in zip((f, a, b), s):
            self.put(v, k)
        return next(o for o in n.outputs if o.enabled)

    def sep(self, c):
        return self.add("ShaderNodeSeparateColor", ins={0: c}).outputs

    def out(self, **k):
        for name, v in k.items():
            self.put(v, self.bsdf.inputs[name.replace("_", " ")])
        return self.mat


def rgb(r, g, b):
    return (r, g, b, 1)


def mat_floor():
    n = Nodes("M_WetFloor")
    base, arm = n.tex("brushed_concrete_Diffuse.jpg"), n.sep(n.tex("brushed_concrete_arm.jpg", data=True))
    mud = n.tex("brown_mud_03_Diffuse.jpg", 1.6)
    sludge = n.add("ShaderNodeVertexColor", layer_name="Sludge").outputs[0]
    # A thin brown film of muck lies in drifts, thicker away from the hosed centre.
    film = n.math("MULTIPLY", n.ramp(n.noise(0.9, 6, 0.6), 0.42, 0.66), n.ramp(n.noise(7, 6, 0.65), 0.3, 0.7))
    crust = n.math("MULTIPLY", sludge, n.ramp(n.noise(14, 5), 0.32, 0.55), True)
    wet = n.mix(1.0, base, rgb(0.10, 0.094, 0.09), "MULTIPLY")
    c = n.mix(n.math("MULTIPLY", film, 0.65), wet, n.mix(1.0, mud, rgb(0.27, 0.21, 0.15), "MULTIPLY"))
    c = n.mix(crust, c, n.mix(1.0, mud, rgb(0.62, 0.48, 0.30), "MULTIPLY"))
    # Standing water: smooth where it pools, broken by trowel marks where the film is thin.
    pool = n.ramp(n.noise(0.7, 4, 0.5, distortion=0.4), 0.40, 0.60)
    r = n.math("ADD", n.math("MULTIPLY", arm[1], 0.10), n.math("MULTIPLY", film, 0.12))
    r = n.math("ADD", n.math("MULTIPLY", r, n.math("SUBTRACT", 1.25, pool)), 0.035)
    r = n.math("ADD", r, n.math("MULTIPLY", crust, 0.35))
    nm = n.add("ShaderNodeNormalMap", uv_map="UVMap", ins={0: n.math("SUBTRACT", 1.0, n.math("MULTIPLY", pool, 0.75)),
                                                       1: n.tex("brushed_concrete_nor_gl.jpg", data=True)}).outputs[0]
    ripple = n.math("ADD", n.noise(34, 3, 0.5, (0.6, 1, 1), 0.8), n.math("MULTIPLY", n.noise(110, 2, 0.5), 0.3))
    bump = n.add("ShaderNodeBump", ins={"Strength": 0.7, "Distance": 0.005, "Height": ripple, "Normal": nm}).outputs[0]
    return n.out(Base_Color=c, Roughness=r, Normal=bump, Specular_IOR_Level=0.5)


def mat_wall():
    n = Nodes("M_PenWall")
    arm = n.sep(n.tex("dirty_concrete_arm.jpg", data=True))
    base = n.mix(n.ramp(n.noise(0.8, 5, 0.6), 0.44, 0.52), n.tex("dirty_concrete_Diffuse.jpg", 0.83),
                 n.mix(1.0, n.tex("brushed_concrete_Diffuse.jpg", 1.37), rgb(1.9, 1.8, 1.65), "MULTIPLY"))
    geo = n.add("ShaderNodeNewGeometry").outputs
    z = n.add("ShaderNodeSeparateXYZ", ins={0: geo["Position"]}).outputs[2]
    up = n.add("ShaderNodeSeparateXYZ", ins={0: geo["Normal"]}).outputs[2]
    streak = n.noise(3.5, 6, 0.6, (1, 1, 0.12))
    blotch = n.noise(1.6, 6, 0.62)
    grime = n.ramp(n.math("ADD", n.math("MULTIPLY", z, -0.55), n.math("ADD", streak, blotch)), 0.10, 0.85)
    dry = n.mix(1.0, base, rgb(0.30, 0.262, 0.215), "MULTIPLY")
    dark = n.mix(1.0, base, rgb(0.055, 0.048, 0.040), "MULTIPLY")
    c = n.mix(grime, dry, dark)
    c = n.mix(n.math("MULTIPLY", n.ramp(n.noise(5, 6, 0.65), 0.55, 0.72), n.ramp(z, 0.55, 0.0)), c, rgb(0.085, 0.055, 0.026))
    cap = n.ramp(up, 0.35, 0.8)  # hoof and hand wear keeps the top pale
    c = n.mix(cap, c, n.mix(1.0, base, rgb(0.95, 0.92, 0.86), "MULTIPLY"))
    r = n.math("SUBTRACT", arm[1], n.math("MULTIPLY", n.ramp(blotch, 0.4, 0.65), n.ramp(z, 1.0, 0.1, 0.1, 0.42)), True)
    nm = n.add("ShaderNodeNormalMap", uv_map="UVMap", ins={0: 1.0, 1: n.tex("dirty_concrete_nor_gl.jpg", data=True)}).outputs[0]
    return n.out(Base_Color=c, Roughness=r, Normal=nm)


def mat_dry(name, tint, file="concrete_wall_007"):
    n = Nodes(name)
    nm = n.add("ShaderNodeNormalMap", uv_map="UVMap", ins={1: n.tex(file + "_nor_gl.jpg", data=True)}).outputs[0]
    return n.out(Base_Color=n.mix(1.0, n.tex(file + "_Diffuse.jpg"), rgb(*tint), "MULTIPLY"),
                 Roughness=n.sep(n.tex(file + "_arm.jpg", data=True))[1], Normal=nm)


def mat_iron():
    n = Nodes("M_RustedIron")
    rust = n.ramp(n.noise(28, 6, 0.65), 0.38, 0.6)
    c = n.mix(rust, rgb(0.045, 0.043, 0.042), n.mix(n.noise(90, 4), rgb(0.10, 0.035, 0.013), rgb(0.21, 0.085, 0.032)))
    bump = n.add("ShaderNodeBump", ins={"Strength": 0.4, "Distance": 0.002, "Height": n.noise(160, 4)}).outputs[0]
    return n.out(Base_Color=c, Metallic=n.math("SUBTRACT", 0.8, rust, True), Roughness=n.ramp(rust, 0, 1, 0.45, 0.85), Normal=bump)


def mat_roof():
    n = Nodes("M_RoofSheet")
    c = n.mix(n.ramp(n.noise(1.2, 7, 0.65), 0.5, 0.68), rgb(0.16, 0.155, 0.15), rgb(0.11, 0.05, 0.022))
    return n.out(Base_Color=c, Metallic=0.35, Roughness=0.55)


def mat_tarp():
    n = Nodes("M_BlueTarp")
    c = n.mix(n.noise(2.5, 5), rgb(0.02, 0.16, 0.42), rgb(0.05, 0.27, 0.55))
    return n.out(Base_Color=c, Roughness=0.45, Transmission_Weight=0.55)


# ---------- scene ----------
def build():
    wall, dry, iron = mat_wall(), mat_dry("M_Column", (0.72, 0.68, 0.62)), mat_iron()
    parts = []

    def add(ob, mat):
        ob.data.materials.append(mat)
        parts.append(ob)

    fm = mat_floor()
    add(floor("SM_Pen_Floor", 0, W, 0, L), fm)
    add(floor("SM_Pen_FloorNext", W + T, 2 * W + T, 0, L, 0.06), fm)
    add(floor("SM_Pen_FloorBack", 0, 2 * W + T, L + T, L + T + 4, 0.08), fm)
    add(slab("SM_Pen_WallRight", (W, -1, -0.1), (W + T, L, H), seed=1), wall)
    add(slab("SM_Pen_WallLeft", (-T, -1, -0.1), (0, L, H), seed=2), wall)
    add(slab("SM_Pen_WallBack", (-T, L, -0.1), (2 * W + 2 * T, L + T, H + 0.05), seed=3), wall)
    add(slab("SM_Pen_WallFront", (-T, -T, -0.1), (W, 0, H), seed=4), wall)
    add(slab("SM_Pen_WallNextRight", (2 * W + T, -1, -0.1), (2 * W + 2 * T, L, H), 0.08, seed=5), wall)
    add(slab("SM_Pen_WallFar", (-T, L + T + 4, -0.1), (2 * W + 2 * T, L + 2 * T + 4, H), 0.08, seed=6), wall)
    for i, (x, y) in enumerate([(W - 0.03, L - 0.03), (W - 0.03, -0.9), (-0.17, L - 0.03), (2 * W + T, L - 0.03), (W - 0.03, L + T + 4)]):
        add(slab(f"SM_Column_{i:02d}", (x, y, -0.1), (x + 0.2, y + 0.2, 3.3), 0.06, 0.012, seed=20 + i), dry)
    for tag, x0, x1, y in (("Right", None, None, None),):
        x = W + T / 2
        posts = np.arange(0.4, L - 0.2, 1.7)
        for i, py in enumerate(posts):
            add(bar(f"SM_RailPost_{i:02d}", [(x, py, H - 0.05), (x + 0.004, py, H + 0.40)], 0.008), iron)
        add(bar("SM_RailTop", [(x, -0.6, H + 0.40), *[(x, p, H + 0.40) for p in posts], (x, L, H + 0.38)], 0.009, 0.008), iron)
    xb = np.arange(0.8, 2 * W, 2.3)
    for i, px in enumerate(xb):
        add(bar(f"SM_RailBackPost_{i:02d}", [(px, L + T / 2, H), (px, L + T / 2, H + 0.42)], 0.007), iron)
    add(bar("SM_RailBack", [(0, L + T / 2, H + 0.42), *[(p, L + T / 2, H + 0.42) for p in xb], (2 * W, L + T / 2, H + 0.42)], 0.006, 0.02), iron)
    # Missing roof sheets make the narrow glare patches on the wet floor. The left eave is a blue tarp.
    roof = mat_roof()
    x0, x1, z = -1.6, 2 * W + 1.6, lambda x: 3.15 + 0.6 * (x + 1.6) / (2 * W + 3.2)
    gaps = [(1.0, 1.9, 5.2, 8.2), (3.55, 4.35, 3.4, 6.6), (8.5, 9.4, 4.0, 7.5)]
    cuts = sorted({x0, x1, *[v for g in gaps for v in g[:2]]})
    n = 0
    for a, b in zip(cuts, cuts[1:]):
        spans = [(-2.5, L + 6.5)]
        for g in gaps:
            if g[0] <= a < g[1]:
                spans = [(-2.5, g[2]), (g[3], L + 6.5)]
        for y0, y1 in spans:
            add(sheet_roof(f"SM_Roof_{n:02d}", a, b, y0, y1, z(a), z(b)), roof)
            n += 1
    add(sheet_roof("SM_Tarp", -3.4, -1.55, 1.0, L + 1.0, 2.55, 3.16), mat_tarp())
    return parts


def light(scene, sky=3.0, backdrop=1.6, rot=0.0):
    """Cloudy sky lights the pen; the camera sees greenery outside, as in the footage."""
    w = bpy.data.worlds.new("Daylight")
    scene.world = w
    w.use_nodes = True
    t = w.node_tree

    def env(file, strength, angle):
        tc, m = t.nodes.new("ShaderNodeTexCoord"), t.nodes.new("ShaderNodeMapping")
        m.inputs[2].default_value[2] = math.radians(angle)
        e, bg = t.nodes.new("ShaderNodeTexEnvironment"), t.nodes.new("ShaderNodeBackground")
        e.image = bpy.data.images.load(str(TEX / file))
        t.links.new(tc.outputs["Generated"], m.inputs[0])
        t.links.new(m.outputs[0], e.inputs[0])
        t.links.new(e.outputs[0], bg.inputs[0])
        bg.inputs[1].default_value = strength
        return bg.outputs[0]

    mix, path = t.nodes.new("ShaderNodeMixShader"), t.nodes.new("ShaderNodeLightPath")
    t.links.new(path.outputs["Is Camera Ray"], mix.inputs[0])
    t.links.new(env("hausdorf_meadow.hdr", sky, rot), mix.inputs[1])
    t.links.new(env("green_sanctuary.hdr", backdrop, 0), mix.inputs[2])
    out = next(n for n in t.nodes if n.type == "OUTPUT_WORLD")
    t.links.new(mix.outputs[0], out.inputs[0])


def camera(scene, loc=(2.8, 0.15, 2.05), yaw=-15, pitch=-18, hfov=66):
    cam = bpy.data.objects.new("PlayerView", bpy.data.cameras.new("PlayerView"))
    cam.data.angle = math.radians(hfov)
    cam.location = loc
    cam.rotation_euler = (math.radians(90 + pitch), 0, math.radians(yaw))
    scene.collection.objects.link(cam)
    scene.camera = cam


def render(scene, path, samples, exposure):
    p = bpy.context.preferences.addons["cycles"].preferences
    p.compute_device_type = "OPTIX"
    p.get_devices()
    for d in p.devices:
        d.use = d.type == "OPTIX"
    scene.render.engine = "CYCLES"
    c = scene.cycles
    c.device, c.samples, c.use_denoising, c.denoiser, c.max_bounces = "GPU", samples, True, "OPTIX", 8
    r = scene.render
    r.resolution_x, r.resolution_y, r.filepath = 1024, 576, str(pathlib.Path(path).resolve())
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = exposure
    bpy.ops.render.render(write_still=True)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--render")
    a.add_argument("--samples", type=int, default=96)
    a.add_argument("--exposure", type=float, default=1.0)
    a.add_argument("--sky-rotation", type=float, default=0)
    a.add_argument("--save")
    a.add_argument("--export")
    o = a.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    parts = build()
    light(s, rot=o.sky_rotation)
    camera(s)
    print("PARTS", len(parts), "TRIS", sum(2 * len(p.data.polygons) for p in parts))
    if o.save:
        bpy.ops.wm.save_as_mainfile(filepath=str(pathlib.Path(o.save).resolve()))
    if o.export:
        out = pathlib.Path(o.export).resolve()
        out.mkdir(parents=True, exist_ok=True)
        for p in parts:
            bpy.ops.object.select_all(action="DESELECT")
            p.select_set(True)
            bpy.context.view_layer.objects.active = p
            bpy.ops.export_scene.fbx(filepath=str(out / f"{p.name}.fbx"), use_selection=True, object_types={"MESH"},
                                     apply_scale_options="FBX_SCALE_UNITS", mesh_smooth_type="FACE", use_tspace=False,
                                     colors_type="LINEAR", path_mode="STRIP")
    if o.render:
        render(s, o.render, o.samples, o.exposure)


if __name__ == "__main__":
    main()
