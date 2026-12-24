"""Paint and bake the pig's textures from 3D fields, so there are no seams.

blender -b --factory-startup -P tools/art/bake_pig.py -- [--size 4096]
Writes to SourceArt/textures:
  T_Pig_BC.png    clean skin colour, sRGB
  T_Pig_N.png     folds, pores and bristles, DirectX normal
  T_Pig_ORM.png   occlusion, roughness, metallic, linear
  T_Pig_Mud.png   R wash threshold (0 clears first), G bristle clumps, B thickness, linear
"""
import argparse, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import bpy
import numpy as np
import pig_shape as P

OUT = P.ROOT / "SourceArt" / "textures"
EYE = (0.049, -0.669, 0.481)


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


def fields(g):
    f = {}
    ear = g.node("ShaderNodeVertexColor", layer_name="Ear").outputs[0]
    leg = g.step(g.z, 0.30, 0.20)
    f["hoof"] = g.step(g.add(g.z, g.mul(g.add(g.noise(25), -0.5), 0.012)), 0.040, 0.034)
    f["eye"] = g.ball(EYE, 0.0070, 0.0085)
    lid = g.ball(EYE, 0.010, 0.028)
    snout = g.step(g.y, -0.770, -0.815)
    nostril = g.ball((0.0135, -0.832, 0.388), 0.0045, 0.008)
    belly = g.mul(g.step(g.z, 0.36, 0.28), g.step(g.ax, 0.13, 0.06), g.step(g.y, -0.35, -0.25))
    f.update(ear=ear, leg=leg, lid=lid, snout=snout, nostril=nostril)
    bald = g.m("MAXIMUM", g.m("MAXIMUM", g.mul(ear, 0.75), snout), g.m("MAXIMUM", f["hoof"], f["eye"]))
    f["hairy"] = g.m("SUBTRACT", 1.0, bald)
    # Coat runs nose to tail on the trunk and downwards on the legs.
    def strands(across, along, detail, warp):
        n = g.node("ShaderNodeMix")
        g.put(leg, n.inputs[0])
        g.put(g.noise((across, along, across), detail, 0.55, warp), n.inputs[2])
        g.put(g.noise((across, across, along), detail, 0.55, warp), n.inputs[3])
        return n.outputs[0]
    f["fine"] = strands(780, 60, 2, 0.35)
    f["clump"] = strands(420, 46, 3, 0.4)
    # Skin folds: behind the shoulder, round the neck, and at the knees and hocks.
    fold = g.node("ShaderNodeTexWave", wave_type="BANDS", bands_direction="Y")
    for k, v in (("Vector", g.pos), ("Scale", 19.0), ("Distortion", 3.2), ("Detail", 3.0), ("Detail Scale", 1.3)):
        g.put(v, fold.inputs[k])
    shoulder = g.mul(g.step(g.y, -0.27, -0.23), g.step(g.y, -0.10, -0.19), g.step(g.z, 0.26, 0.34), g.step(g.z, 0.56, 0.42))
    neck = g.mul(g.step(g.y, -0.60, -0.55), g.step(g.y, -0.42, -0.50), g.step(g.z, 0.58, 0.46))
    knee = g.mul(leg, g.step(g.z, 0.06, 0.10), 0.5)
    f["folds"] = g.mul(g.m("POWER", fold.outputs[1], 2.5), g.step(g.noise((14, 26, 9), 3), 0.36, 0.60), g.m("MAXIMUM", g.m("MAXIMUM", shoulder, g.mul(neck, 0.8)), knee))
    lane = g.noise((90, 7, 150), 2, 0.5, 1.2)
    f["scratch"] = g.mul(g.step(g.m("ABSOLUTE", g.add(lane, -0.5)), 0.012, 0.004), g.step(g.noise(10, 3), 0.58, 0.66), f["hairy"], g.m("SUBTRACT", 1.0, leg))
    # Broad soft creases where the skin hangs: flank, brisket and thigh.
    crease = g.noise((20, 75, 14), 4, 0.6, 1.0)
    f["crease"] = g.mul(g.step(g.m("ABSOLUTE", g.add(crease, -0.5)), 0.07, 0.0), g.step(g.z, 0.60, 0.40), f["hairy"], g.step(g.noise(6, 3), 0.42, 0.60))
    f["pores"] = g.noise(900, 2)
    f["belly"] = belly
    return f


def skin_colour(g, f):
    big, mid = g.noise(5, 4, 0.55), g.noise(24, 5, 0.6)
    c = g.mix(g.step(big, 0.35, 0.65), (0.53, 0.235, 0.160), (0.61, 0.305, 0.215))
    c = g.mix(g.mul(g.step(mid, 0.50, 0.75), 0.45), c, (0.52, 0.165, 0.120))
    rosy = g.m("MAXIMUM", g.m("MAXIMUM", g.mul(f["ear"], 0.85), g.mul(f["snout"], 0.75)), g.m("MAXIMUM", g.mul(f["lid"], 0.75), g.mul(f["belly"], 0.4)))
    # Blood-flushed areas over the hams, shoulders and flanks, then scratches from other pigs.
    flush = g.mul(g.step(g.noise((6, 6, 8), 5, 0.62, 0.8), 0.50, 0.66), g.step(g.z, 0.70, 0.52))
    c = g.mix(g.mul(flush, 0.34), c, (0.50, 0.125, 0.105))
    c = g.mix(g.mul(f["scratch"], 0.55), c, (0.40, 0.075, 0.060))
    c = g.mix(rosy, c, (0.57, 0.185, 0.155))
    c = g.mix(g.m("MAXIMUM", g.mul(f["folds"], 0.38), g.mul(f["crease"], 0.16)), c, (0.42, 0.155, 0.110))
    c = g.mix(g.mul(g.step(f["fine"], 0.54, 0.68), f["hairy"], 0.42), c, (0.70, 0.47, 0.31))  # pale bristles
    c = g.mix(g.mul(g.step(f["clump"], 0.58, 0.74), f["hairy"], 0.22), c, (0.36, 0.19, 0.11))
    c = g.mix(g.mul(g.step(g.noise(70, 3), 0.70, 0.76), 0.55), c, (0.33, 0.12, 0.085))  # spots and scabs
    stain = g.mul(g.step(g.z, 0.24, 0.05), g.step(g.noise(16, 5, 0.6), 0.25, 0.65), 0.75)
    c = g.mix(stain, c, (0.33, 0.165, 0.080))
    c = g.mix(f["hoof"], c, g.mix(g.noise((60, 60, 14), 4), (0.085, 0.060, 0.042), (0.26, 0.17, 0.105)))
    c = g.mix(f["nostril"], c, (0.10, 0.025, 0.020))
    big = g.step(g.noise((9, 5, 9), 5, 0.62), 0.32, 0.70)
    c = g.node("ShaderNodeVectorMath", c, g.mix(big, (0.70, 0.53, 0.56), (0.90, 0.78, 0.82)), operation="MULTIPLY").outputs[0]
    iris = g.ball(EYE, 0.0032, 0.0040)
    return g.mix(f["eye"], c, g.mix(iris, (0.085, 0.040, 0.020), (0.004, 0.003, 0.003)))


def height(g, f):
    """Meters."""
    hair = g.mul(f["hairy"], g.add(g.mul(f["fine"], 0.00055), g.mul(f["clump"], 0.0011)))
    skin = g.add(g.mul(f["pores"], 0.00016), g.mul(g.noise(140, 4, 0.6), 0.0007), g.mul(f["folds"], -0.0045), g.mul(f["crease"], -0.0016))
    return g.mul(g.add(hair, skin), g.m("SUBTRACT", 1.0, g.m("MAXIMUM", f["eye"], g.mul(f["hoof"], 0.6))))


def mud(g, f):
    """Raw threshold (ranked later), clumps, thickness."""
    patch = g.add(g.mul(g.noise(7, 6, 0.6, 0.4), 1.0), g.mul(g.noise(38, 4, 0.6), 0.42))
    hang = g.mul(g.step(g.z, 0.34, 0.08), 0.10)  # legs hold on longest
    back = g.mul(g.step(g.z, 0.52, 0.66), 0.05)
    face = g.mul(g.m("MAXIMUM", f["ear"], g.step(g.y, -0.58, -0.70)), -0.10)
    grip = g.mul(g.add(f["clump"], -0.5), 0.38, f["hairy"])
    speck = g.mul(g.step(g.noise(210, 2), 0.60, 0.68), 0.05)
    thick = g.step(g.add(g.noise(11, 5, 0.6), hang, back), 0.35, 0.72)
    clump = g.step(g.add(f["clump"], g.mul(g.add(f["fine"], -0.5), 0.6)), 0.38, 0.66)
    raw = g.m("MULTIPLY_ADD", g.add(patch, hang, back, face, grip, speck), 0.5, 0.05)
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


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--size", type=int, default=4096)
    o = a.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ob = P.load()
    ear = P.reshape(ob)
    P.finalize(ob)
    col = ob.data.color_attributes.new("Ear", "FLOAT_COLOR", "POINT")
    col.data.foreach_set("color", np.repeat(ear.astype("f4")[:, None], 4, 1).ravel())
    s = bpy.context.scene
    s.render.engine, s.cycles.device = "CYCLES", "GPU"
    p = bpy.context.preferences.addons["cycles"].preferences
    p.compute_device_type = "OPTIX"
    p.get_devices()
    for d in p.devices:
        d.use = d.type == "OPTIX"
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    mat = bpy.data.materials.new("Paint")
    mat.use_nodes = True
    ob.data.materials.append(mat)
    t = mat.node_tree
    t.nodes.clear()
    g = Graph(t)
    f = fields(g)
    out, emit = g.node("ShaderNodeOutputMaterial"), g.node("ShaderNodeEmission")
    t.links.new(emit.outputs[0], out.inputs[0])

    g.put(skin_colour(g, f), emit.inputs[0])
    bc = bake(ob, "bc", o.size, "EMIT")
    mask = bc[..., 3] > 0.5
    lin = np.clip(dilate(bc[..., :3], mask), 0, 1)
    save("T_Pig_BC", np.where(lin <= 0.0031308, lin * 12.92, 1.055 * lin ** (1 / 2.4) - 0.055), True)

    g.put(mud(g, f), emit.inputs[0])
    md = bake(ob, "mud", o.size, "EMIT")[..., :3]
    v = md[..., 0][mask]
    r = np.empty(v.size, "f4")
    r[np.argsort(v)] = np.linspace(0, 1, v.size, dtype="f4")
    md[..., 0][mask] = r
    save("T_Pig_Mud", dilate(md, mask))

    rough = g.add(0.56, g.mul(g.add(g.noise(60, 4), -0.5), 0.40), g.mul(g.add(f["fine"], -0.5), 0.35), g.mul(f["snout"], -0.14), g.mul(f["eye"], -0.45), g.mul(f["hoof"], 0.08))
    ao = g.m("SUBTRACT", 1.0, g.mul(f["folds"], 0.35))
    g.put(g.node("ShaderNodeCombineColor", ao, rough, 0.0).outputs[0], emit.inputs[0])
    save("T_Pig_ORM", dilate(bake(ob, "orm", o.size, "EMIT")[..., :3], mask))

    bump, bsdf = g.node("ShaderNodeBump"), g.node("ShaderNodeBsdfDiffuse")
    bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = 1.0, 1.0
    g.put(height(g, f), bump.inputs["Height"])
    g.put(bump.outputs[0], bsdf.inputs["Normal"])
    t.links.new(bsdf.outputs[0], out.inputs[0])
    save("T_Pig_N", dilate(bake(ob, "n", o.size, "NORMAL", samples=4)[..., :3], mask))
    print("COVER", round(float(mask.mean()), 3))


if __name__ == "__main__":
    main()
