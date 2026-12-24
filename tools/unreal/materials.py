"""Build every material. Run with: python tools/unreal/ue.py script materials.py [name filter]

The surfaces are written as HLSL so they can be reviewed as text and match the Blender look scripts in tools/art.
"""
import json
import pathlib
import sys
import unreal

FILTER = sys.argv[1] if len(sys.argv) > 1 else ""
MEL, LIB = unreal.MaterialEditingLibrary, unreal.EditorAssetLibrary
TOOLS = unreal.AssetToolsHelpers.get_asset_tools()
ST, MP, OT = unreal.MaterialSamplerType, unreal.MaterialProperty, unreal.CustomMaterialOutputType
DIR = "/Game/Materials"
FAILED = []

# A rounded step, and noise lookups that hide the tiling.
COMMON = """
// The pattern of the coat wrapped round the trunk like a sleeve, and drawn down along the legs. The seam is under the belly.
#define WRAP(p) float2(p.y + 0.2 * p.x, atan2(p.x, p.z - 42.0) * 24.0 + (p.x > 0 ? 1.0 : -1.0) * max(26.0 - p.z, 0.0))
#define STEP(x, a, b) smoothstep(a, b, x)
#define RAMP(x, a, b, c, d) lerp(c, d, smoothstep(a, b, x))
"""


def tex(name):
    return "tex", name


def obj(name):
    t = LIB.load_asset(f"/Game/Textures/{name}")
    if not t:
        raise RuntimeError(f"missing texture {name}")
    kind = t.get_editor_property("compression_settings")
    c = unreal.TextureCompressionSettings
    s = {c.TC_NORMALMAP: ST.SAMPLERTYPE_NORMAL, c.TC_MASKS: ST.SAMPLERTYPE_MASKS}.get(kind)
    if s is None:
        s = ST.SAMPLERTYPE_COLOR if t.get_editor_property("srgb") else ST.SAMPLERTYPE_LINEAR_COLOR
    return t, s


def node(m, name, code, inputs, outputs, kind):
    """A custom HLSL node with its inputs wired up."""
    c = MEL.create_material_expression(m, unreal.MaterialExpressionCustom, -300, 0)
    c.set_editor_property("code", COMMON + code)
    c.set_editor_property("output_type", kind)
    ins = []
    for k in inputs:
        i = unreal.CustomInput()
        i.set_editor_property("input_name", k)
        ins.append(i)
    c.set_editor_property("inputs", ins)
    extra = []
    for k, (_, size) in outputs.items():
        o = unreal.CustomOutput()
        o.set_editor_property("output_name", k)
        o.set_editor_property("output_type", {1: OT.CMOT_FLOAT1, 2: OT.CMOT_FLOAT2, 3: OT.CMOT_FLOAT3}[size])
        extra.append(o)
    c.set_editor_property("additional_outputs", extra)
    for row, (k, v) in enumerate(inputs.items()):
        y = row * 150 - 600
        pin = ""
        if isinstance(v, tuple) and v[0] in ("tex", "texparam", "cube"):
            t, s = obj(v[1])
            e = MEL.create_material_expression(m, unreal.MaterialExpressionTextureObjectParameter, -900, y)
            e.set_editor_property("parameter_name", k)
            e.set_editor_property("texture", t)
            e.set_editor_property("sampler_type", s)
        elif isinstance(v, (int, float)):
            e = MEL.create_material_expression(m, unreal.MaterialExpressionScalarParameter, -900, y)
            e.set_editor_property("parameter_name", k)
            e.set_editor_property("default_value", v)
        elif isinstance(v, tuple):
            e = MEL.create_material_expression(m, unreal.MaterialExpressionVectorParameter, -900, y)
            e.set_editor_property("parameter_name", k)
            e.set_editor_property("default_value", unreal.LinearColor(*v))
            pin = "" if len(v) == 3 else "RGBA"
        else:
            cls, settings = v if isinstance(v, list) else (v, {})
            settings = dict(settings)
            pin = settings.pop("pin", "")
            e = MEL.create_material_expression(m, cls, -900, y)
            for a, b in settings.items():
                e.set_editor_property(a, b)
        if not MEL.connect_material_expressions(e, pin, c, k):
            FAILED.append(f"{name}: input {k}")
    return c


def build(name, code, inputs, outputs, first="BASE_COLOR", profile=None, shift=None, **props):
    """inputs: name -> ("tex", asset) | ("texparam", asset) | float | (r, g, b, a) | expression class with settings.
    outputs: extra shader outputs, name -> (material property, size). The code returns `first`."""
    if FILTER not in name:
        return None
    path = f"{DIR}/{name}"
    m = LIB.load_asset(path) if LIB.does_asset_exist(path) else TOOLS.create_asset(name, DIR, unreal.Material, unreal.MaterialFactoryNew())
    MEL.delete_all_material_expressions(m)
    for k, v in props.items():
        m.set_editor_property(k, v)
    if profile:
        m.set_editor_property("subsurface_profile", profile)
    c = node(m, name, code, inputs, outputs, OT.CMOT_FLOAT1 if first == "OPACITY" else OT.CMOT_FLOAT3)
    if shift:
        v = node(m, name, *shift, {}, OT.CMOT_FLOAT3)
        if not MEL.connect_material_property(v, "", MP.MP_WORLD_POSITION_OFFSET):
            FAILED.append(f"{name}: shift")
    if first and not MEL.connect_material_property(c, "", getattr(MP, "MP_" + first)):
        FAILED.append(f"{name}: output {first}")
    for k, (prop, _) in outputs.items():
        if not MEL.connect_material_property(c, k, getattr(MP, "MP_" + prop)):
            FAILED.append(f"{name}: output {k}")
    MEL.recompile_material(m)
    LIB.save_loaded_asset(m)
    print("MATERIAL", name)
    return m


UV0 = [unreal.MaterialExpressionTextureCoordinate, {"coordinate_index": 0}]
UV1 = [unreal.MaterialExpressionTextureCoordinate, {"coordinate_index": 1}]
WORLD = unreal.MaterialExpressionWorldPosition
NORMAL = unreal.MaterialExpressionVertexNormalWS
VCOLOR = unreal.MaterialExpressionVertexColor
TIME = unreal.MaterialExpressionTime
# Bounds of the pig that T_Pig_Pos was baked over, written by tools/art/make_fx.py.
LO, HI = (f"float3({', '.join(str(round(v, 3)) for v in b)})" for b in json.loads((pathlib.Path(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())) / "SourceArt/pig/bounds.json").read_text()))

# ---------------------------------------------------------------- pig
PIG = f"""
float3 bc = Texture2DSample(BC, BCSampler, UV).rgb;
float3 m = Texture2DSample(Mud, MudSampler, UV).rgb;
float3 orm = Texture2DSample(ORM, ORMSampler, UV).rgb;
float3 p = Texture2DSampleLevel(Pos, PosSampler, UV, 0).rgb;
p = lerp({LO}, {HI}, float3(p.x, 1 - p.y, p.z));
float4 w = Texture2DSampleLevel(Wash, WashSampler, UV, 0);
float2 q = WRAP(p);
float region = Texture2DSample(Noise, NoiseSampler, q * 0.0045 + Seed * float2(0.137, 0.291)).r;
float spots = Texture2DSample(Noise, NoiseSampler, q * 0.021 + Seed * float2(0.71, 0.13)).g;
// Specks a few millimeters to a centimeter wide, drawn out along the hair. Uniform from 0 to 1, so a share of them can be covered.
float3 comb = Texture2DSample(Coat, CoatSampler, q / 30 + Seed * 0.05).rgb;
float hair = m.g;
float dots = Texture2DSample(Noise, NoiseSampler, q * 0.052 + Seed * 0.31).b;
// The baked map lays mud along the real coat. Fine specks break up its edges, so it clears in pinpricks and not in islands.
float grain = saturate((m.r * 0.42 + comb.b * 0.58 - 0.5) * 1.35 + 0.5);
// The coat before washing. Where it is worn thin, skin shows between the specks. Legs and belly keep more, the face less.
float high = saturate(p.z / 60);
float worn = StartWash + (region - 0.5) * Patchiness * 2.9 + (spots - 0.5) * Patchiness * 0.5 + (high - 0.55) * 0.5 * Patchiness + 0.07;
float coat = STEP(grain - worn, -0.05, 0.13);
// Around the coat the skin stays stained: a tan film that thins out over a hand's width.
float tan_ = STEP(worn, 1.25, 0.25) * lerp(0.55, 1.1, grain);
// Water takes the loose mud at once and the specks caught at the roots of the hair last.
float need = 0.35 + 2.3 * grain * grain;
float gone = STEP(w.r, need * 0.85, need * 1.15);
float cover = coat * (1 - gone);
// Under and around the coat lies a thin film that skin shows through. It goes with the first water.
float thin = STEP(m.r * 0.6 + dots * 0.4 - worn, -0.62, 0.12) * (1 - STEP(w.r, 0.25, 1.9 + 1.2 * grain));
float left = saturate(1 - worn) * (1 - gone);
float layer = cover;
float hold = cover;
float wet = saturate(Wet + w.g * 0.5);
// Dried silt: khaki, paler on the high spots, darker where it is thick and wet.
float3 film = lerp(MudDark.rgb, MudTone.rgb, saturate(0.45 + 0.50 * (spots - 0.5) + 0.7 * (region - 0.5)));
film *= lerp(1.0, 0.80, saturate(w.g)) * lerp(0.86, 1.12, m.g);
float hairs = STEP(hair, 0.2, 0.8);
float3 mud = film * lerp(1.10, 0.42, STEP(hair, 0.45, 0.85)) * lerp(0.86, 1.08, comb.g);
// Pigs differ: some are pinker, some yellower.
float3 skin = bc * lerp(float3(1.0, 1.0, 1.0), Tint > 0 ? float3(1.03, 1.02, 0.86) : float3(1.0, 0.94, 1.02), abs(Tint)) * SkinTone.rgb;
// Clean pigs still carry brown on the legs and belly, old scratches and yellowish patches.
float low = RAMP(p.z, 2, 46, 0.85, 0.0);
float old = STEP(Texture2DSample(Noise, NoiseSampler, q * 0.016 + Seed * 0.37).g, 0.50, 0.95) * 0.22 * saturate(1.3 - w.r * 0.2);
float nick = STEP(Texture2DSample(Noise, NoiseSampler, float2(q.x * 0.16, q.y * 0.035) + Seed * 0.11).b, 0.88, 0.97) * 0.25;
// Brown water: a thin film with thicker threads, gone from where the jet itself has just been.
float silt = saturate(w.b * 2.0) * lerp(0.45, 1.0, STEP(spots * 0.6 + dots * 0.4, 0.25, 0.70));
// A little silt stays in the pores round the edge of a cleaned lane.
float rim = tan_ * (1 - STEP(w.r, 0.5, 2.4)) * 0.70;
float stain = saturate(max(low, old) * lerp(0.6, 1.2, dots) + nick + rim);
// Living skin: flushed and pale areas, tiny dark pores and flecks that never wash off.
float flush = Texture2DSample(Noise, NoiseSampler, q * 0.013 + Seed * 0.41).r * 0.6 + Texture2DSample(Noise, NoiseSampler, q * 0.05 + Seed * 0.17).g * 0.4;
skin *= lerp(float3(1.06, 1.07, 1.04), float3(0.97, 0.86, 0.85), STEP(flush, 0.30, 0.85));
float pore = Texture2DSample(Noise, NoiseSampler, q * 0.11).b;
skin *= lerp(0.84, 1.06, pore);
stain = saturate(stain + STEP(Texture2DSample(Noise, NoiseSampler, q * 0.036 + Seed * 0.77).b + (region - 0.5) * 0.12, 0.965, 1.01) * 0.75);
float3 stained = lerp(skin, lerp(skin, float3(0.235, 0.130, 0.066), 0.78), stain);
stained = lerp(stained, film * float3(0.72, 0.56, 0.40), silt * 0.85);
stained = lerp(stained, stained * 0.35 + film * 0.62, thin * 0.62);
float3 c = lerp(stained, mud, cover * 0.94);
c *= lerp(0.38, 1.0, STEP(p.z, 0, 50));
c = lerp(c, float3(0.12, 0.05, 0.035), 1 - orm.r);
float speck = grain;
// Mud stands up from the skin and dries in ridges along the bristles.
float2 e = float2(1.0 / 2048, 0);
float3 mx = Texture2DSample(Mud, MudSampler, UV + e.xy).rgb, my = Texture2DSample(Mud, MudSampler, UV + e.yx).rgb;
float2 slope = float2(mx.g - m.g, my.g - m.g) * lerp(0.30, 0.9, cover) + float2(mx.r - m.r, my.r - m.r) * cover * (1 - cover) * 4;
float2 n = (Texture2DSample(N, NSampler, UV).xy * 2 - 1) * NormalStrength;
// Beads and runs of water on wet skin.
float2 bead = float2(Texture2DSample(Noise, NoiseSampler, UV * 13).b, Texture2DSample(Noise, NoiseSampler, UV * 13 + 0.37).b) - 0.5;
n += (bead * 0.24 + float2(0, hair - 0.5) * 0.55 * (1 - cover)) * wet - slope + (pore - 0.5) * 0.10 * (1 - cover);
// Real hairs: x is a random shade, 0 on the skin, and y runs from root to tip. Muddy ones are dark and matted, washed ones pale.
float strand = STEP(Hair.x, 0.02, 0.08);
float3 muddy = lerp(film * 0.10, film * 1.1, pow(Hair.x, 4));
float3 washed = skin * lerp(0.45, 1.25, Hair.x) + float3(0.02, 0.018, 0.014) * Hair.y;
c = lerp(c, lerp(washed, muddy, STEP(hold, 0.15, 0.75)), strand);
n *= 1 - strand;
Normal = normalize(float3(n, 1));
float rs = 0.80 * orm.g * (1 - 0.52 * wet) * lerp(0.80, 1.35, hairs) * lerp(0.75, 1.25, spots);
float rm = lerp(0.78, 0.42, wet * wet) * RAMP(m.g, 0, 1, 1.1, 0.85);
Rough = lerp(rs, rm, cover);
Scatter = saturate((1 - cover) * SkinScatter);
Spec = lerp(0.48, 0.42, cover);
AO = orm.r;
return c;
"""

# Runs per vertex, so it is a separate node.
PIG_SHIFT = f"""
float3 p = Texture2DSampleLevel(Pos, PosSampler, UV, 0).rgb;
p = lerp({LO}, {HI}, float3(p.x, 1 - p.y, p.z));
// Loose flesh: belly, hams and jowls move most, the back, legs and feet hardly.
float loose = STEP(p.z, 14, 30) * (1 - STEP(p.z, 38, 62));
// The jet presses a dent into the skin, with ripples running out from it.
float far = length(p - DentAt.xyz);
float ripple = -0.9 * exp(-far * far / 40.0) + 0.38 * sin(far * 0.75 - Time * 34.0) * exp(-far / 9.0);
return Flesh.xyz * loose + VN * ripple * DentAt.w * STEP(p.z, 4, 14);
"""

# Sixteen strokes a draw. A0 to A15: rest-space place and radius. S0 to S15: mud taken off, wetness, brown water.
BRUSHES = "float4 A[16] = {" + ", ".join(f"A{i}" for i in range(16)) + "}, S[16] = {" + ", ".join(f"S{i}" for i in range(16)) + "};"
BRUSH_LOOP = BRUSHES + """
float3 sum = 0;
for (int i = 0; i < 16; i++)
{
    float x = length(p - A[i].xyz) / A[i].w * rag;
    float k = smoothstep(1.0, HARD, x);
    sum += float3(k, smoothstep(1.9, 0.3, x), smoothstep(1.2, 0.2, x)) * S[i].xyz;
}
return sum;
"""

PIG_BRUSH = f"""
float3 p = Texture2DSampleLevel(Pos, PosSampler, UV, 0).rgb;
p = lerp({LO}, {HI}, float3(p.x, 1 - p.y, p.z));
float2 q = WRAP(p);
float rag = lerp(0.80, 1.28, Texture2DSampleLevel(Noise, NoiseSampler, q * 0.055, 0).b * 0.6 + Texture2DSampleLevel(Noise, NoiseSampler, q * 0.03, 0).g * 0.4);
""" + BRUSH_LOOP.replace("HARD", "0.58")

FLOOR_BRUSH = """
float3 p = float3(UV.x * 600, (UV.y - 1) * 900, 0);
float rag = lerp(0.62, 1.5, Texture2DSampleLevel(Noise, NoiseSampler, p.xy * 0.022, 0).b * 0.6 + Texture2DSampleLevel(Noise, NoiseSampler, p.xy * 0.007, 0).g * 0.4);
""" + BRUSH_LOOP.replace("HARD", "0.45")

# ---------------------------------------------------------------- pen
FLOOR = """
float2 xy = World.xy * 0.01;
float3 con = Texture2DSample(BC, BCSampler, UV).rgb;
float3 arm = Texture2DSample(ARM, ARMSampler, UV).rgb;
float2 cn = Texture2DSample(N, NSampler, UV).xy * 2 - 1;
float3 mudc = Texture2DSample(MudBC, MudBCSampler, UV * 1.6).rgb;
float2 mudn = Texture2DSample(MudN, MudNSampler, UV * 1.6).xy * 2 - 1;
float broad = Texture2DSample(Noise, NoiseSampler, xy * 0.105).r;
float mid = Texture2DSample(Noise, NoiseSampler, xy * 0.31 + 0.3).g;
float fine = Texture2DSample(Noise, NoiseSampler, xy * 1.3 + 0.1).b;
float4 w = Texture2DSample(Wash, WashSampler, UVU);
// Sludge lies in drifts and banks up along the walls. Water strips it from the thin parts first.
float amount = broad * 0.60 + mid * 0.28 + fine * 0.12 + Bank * 0.7;
// Silt settles over the whole floor. Scoured concrete is nearly black, with pale grit in it.
float grit = Texture2DSample(Noise, NoiseSampler, xy * 2.6 + 0.7).b;
float left = amount - StartWash - STEP(w.r, 0.25 + 0.9 * grit, 0.65 + 0.9 * grit) * 1.4;
float cover = STEP(left + (grit - 0.5) * 0.09, -0.08, 0.16);
float thick = STEP(left, 0.10, 0.45);
float crust = saturate(Bank * 1.3) * STEP(mid, 0.25, 0.6) * saturate(1.3 - w.r);
float tone = dot(mudc, 0.33) / 0.12;
float3 wetcon = con * float3(0.060, 0.056, 0.053) * lerp(0.75, 1.3, mid);
float3 sludge = lerp(SludgeThin.rgb, SludgeThick.rgb, thick) * lerp(0.88, 1.12, saturate(tone * 0.5)) * lerp(0.94, 1.05, fine);
wetcon = lerp(wetcon, float3(0.16, 0.15, 0.135), STEP(Texture2DSample(Noise, NoiseSampler, xy * 3.7 + 0.2).b, 0.90, 0.985) * 0.8);
float3 c = lerp(wetcon, sludge, cover * lerp(0.72, 0.96, thick));
c = lerp(c, mudc * float3(0.62, 0.48, 0.30), crust);
// Water stands in the hollows and lies thin and broken elsewhere.
float pool = STEP(Texture2DSample(Noise, NoiseSampler, xy * 0.16 + 0.55).g, 0.40, 0.66);
float r = (arm.g * 0.05 + 0.02) * lerp(1.2, 0.55, pool) + cover * lerp(0.0, 0.03, thick);
Rough = saturate(r + crust * 0.35 + Dry);
float t = Time;
// Ripples a few centimeters long. The bias keeps them from blurring into a mirror further away.
float2 r1 = Texture2DSampleBias(Ripple, RippleSampler, (xy + 0.35 * float2(mid, broad)) * float2(0.29, 0.70) + float2(0.013, 0.021) * t, 0.0).xy * 2 - 1;
float2 r2 = Texture2DSampleBias(Ripple, RippleSampler, float2(xy.x * 0.94 + xy.y * 0.34, xy.y * 0.94 - xy.x * 0.34) * float2(0.52, 1.15) + float2(-0.031, 0.017) * t, 0.5).xy * 2 - 1;
float2 n = (r1 * 0.95 + r2 * 0.55) * float2(0.4, 1.3) * Ripples * lerp(0.45, 1.35, STEP(mid * 0.6 + broad * 0.4, 0.25, 0.75));
n += cn * lerp(0.22, 0.04, pool) * (1 - cover) + mudn * cover * lerp(0.03, 0.09, thick) + mudn * crust;
Normal = normalize(VN + float3(n.x, n.y, 0));
Spec = 0.5;
return c;
"""

WALL = """
float3 base = lerp(Texture2DSample(BC, BCSampler, UV * 0.83).rgb, Texture2DSample(BC2, BC2Sampler, UV * 1.37).rgb * float3(1.9, 1.8, 1.65), STEP(Texture2DSample(Noise, NoiseSampler, UV * 0.23).r, 0.40, 0.62));
float3 arm = Texture2DSample(ARM, ARMSampler, UV).rgb;
float z = World.z * 0.01;
float streak = Texture2DSample(Noise, NoiseSampler, float2(UV.x * 1.5, UV.y * 0.17)).g;
float blotch = Texture2DSample(Noise, NoiseSampler, UV * 0.55 + 0.4).r;
float spat = Texture2DSample(Noise, NoiseSampler, UV * 1.7 + 0.2).g;
float grime = STEP(streak * 0.5 + blotch * 0.55 - z * 0.42, -0.05, 0.62);
float3 c = lerp(base * WallDry.rgb, base * WallDark.rgb, grime);
c = lerp(c, float3(0.048, 0.038, 0.024), STEP(spat, 0.55, 0.95) * RAMP(z, 0.0, 0.75, 0.85, 0.0));
float cap = STEP(VN.z, 0.35, 0.8);
c = lerp(c, base * float3(1.05, 1.0, 0.92), cap);
Rough = saturate(arm.g - STEP(blotch, 0.35, 0.75) * RAMP(z, 0.1, 1.0, 0.42, 0.1));
Normal = normalize(float3((Texture2DSample(N, NSampler, UV).xy * 2 - 1) * 1.2, 1));
return c;
"""

DRY = """
Rough = Texture2DSample(ARM, ARMSampler, UV).g;
Normal = normalize(float3(Texture2DSample(N, NSampler, UV).xy * 2 - 1, 1));
return Texture2DSample(BC, BCSampler, UV).rgb * Tone.rgb;
"""

IRON = """
float a = Texture2DSample(Noise, NoiseSampler, UV * 0.9).g, b = Texture2DSample(Noise, NoiseSampler, UV * 3.1).b;
float rust = STEP(a, 0.25, 0.75);
Metal = saturate(0.8 - rust);
Rough = lerp(0.45, 0.85, rust);
return lerp(float3(0.045, 0.043, 0.042), lerp(float3(0.10, 0.035, 0.013), float3(0.21, 0.085, 0.032), b), rust);
"""

ROOF = """
float a = Texture2DSample(Noise, NoiseSampler, UV * float2(0.10, 0.35)).r;
Rough = 0.55;
Metal = 0.35;
return lerp(float3(0.16, 0.155, 0.15), float3(0.11, 0.05, 0.022), STEP(a, 0.55, 0.9));
"""

TARP = """
Rough = 0.45;
float3 c = lerp(float3(0.07, 0.15, 0.25), float3(0.13, 0.23, 0.35), Texture2DSample(Noise, NoiseSampler, UV * 0.4).r);
Glow = c * Light;
return c;
"""

HOSE = """
float dirt = STEP(Texture2DSample(Noise, NoiseSampler, UV * float2(1, 0.5)).g, 0.1, 1.1) * 0.55 + 0.25 * STEP(Texture2DSample(Noise, NoiseSampler, UV * 2.3).b, 0.3, 0.9);
float f = Texture2DSample(Noise, NoiseSampler, UV * 4).b;
Rough = lerp(RoughBase, 0.6, dirt) * lerp(0.8, 1.15, f);
Metal = MetalBase * (1 - dirt * 0.7);
return lerp(Clean.rgb, Dirty.rgb, dirt);
"""

# ---------------------------------------------------------------- water in the air
SPRAY = """
float2 a = Texture2DSampleBias(Sheet, SheetSampler, UV, -1.0).rg;
// Seen almost end on, a sprite falls back to a blurred copy of the sheet. This keeps its square outline from showing.
float2 rim = min(frac(UV * 4), 1 - frac(UV * 4));
a.x *= smoothstep(0.0, 0.16, min(rim.x + (Data.g > 0.5 && Data.g < 0.7 ? 0.05 : 0.0), rim.y));
float soft = saturate((Behind - Depth) / (Data.g < 0.1 || (Data.g > 0.5 && Data.g < 0.7) ? 1.5 : max(4.0, Data.b * 32.0)));
Opacity = saturate(a.x * Alpha) * soft;
float3 c = lerp(Water.rgb, Brown.rgb, Data.r) * lerp(0.72, 1.12, a.y);
Glow = c * Light;
return c;
"""

# ---------------------------------------------------------------- outside
SKY = """
float3 d = normalize(World - float3(300, -450, 100));
float s = sin(Turn), k = cos(Turn);
d = float3(d.x * k - d.y * s, d.x * s + d.y * k, d.z);
return min(TextureCubeSampleLevel(Sky, SkySampler, d, 0).rgb, 40) * Light;
"""

LEAF = """
float4 t = Texture2DSample(BC, BCSampler, UV);
Mask = t.a;
Rough = 0.55;
float v = frac(dot(World, float3(0.0013, 0.0017, 0.0007)));
float3 c = t.rgb * Tone.rgb * lerp(0.8, 1.25, v);
Through = c * float3(1.1, 1.2, 0.5);
Normal = normalize(float3(Texture2DSample(N, NSampler, UV).xy * 2 - 1, 1));
return c;
"""

GROUND = """
float2 xy = World.xy * 0.004;
float a = Texture2DSample(Noise, NoiseSampler, xy * 0.21).r;
float3 g = Texture2DSample(BC, BCSampler, xy).rgb, d = Texture2DSample(BC2, BC2Sampler, xy * 1.3).rgb * float3(2.6, 2.0, 1.5);
Rough = 0.9;
return lerp(g, d, STEP(a, 0.45, 0.75)) * Tone.rgb;
"""


def profile():
    path = f"{DIR}/SP_Pig"
    p = LIB.load_asset(path) if LIB.does_asset_exist(path) else TOOLS.create_asset("SP_Pig", DIR, unreal.SubsurfaceProfile, unreal.SubsurfaceProfileFactory())
    s = p.get_editor_property("settings")
    for k, v in dict(surface_albedo=unreal.LinearColor(0.72, 0.42, 0.34), mean_free_path_color=unreal.LinearColor(1.0, 0.42, 0.34), mean_free_path_distance=0.22,
                     world_unit_scale=1.0, enable_burley=True, roughness0=0.80, roughness1=1.25, lobe_mix=0.80).items():
        try:
            s.set_editor_property(k, v)
        except Exception as e:
            print("PROFILE skipped", k, e)
    p.set_editor_property("settings", s)
    LIB.save_loaded_asset(p)
    return p


def main():
    B, S, D = unreal.BlendMode, unreal.MaterialShadingModel, unreal.MaterialDomain
    noise, ripple = tex("T_Noise"), tex("T_Ripple_N")
    std = {"Rough": ("ROUGHNESS", 1), "Normal": ("NORMAL", 3)}
    build("M_Pig", PIG, dict(UV=UV0, Hair=UV1, BC=tex("T_Pig_BC"), Mud=tex("T_Pig_Mud"), ORM=tex("T_Pig_ORM"), N=tex("T_Pig_N"), Pos=tex("T_Pig_Pos"), Wash=("texparam", "T_Black"),
                             Coat=tex("T_Coat"), Noise=noise, StartWash=0.0, Patchiness=0.3, Seed=0.0, Tint=0.0, Wet=0.80, NormalStrength=2.2, SkinScatter=0.42,
                             MudTone=(0.140, 0.092, 0.045, 1.0), MudDark=(0.086, 0.056, 0.027, 1.0), SkinTone=(0.51, 0.405, 0.375, 1.0)),
          {**std, "Scatter": ("OPACITY", 1), "Spec": ("SPECULAR", 1), "AO": ("AMBIENT_OCCLUSION", 1)},
          profile=profile() if FILTER in "M_Pig" else None, shift=(PIG_SHIFT, dict(UV=UV0, Pos=tex("T_Pig_Pos"), VN=NORMAL, Time=TIME, Flesh=(0.0, 0.0, 0.0, 0.0), DentAt=(0.0, 0.0, -1000.0, 0.0))), shading_model=S.MSM_SUBSURFACE_PROFILE, used_with_skeletal_mesh=True)
    add = dict(shading_model=S.MSM_UNLIT, blend_mode=B.BLEND_ADDITIVE)
    strokes = {k: v for i in range(16) for k, v in ((f"A{i}", (0.0, 0.0, -10000.0, 1.0)), (f"S{i}", (0.0, 0.0, 0.0, 0.0)))}
    # Drawn ten times a second: skin dries in a few seconds and brown water drains away.
    build("M_WashFade", "return float3(1, 0.96, Drain);", dict(Drain=0.945), {}, "EMISSIVE_COLOR", shading_model=S.MSM_UNLIT, blend_mode=B.BLEND_MODULATE)
    build("M_PigBrush", PIG_BRUSH, dict(UV=UV0, Pos=tex("T_Pig_Pos"), Noise=noise, **strokes), {}, "EMISSIVE_COLOR", **add)
    build("M_FloorBrush", FLOOR_BRUSH, dict(UV=UV0, Noise=noise, **strokes), {}, "EMISSIVE_COLOR", **add)
    build("M_Floor", FLOOR, dict(UV=UV0, UVU=UV1, World=WORLD, VN=NORMAL, Time=TIME, Bank=[unreal.MaterialExpressionVertexColor, {"pin": "R"}],
                                 BC=tex("T_brushed_concrete_Diffuse"), ARM=tex("T_brushed_concrete_arm"), N=tex("T_brushed_concrete_nor_gl"),
                                 MudBC=tex("T_brown_mud_03_Diffuse"), MudN=tex("T_brown_mud_03_nor_gl"), Noise=noise, Ripple=ripple, Wash=("texparam", "T_Black"),
                                 StartWash=0.38, Ripples=0.45, Dry=0.0, SludgeThin=(0.026, 0.0215, 0.0155, 1.0), SludgeThick=(0.056, 0.045, 0.030, 1.0)),
          {**std, "Spec": ("SPECULAR", 1)}, tangent_space_normal=False, used_with_nanite=True)
    solid = dict(used_with_nanite=True)
    build("M_Wall", WALL, dict(UV=UV0, World=WORLD, VN=NORMAL, BC=tex("T_dirty_concrete_Diffuse"), BC2=tex("T_brushed_concrete_Diffuse"), ARM=tex("T_dirty_concrete_arm"),
                               N=tex("T_dirty_concrete_nor_gl"), Noise=noise, WallDry=(0.088, 0.068, 0.049, 1.0), WallDark=(0.042, 0.033, 0.024, 1.0)), std, **solid)
    build("M_Column", DRY, dict(UV=UV0, BC=tex("T_concrete_wall_007_Diffuse"), ARM=tex("T_concrete_wall_007_arm"), N=tex("T_concrete_wall_007_nor_gl"),
                                Tone=(0.42, 0.37, 0.31, 1.0)), std, **solid)
    mr = {"Rough": ("ROUGHNESS", 1), "Metal": ("METALLIC", 1)}
    build("M_Iron", IRON, dict(UV=UV0, Noise=noise), mr, **solid)
    build("M_Roof", ROOF, dict(UV=UV0, Noise=noise), mr, two_sided=True, **solid)
    build("M_Tarp", TARP, dict(UV=UV0, Noise=noise, Light=1.0), {"Rough": ("ROUGHNESS", 1), "Glow": ("EMISSIVE_COLOR", 3)}, two_sided=True, **solid)
    for name, clean, dirty, rough, metal in (("M_HosePVC", (0.50, 0.41, 0.30), (0.20, 0.14, 0.08), 0.38, 0.0), ("M_PipeGrey", (0.20, 0.23, 0.26), (0.09, 0.08, 0.07), 0.34, 0.0),
                                             ("M_ClampSteel", (0.55, 0.55, 0.54), (0.22, 0.13, 0.08), 0.32, 0.95)):
        build(name, HOSE, dict(UV=UV0, Noise=noise, Clean=(*clean, 1.0), Dirty=(*dirty, 1.0), RoughBase=rough, MetalBase=metal), mr, **solid)
    build("M_Spray", SPRAY, dict(UV=UV0, Data=VCOLOR, Alpha=[unreal.MaterialExpressionVertexColor, {"pin": "A"}], Sheet=tex("T_Spray"), Depth=unreal.MaterialExpressionPixelDepth, Behind=unreal.MaterialExpressionSceneDepth,
                                 Water=(0.70, 0.76, 0.80, 1.0), Brown=(0.34, 0.24, 0.13, 1.0), Light=0.0),
          {"Opacity": ("OPACITY", 1), "Glow": ("EMISSIVE_COLOR", 3)}, blend_mode=B.BLEND_TRANSLUCENT, two_sided=True,
          translucency_lighting_mode=unreal.TranslucencyLightingMode.TLM_VOLUMETRIC_NON_DIRECTIONAL)
    build("M_Sky", SKY, dict(World=WORLD, Sky=("cube", "HDR_green_sanctuary"), Turn=0.0, Light=1.0), {}, "EMISSIVE_COLOR", shading_model=S.MSM_UNLIT, two_sided=True)
    for plant in ("shrub_02", "fern_02", "grass_bermuda_01", "weed_plant_02"):
        build(f"M_{plant}", LEAF, dict(UV=UV0, World=WORLD, BC=tex(f"T_{plant}_BC"), N=tex(f"T_{plant}_N"), Tone=(1.05, 1.35, 0.75, 1.0)),
              {**std, "Mask": ("OPACITY_MASK", 1), "Through": ("SUBSURFACE_COLOR", 3)}, blend_mode=B.BLEND_MASKED, shading_model=S.MSM_TWO_SIDED_FOLIAGE, two_sided=True,
              used_with_instanced_static_meshes=True, **solid)
    build("M_Ground", GROUND, dict(World=WORLD, Noise=noise, BC=tex("T_grass_ground_Diffuse"), BC2=tex("T_brown_mud_03_Diffuse"), Tone=(0.95, 0.76, 0.56, 1.0)), {"Rough": ("ROUGHNESS", 1)}, **solid)
    print("FAILED", FAILED)


main()
