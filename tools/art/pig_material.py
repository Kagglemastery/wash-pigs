"""Preview material for the pig. The Unreal skin material must reproduce this mud logic.

wash: 0 = untouched mud, 1 = clean. Mud remains where wash < T_Pig_Mud.R.
"""
import bpy
from bake_pig import Graph, OUT


def pig_material(name="M_Pig", wash=0.0, wet=1.0, patch=0.0, offset=0.0):
    """`patch` makes wash vary over the body, as if partly hosed."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    g = Graph(m.node_tree)
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")

    def tex(file, colour=False):
        i = bpy.data.images.load(str(OUT / file), check_existing=True)
        i.colorspace_settings.name = "sRGB" if colour else "Non-Color"
        return g.node("ShaderNodeTexImage", image=i).outputs[0]

    bc, n = tex("T_Pig_BC.png", True), tex("T_Pig_N.png")
    thr, clump, thick = g.node("ShaderNodeSeparateColor", tex("T_Pig_Mud.png")).outputs
    ao, rough, _ = g.node("ShaderNodeSeparateColor", tex("T_Pig_ORM.png")).outputs
    obj = g.node("ShaderNodeTexCoord").outputs["Object"]
    region = g.t.nodes.new("ShaderNodeTexNoise")
    g.put(g.node("ShaderNodeVectorMath", obj, (offset, offset, 0), operation="ADD").outputs[0], region.inputs["Vector"])
    region.inputs["Scale"].default_value = 2.6
    w = g.m("ADD", wash, g.mul(g.add(region.outputs[0], -0.5), 4.5 * patch))
    left = g.m("SUBTRACT", thr, w)
    # Two layers: a soft brown film that thins out gradually, and dark mud combed into the bristles.
    cover = g.step(left, -0.10, 0.16)
    depth = g.mul(cover, g.step(left, 0.0, 0.45, 0.35, 1.0))
    caked = g.step(left, 0.30, 0.75)
    film = g.mix(caked, g.mix(thick, (0.215, 0.118, 0.056), (0.130, 0.070, 0.033)), g.mix(thick, (0.300, 0.202, 0.102), (0.195, 0.124, 0.061)))
    streak = g.mul(clump, g.step(left, -0.12, 0.30))
    mud = g.mix(g.mul(streak, 0.78), film, (0.034, 0.021, 0.011))
    stain = g.mul(g.step(left, -0.60, 0.05), 0.65)
    stained = g.mix(stain, bc, g.mix(0.60, bc, (0.170, 0.080, 0.038)))
    colour = g.mix(g.mul(cover, g.step(depth, 0.0, 0.7, 0.45, 0.97)), stained, mud)
    colour = g.mix(g.m("SUBTRACT", 1.0, ao), colour, (0.12, 0.05, 0.035))
    g.put(colour, b.inputs["Base Color"])
    r = g.mul(rough, 1.0 - 0.42 * wet)
    g.put(g.add(g.mul(r, g.m("SUBTRACT", 1.0, cover)), g.mul(cover, 0.74 - 0.10 * wet, g.step(clump, 0, 1, 1.1, 0.85))), b.inputs["Roughness"])
    nm = g.node("ShaderNodeNormalMap")
    # The baked map is DirectX, Blender reads OpenGL.
    s = g.node("ShaderNodeSeparateColor", n).outputs
    g.put(g.node("ShaderNodeCombineColor", s[0], g.m("SUBTRACT", 1.0, s[1]), s[2]).outputs[0], nm.inputs["Color"])
    bump = g.node("ShaderNodeBump")
    bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = 0.6, 0.0013
    g.put(g.add(g.mul(depth, 0.8), g.mul(cover, clump, 0.6)), bump.inputs["Height"])
    g.put(nm.outputs[0], bump.inputs["Normal"])
    g.put(bump.outputs[0], b.inputs["Normal"])
    g.put(g.m("SUBTRACT", 0.30, g.mul(cover, 0.28)), b.inputs["Subsurface Weight"])
    b.inputs["Subsurface Radius"].default_value, b.inputs["Subsurface Scale"].default_value = (1.0, 0.36, 0.2), 0.006
    return m
