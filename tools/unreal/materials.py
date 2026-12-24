"""Build every material. Run with: python tools/unreal/ue.py script materials.py [name filter]

The surfaces are written as HLSL so they can be reviewed as text and match the Blender look scripts in tools/art.
"""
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


def build(name, code, inputs, outputs, first="BASE_COLOR", profile=None, **props):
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
    c = MEL.create_material_expression(m, unreal.MaterialExpressionCustom, -300, 0)
    c.set_editor_property("code", COMMON + code)
    c.set_editor_property("output_type", OT.CMOT_FLOAT1 if first == "OPACITY" else OT.CMOT_FLOAT3)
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
LO, HI = "float3(-19.906, -55.978, 0)", "float3(19.906, 83.461, 71.409)"

# ---------------------------------------------------------------- pig
PIG = f"""
float3 bc = Texture2DSample(BC, BCSampler, UV).rgb;
float3 m = Texture2DSample(Mud, MudSampler, UV).rgb;
float3 orm = Texture2DSample(ORM, ORMSampler, UV).rgb;
float3 p = Texture2DSampleLevel(Pos, PosSampler, UV, 0).rgb;
p = lerp({LO}, {HI}, float3(p.x, 1 - p.y, p.z));
float4 w = Texture2DSampleLevel(Wash, WashSampler, UV, 0);
float2 q = float2(p.y + p.x * 0.6, p.z * 1.2 + p.x);
float region = Texture2DSample(Noise, NoiseSampler, q * 0.0045 + Seed * float2(0.137, 0.291)).r;
float spots = Texture2DSample(Noise, NoiseSampler, q * 0.021 + Seed * float2(0.71, 0.13)).g;
// Pigs lie on their bellies and sides: legs and belly keep more mud, the face less.
float high = saturate(p.z / 60);
float wash = StartWash + (region - 0.5) * Patchiness * 2.0 + (spots - 0.5) * Patchiness * 0.7 + (high - 0.55) * 0.35 * Patchiness + w.r;
// Mud breaks up between the bristles into fine specks before it is gone.
float speck = Texture2DSample(Noise, NoiseSampler, q * 0.24).b * 0.4 + Texture2DSample(Noise, NoiseSampler, q * 0.62 + 0.3).b * 0.5;
float left = m.r - wash + (m.g - 0.4) * 0.30;
// A thin film first stains the skin, then holds between the bristles, then hides it.
float layer = STEP(left, -0.85, 0.50);
// Wet hair lies along the body in strands and clumps, with mud caught between them.
float hair = Texture2DSample(Noise, NoiseSampler, float2(q.x * 0.050, q.y * 0.40) + Seed * 0.05).b * 0.55 + Texture2DSample(Noise, NoiseSampler, float2(q.x * 0.085 + 0.4, q.y * 0.83)).b * 0.45;
speck = lerp(speck, hair, 0.55);
float hold = saturate(layer * 1.75 - lerp(0.10, 0.95, speck) * (1.15 - layer) - 0.10 + (m.g - 0.35) * 0.55 * layer);
float cover = STEP(hold, 0.12, 0.85);
float depth = cover * RAMP(left, 0.0, 0.45, 0.35, 1.0);
float caked = STEP(left, 0.30, 0.75);
float wet = saturate(Wet + w.g);
float3 film = lerp(lerp(float3(0.215, 0.118, 0.056), float3(0.130, 0.070, 0.033), m.b), lerp(float3(0.300, 0.202, 0.102), float3(0.195, 0.124, 0.061), m.b), caked);
film *= lerp(1.0, 0.72, wet) * MudTone.rgb;
float hairs = STEP(hair, 0.28, 0.72);
float streak = m.g * STEP(left, -0.12, 0.30);
float3 mud = lerp(film * lerp(0.42, 1.6, hairs), float3(0.026, 0.019, 0.013), saturate(streak * lerp(1.3, 0.35, hairs)));
// Pigs differ: some are pinker, some yellower.
float3 skin = bc * lerp(float3(1.0, 1.0, 1.0), Tint > 0 ? float3(1.04, 1.02, 0.80) : float3(1.0, 0.92, 1.02), abs(Tint)) * SkinTone.rgb;
// Clean pigs still carry brown on the legs and belly, old scratches and yellowish patches.
float low = RAMP(p.z, 8, 34, 0.75, 0.0);
float worn = STEP(Texture2DSample(Noise, NoiseSampler, q * 0.016 + Seed * 0.37).g, 0.50, 0.92) * 0.45;
float nick = STEP(Texture2DSample(Noise, NoiseSampler, float2(q.x * 0.16, q.y * 0.035) + Seed * 0.11).b, 0.86, 0.97) * 0.35;
float stain = max(STEP(left, -0.95, 0.10) * 0.60, max(low, worn) * lerp(0.55, 1.25, speck)) + nick;
float drip = saturate(w.b * 2.6 - w.r * 0.7) * saturate(2.4 - wash) * 1.2;
float3 stained = lerp(skin, lerp(skin, float3(0.175, 0.098, 0.052), 0.68), saturate(stain + drip * 0.8));
stained *= lerp(float3(1, 1, 1), float3(0.62, 0.52, 0.40), saturate(layer * 1.5));
float3 c = lerp(stained, mud, cover * lerp(0.72, 0.97, layer));
c *= lerp(0.62, 1.0, STEP(p.z, 6, 42)) * lerp(float3(1.10, 0.93, 0.95), float3(0.95, 1.05, 0.97), STEP(Texture2DSample(Noise, NoiseSampler, q * 0.010 + Seed * 0.23).r, 0.25, 0.75));
c = lerp(c, float3(0.12, 0.05, 0.035), 1 - orm.r);
// Mud stands up from the skin and dries in ridges along the bristles.
float2 e = float2(1.0 / 2048, 0);
float3 mx = Texture2DSample(Mud, MudSampler, UV + e.xy).rgb, my = Texture2DSample(Mud, MudSampler, UV + e.yx).rgb;
float2 slope = float2(mx.g - m.g, my.g - m.g) * lerp(0.30, 0.9, cover) + float2(mx.r - m.r, my.r - m.r) * cover * (1 - cover) * 4;
float2 n = (Texture2DSample(N, NSampler, UV).xy * 2 - 1) * NormalStrength;
// Beads and runs of water on wet skin.
float2 bead = float2(Texture2DSample(Noise, NoiseSampler, UV * 13).b, Texture2DSample(Noise, NoiseSampler, UV * 13 + 0.37).b) - 0.5;
n += bead * 0.22 * wet - slope;
// Real hairs: x is a random shade, 0 on the skin, and y runs from root to tip. Muddy ones are dark and matted, washed ones pale.
float strand = STEP(Hair.x, 0.02, 0.08);
float3 muddy = lerp(float3(0.020, 0.015, 0.010), film * 1.5, Hair.x * Hair.x * Hair.x);
float3 washed = skin * lerp(0.62, 1.12, Hair.x) + float3(0.05, 0.045, 0.035) * Hair.y;
c = lerp(c, lerp(washed, muddy, STEP(hold, 0.05, 0.55)), strand);
n *= 1 - strand;
Normal = normalize(float3(n, 1));
float rs = orm.g * (1 - 0.64 * wet) * lerp(0.8, 1.3, hairs) * lerp(0.82, 1.15, spots);
float rm = (0.80 - 0.26 * wet) * RAMP(m.g, 0, 1, 1.1, 0.85);
Rough = lerp(rs, rm, cover);
Scatter = saturate((1 - cover) * SkinScatter);
Spec = lerp(0.5, 0.35, cover);
AO = orm.r;
return c;
"""

BRUSH_TAIL = """
float r = Brush.w;
float3 d = p - Brush.xyz;
float n1 = Texture2DSampleLevel(Noise, NoiseSampler, q * 0.030, 0).g;
float n2 = Texture2DSampleLevel(Noise, NoiseSampler, q * 0.011, 0).r;
float dist = length(d) / r * lerp(0.72, 1.34, n1);
float core = saturate(1 - dist * dist);
core *= core;
"""

PIG_BRUSH = f"""
float3 p = Texture2DSampleLevel(Pos, PosSampler, UV, 0).rgb;
p = lerp({LO}, {HI}, float3(p.x, 1 - p.y, p.z));
float2 q = float2(p.y + p.x * 0.6, p.z + p.x);
{BRUSH_TAIL}
// Water runs down from the hit in a few streams and takes some mud with it.
float fall = saturate(-d.z / r) * exp(d.z / (r * 2.6));
float lane = Texture2DSampleLevel(Noise, NoiseSampler, float2((p.y + p.x) * 0.034, p.z * 0.0035), 0).g;
float side = saturate(1 - length(d.xy) / (r * 1.5));
float run = fall * side * STEP(lane, 0.42, 0.78);
return float3(core + run * 0.32, saturate(1.5 - length(d) / (r * 1.8)) * 2.0 + run * 2.0, run * 1.1 + core * 0.15) * Strength;
"""

FLOOR_BRUSH = f"""
float3 p = float3(UV.x * 600, (UV.y - 1) * 900, 0);
float2 q = p.xy * 0.35;
{BRUSH_TAIL}
return float3(core, saturate(1.4 - length(d) / (r * 1.7)), 0) * Strength;
"""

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
float left = amount - StartWash - w.r * 0.75;
float cover = STEP(left, -0.05, 0.17);
float thick = STEP(left, 0.10, 0.45);
float crust = saturate(Bank * 1.3) * STEP(mid, 0.25, 0.6) * saturate(1.3 - w.r);
float tone = dot(mudc, 0.33) / 0.12;
float3 wetcon = con * float3(0.060, 0.056, 0.053) * lerp(0.75, 1.3, mid);
float3 sludge = lerp(SludgeThin.rgb, SludgeThick.rgb, thick) * lerp(0.7, 1.35, saturate(tone * 0.5)) * lerp(0.8, 1.15, fine);
float3 c = lerp(wetcon, sludge, cover * lerp(0.55, 0.92, thick));
c = lerp(c, mudc * float3(0.62, 0.48, 0.30), crust);
// Water stands in the hollows and lies thin and broken elsewhere.
float pool = STEP(Texture2DSample(Noise, NoiseSampler, xy * 0.16 + 0.55).g, 0.40, 0.66);
float r = (arm.g * 0.07 + 0.03) * lerp(1.25, 0.55, pool) + cover * lerp(0.0, 0.05, thick);
Rough = saturate(r + crust * 0.35 + Dry);
float t = Time;
// Ripples a few centimeters long. The bias keeps them from blurring into a mirror further away.
float2 r1 = Texture2DSampleBias(Ripple, RippleSampler, xy * float2(0.13, 0.42) + float2(0.013, 0.021) * t, 0.0).xy * 2 - 1;
float2 r2 = Texture2DSampleBias(Ripple, RippleSampler, xy * float2(0.27, 0.90) + float2(-0.031, 0.017) * t, 0.5).xy * 2 - 1;
float2 r3 = Texture2DSample(Ripple, RippleSampler, xy * 0.33 + float2(0.009, -0.011) * t).xy * 2 - 1;
float2 n = (r1 * 0.95 + r2 * 0.60 + r3 * 0.10) * float2(0.4, 1.3) * Ripples * lerp(1.0, 0.75, pool);
n += cn * lerp(0.30, 0.05, pool) * (1 - cover) + mudn * cover * lerp(0.08, 0.28, thick) + mudn * crust;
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
float2 a = Texture2DSample(Sheet, SheetSampler, UV).rg;
float soft = saturate((Behind - Depth) / (Data.g < 0.1 ? 1.5 : max(4.0, Data.b * 32.0)));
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
                             Noise=noise, StartWash=0.0, Patchiness=0.3, Seed=0.0, Tint=0.0, Wet=0.8, NormalStrength=2.3, SkinScatter=0.9,
                             MudTone=(0.74, 0.74, 0.70, 1.0), SkinTone=(0.60, 0.70, 0.76, 1.0)),
          {**std, "Scatter": ("OPACITY", 1), "Spec": ("SPECULAR", 1), "AO": ("AMBIENT_OCCLUSION", 1)},
          profile=profile() if FILTER in "M_Pig" else None, shading_model=S.MSM_SUBSURFACE_PROFILE, used_with_skeletal_mesh=True)
    add = dict(shading_model=S.MSM_UNLIT, blend_mode=B.BLEND_ADDITIVE)
    build("M_PigBrush", PIG_BRUSH, dict(UV=UV0, Pos=tex("T_Pig_Pos"), Noise=noise, Brush=(0.0, 0.0, 0.0, 1.0), Strength=0.0), {}, "EMISSIVE_COLOR", **add)
    build("M_FloorBrush", FLOOR_BRUSH, dict(UV=UV0, Noise=noise, Brush=(0.0, 0.0, 0.0, 1.0), Strength=0.0), {}, "EMISSIVE_COLOR", **add)
    build("M_Floor", FLOOR, dict(UV=UV0, UVU=UV1, World=WORLD, VN=NORMAL, Time=TIME, Bank=[unreal.MaterialExpressionVertexColor, {"pin": "R"}],
                                 BC=tex("T_brushed_concrete_Diffuse"), ARM=tex("T_brushed_concrete_arm"), N=tex("T_brushed_concrete_nor_gl"),
                                 MudBC=tex("T_brown_mud_03_Diffuse"), MudN=tex("T_brown_mud_03_nor_gl"), Noise=noise, Ripple=ripple, Wash=("texparam", "T_Black"),
                                 StartWash=0.62, Ripples=0.40, Dry=0.0, SludgeThin=(0.027, 0.0245, 0.020, 1.0), SludgeThick=(0.050, 0.043, 0.032, 1.0)),
          {**std, "Spec": ("SPECULAR", 1)}, tangent_space_normal=False, used_with_nanite=True)
    solid = dict(used_with_nanite=True)
    build("M_Wall", WALL, dict(UV=UV0, World=WORLD, VN=NORMAL, BC=tex("T_dirty_concrete_Diffuse"), BC2=tex("T_brushed_concrete_Diffuse"), ARM=tex("T_dirty_concrete_arm"),
                               N=tex("T_dirty_concrete_nor_gl"), Noise=noise, WallDry=(0.088, 0.068, 0.049, 1.0), WallDark=(0.042, 0.033, 0.024, 1.0)), std, **solid)
    build("M_Column", DRY, dict(UV=UV0, BC=tex("T_concrete_wall_007_Diffuse"), ARM=tex("T_concrete_wall_007_arm"), N=tex("T_concrete_wall_007_nor_gl"),
                                Tone=(0.72, 0.68, 0.62, 1.0)), std, **solid)
    mr = {"Rough": ("ROUGHNESS", 1), "Metal": ("METALLIC", 1)}
    build("M_Iron", IRON, dict(UV=UV0, Noise=noise), mr, **solid)
    build("M_Roof", ROOF, dict(UV=UV0, Noise=noise), mr, two_sided=True, **solid)
    build("M_Tarp", TARP, dict(UV=UV0, Noise=noise, Light=1.0), {"Rough": ("ROUGHNESS", 1), "Glow": ("EMISSIVE_COLOR", 3)}, two_sided=True, **solid)
    for name, clean, dirty, rough, metal in (("M_HosePVC", (0.50, 0.41, 0.30), (0.20, 0.14, 0.08), 0.38, 0.0), ("M_PipeGrey", (0.20, 0.23, 0.26), (0.09, 0.08, 0.07), 0.34, 0.0),
                                             ("M_ClampSteel", (0.55, 0.55, 0.54), (0.22, 0.13, 0.08), 0.32, 0.95)):
        build(name, HOSE, dict(UV=UV0, Noise=noise, Clean=(*clean, 1.0), Dirty=(*dirty, 1.0), RoughBase=rough, MetalBase=metal), mr, **solid)
    build("M_Spray", SPRAY, dict(UV=UV0, Data=VCOLOR, Alpha=[unreal.MaterialExpressionVertexColor, {"pin": "A"}], Sheet=tex("T_Spray"), Depth=unreal.MaterialExpressionPixelDepth, Behind=unreal.MaterialExpressionSceneDepth,
                                 Water=(0.74, 0.77, 0.80, 1.0), Brown=(0.42, 0.33, 0.20, 1.0), Light=0.0),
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
