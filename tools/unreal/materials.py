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
    if not LIB.save_loaded_asset(m, False):
        FAILED.append(f"{name}: not saved")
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
// Pores, hairs and creases are faint in the paint and the phone picture flattens them further, so they are pushed apart from their surroundings.
float3 around = Texture2DSampleBias(BC, BCSampler, UV, View.MaterialTextureMipBias + 2.5).rgb;
bc *= clamp(pow(max(dot(bc, 0.333), 0.01) / max(dot(around, 0.333), 0.01), Detail - 1), 0.6, 1.5);
float3 m = Texture2DSample(Mud, MudSampler, UV).rgb;
float3 orm = Texture2DSample(ORM, ORMSampler, UV).rgb;
float3 p = Texture2DSampleLevel(Pos, PosSampler, UV, 0).rgb;
p = lerp({LO}, {HI}, float3(p.x, 1 - p.y, p.z));
float4 w = Texture2DSampleLevel(Wash, WashSampler, UV, 0);
float2 q = WRAP(p);
float region = Texture2DSample(Noise, NoiseSampler, q * 0.0032 + Seed * float2(0.137, 0.291)).r;
float spots = Texture2DSample(Noise, NoiseSampler, q * 0.021 + Seed * float2(0.71, 0.13)).g;
// Specks a few millimeters to a centimeter wide, drawn out along the hair. Uniform from 0 to 1, so a share of them can be covered.
float3 comb = Texture2DSample(Coat, CoatSampler, q / 30 + Seed * 0.05).rgb;
float hair = m.g;
float strand = STEP(Hair.x, 0.02, 0.08);
// The matted coat, drawn along the lie of the hair by bake_coat.py. R: height, G: how open a spot lies, B: order of letting go, A: how much mud the body part carries.
// The clumps stand 2.4 mm high, so looking at a slant the near ones slide over the gaps behind them.
float bias = View.MaterialTextureMipBias;
float3 eye = TransformWorldVectorToTangent(Parameters.TangentToWorld, Parameters.CameraVector);
float2 lean = -eye.xy / max(eye.z, 0.38) * 0.24 * 0.0062 * Depth * (1 - strand);
float2 at = UV + lean * (1 - Texture2DSampleBias(Pelt, PeltSampler, UV + lean * 0.4, bias).r);
float4 pelt = Texture2DSampleBias(Pelt, PeltSampler, at, bias);
float2 tuft = Texture2DSampleBias(PeltN, PeltNSampler, at, bias).xy * 2 - 1;
float gap = 1 - STEP(pelt.g, 0.04, 0.30);
float dots = Texture2DSample(Noise, NoiseSampler, q * 0.052 + Seed * 0.31).b;
// The baked map lays mud along the real coat. Fine specks break up its edges, so it clears in pinpricks and not in islands.
float grain = saturate((comb.b * 0.24 + pelt.b * 0.76 - 0.5) * 1.7 + 0.5);
// The coat before washing: thick on back and rump, thin on the face and where hips and shoulders rub, next to none on ears and snout.
float high = saturate(p.z / 60);
float worn = StartWash + (region - 0.5) * Patchiness * lerp(0.9, 3.2, saturate(StartWash * 4)) + (spots - 0.5) * Patchiness * 0.5 + (high - 0.55) * 0.5 * Patchiness - 0.15 - 0.30 * StartWash * STEP(p.z, 34, 16) + 1.05 * pow(1 - pelt.a, 1.3);
// Pigs keep their eyes, the snout disc and the rims of the nostrils bare: these read as a face even on a caked pig.
float3 side = float3(abs(p.x), p.y, p.z);
float eyeat = 1 - STEP(length(side - float3(4.35, 66.9, 48.1)) + (grain - 0.5) * 1.6, 1.0, 2.6);
float snout = STEP(p.y - 0.45 * p.z + (grain - 0.5) * 3.0, 66.4, 69.9) * STEP(p.z, 26, 31);
float bare = max(eyeat, snout * 0.6);
worn += 0.8 * bare;
float coat = STEP(grain - worn, -0.04, 0.10);
// Around the coat the skin stays stained: a tan film that thins out over a hand's width.
float tan_ = STEP(worn, 1.25, 0.25) * lerp(0.55, 1.1, grain);
// Water takes the loose mud at once and the specks caught at the roots of the hair last.
float need = Need + GrainNeed * grain * grain + Clumps * STEP(spots, 0.80, 0.92);
// Here and there the coat is baked on: it holds out in islands along the bristles.
need *= 1 + Baked * STEP(Texture2DSample(Noise, NoiseSampler, float2(q.x * 0.022, q.y * 0.034) + Seed * 0.29).r * 0.30 + grain * 0.70, 0.55, 0.85);
// Neighboring clumps let go one after another, so the edge of a washed lane is torn along the hair.
need *= 1 + Torn * STEP(spots * 0.5 + grain * 0.5, 0.45, 0.80);
float gone = STEP(w.r, need * 0.85, need * 1.15);
float cover = coat * (1 - gone);
// Down in the gaps skin shows as pink specks, more of them where the coat is thin.
cover *= 1 - 0.85 * gap * STEP(spots * 0.45 + dots * 0.35 + worn * 0.9, 0.34, 0.66);
// Under and around the coat lies a thin film that skin shows through. It goes with the first water.
float thin = STEP(pelt.b * 0.6 + dots * 0.4 - worn, -0.62, 0.12) * (1 - STEP(w.r, 0.25, 1.9 + 1.2 * grain)) + 0.35 * STEP(p.z, 55, 10);
float left = saturate(1 - worn) * (1 - gone);
float layer = cover;
float hold = cover;
float wet = saturate(Wet + w.g * 0.5);
float flush = Texture2DSample(Noise, NoiseSampler, q * 0.013 + Seed * 0.41).r * 0.6 + Texture2DSample(Noise, NoiseSampler, q * 0.05 + Seed * 0.17).g * 0.4;
// Four muds: olive khaki, grey silt, ochre and dark umber. Every pig has lain in its own mix, and it drifts over the body.
float kind = frac(Seed * 0.618) + (region - 0.5) * 0.7 + (spots - 0.5) * 0.25;
float3 film = lerp(MudOchre.rgb, MudOlive.rgb, STEP(kind, 0.15, 0.62));
film = lerp(film, MudGrey.rgb, STEP(kind, 0.72, 1.10));
film *= lerp(0.84, 1.14, saturate(0.5 + 0.7 * (flush - 0.5)));
// Some pigs have dried off, some are fresh from the wallow. Low on the body it stays wet longest. Wet mud is darker and richer in color.
float damp = saturate(lerp(0.05, 0.75, frac(Seed * 0.377 + 0.2)) + (region - 0.5) * 0.9 + 0.35 * STEP(p.z, 40, 12));
damp = saturate(damp + w.g * 1.2 + w.b);
film *= lerp(float3(1.12, 1.12, 1.12), float3(0.62, 0.56, 0.48), damp);
float hairs = STEP(hair, 0.2, 0.8);
// Clump tops are pale and dusty, their flanks darker, and the gaps hold wet umber.
float3 mud = lerp(MudUmber.rgb * lerp(0.70, 0.55, damp), film, STEP(pelt.g, 0.0, 0.44)) * lerp(0.55, 1.62, pelt.g * pelt.g * 0.4 + pelt.g * 0.6) * lerp(0.84, 1.14, frac(pelt.b * 7.3)) * lerp(0.9, 1.08, comb.g);
// Pigs differ: some are pinker, some yellower.
float3 skin = bc * lerp(float3(1.0, 1.0, 1.0), Tint > 0 ? float3(1.03, 1.02, 0.86) : float3(1.0, 0.94, 1.02), abs(Tint)) * SkinTone.rgb;
// Clean pigs still carry brown on the legs and belly, old scratches and yellowish patches.
float low = RAMP(p.z, 2, 46, 0.30, 0.0);
float old = STEP(Texture2DSample(Noise, NoiseSampler, q * 0.016 + Seed * 0.37).g, 0.40, 0.90) * lerp(0.05, 0.20, grain) * saturate(1.3 - w.r * 0.2);
float nick = STEP(Texture2DSample(Noise, NoiseSampler, float2(q.x * 0.16, q.y * 0.035) + Seed * 0.11).b, 0.88, 0.97) * 0.25;
// Brown water: a thin film with thicker threads, gone from where the jet itself has just been.
float thread = Texture2DSample(Noise, NoiseSampler, float2(q.x * 0.21, q.y * 0.020) + Seed * 0.23).b;
float silt = (1 - exp(-1.6 * w.b)) * lerp(0.10, 1.0, STEP(thread * 0.5 + grain * 0.5, 0.25, 0.80));
// A little silt stays in the pores round the edge of a cleaned lane.
float rim = tan_ * (1 - STEP(w.r, 0.5, 2.4)) * 0.70;
float stain = saturate(max(low, old) * lerp(0.6, 1.2, dots) + nick + rim) * (1 - 0.8 * bare);
// Living skin: flushed and pale areas, tiny dark pores and flecks that never wash off.
skin *= lerp(float3(1.02, 1.04, 1.02), float3(0.99, 0.95, 0.95), STEP(flush, 0.30, 0.85));
float pore = Texture2DSample(Noise, NoiseSampler, q * 0.11).b;
// Wet hair lies combed over the skin in fine dark strokes, denser on the back than on the flank.
float strokes = lerp(pelt.g, comb.g, 0.35);
skin *= lerp(0.92, 1.03, pore) * lerp(lerp(0.90, 0.78, high), 1.06, STEP(strokes, 0.10, 0.75));
stain = saturate(stain + STEP(Texture2DSample(Noise, NoiseSampler, q * 0.036 + Seed * 0.77).b + (region - 0.5) * 0.12, 0.965, 1.01) * 0.75);
float3 stained = lerp(skin, lerp(skin, float3(0.235, 0.130, 0.066), 0.78), stain);
stained = lerp(stained, MudOchre.rgb * float3(0.56, 0.42, 0.29), silt * 0.85);
stained = lerp(stained, stained * 0.40 + film * 0.50, saturate(thin) * 0.86);
float3 c = lerp(stained, mud, cover * 0.94);
// Washed shins keep a brown film, thickest at the foot, so they are not the same wax colour all the way down.
c *= lerp(float3(1.0, 1.0, 1.0), float3(0.80, 0.66, 0.58), 0.35 * STEP(p.z, 24, 6) * STEP(spots * 0.4 + dots * 0.6, 0.30, 0.70) * (1 - cover) * (1 - strand));
// Ears are never spotless: grime sits on them in patches and dulls the pink.
float ears = STEP(abs(p.x), 8.0, 11.0) * STEP(p.y, 52, 58) * STEP(p.z, 44, 49);
c = lerp(c, c * float3(0.66, 0.55, 0.47), ears * 0.35 * (0.18 + 0.62 * STEP(spots * 0.45 + dots * 0.55, 0.45, 0.72)) * (1 - 0.6 * cover));
// Mud keeps its dark underside. Bare skin is left to the light: darkened like that, clean legs read as brown boots.
c *= lerp(lerp(0.80, 1.0, STEP(p.z, 4, 40)) * lerp(0.62, 1.0, STEP(VN.z, -0.95, 0.50)), lerp(0.45, 1.0, STEP(p.z, 2, 56)) * lerp(0.24, 1.0, STEP(VN.z, -0.95, 0.50)), cover);
c = lerp(c, float3(0.12, 0.05, 0.035), 1 - orm.r);
float speck = grain;
// Mud stands up from the skin and dries in ridges along the bristles.
float2 e = float2(1.0 / 2048, 0);
float3 mx = Texture2DSample(Mud, MudSampler, UV + e.xy).rgb, my = Texture2DSample(Mud, MudSampler, UV + e.yx).rgb;
float2 slope = float2(mx.g - m.g, my.g - m.g) * 0.20 * (1 - cover) + float2(mx.r - m.r, my.r - m.r) * cover * (1 - cover);
float2 n = (Texture2DSample(N, NSampler, UV).xy * 2 - 1) * NormalStrength * (1 - 0.85 * cover) + tuft * Relief * cover;
// Beads and runs of water on wet skin.
float2 bead = float2(Texture2DSample(Noise, NoiseSampler, UV * 13).b, Texture2DSample(Noise, NoiseSampler, UV * 13 + 0.37).b) - 0.5;
n += (bead * 0.13 + float2(0, hair - 0.5) * 0.55 * (1 - cover)) * wet - slope + (pore - 0.5) * 0.10 * (1 - cover);
// Real hairs: x is a random shade, 0 on the skin, and y runs from root to tip. Muddy ones are dark and matted, washed ones pale.
float3 muddy = lerp(film * 0.36, film * 1.15, pow(Hair.x, 2));
float3 washed = skin * lerp(0.70, 1.45, Hair.x) + float3(0.045, 0.040, 0.030) * Hair.y;
c = lerp(c, lerp(washed, muddy, STEP(hold, 0.15, 0.75)), strand);
n *= 1 - strand;
Normal = normalize(float3(n, 1));
// The eyeball is the one wet mirror on the pig.
float rs = max(lerp(0.06, 0.29, STEP(orm.g, 0.20, 0.34)), 0.80 * orm.g * (1 - 0.55 * wet) * lerp(0.90, 1.15, hairs) * lerp(0.9, 1.1, spots));
// The eye is a dark wet almond under a lash line. The nostrils are two dark holes.
float3 ball = side - float3(4.14, 66.9, 48.1);
float iris = 1 - STEP(length(ball * float3(1.0, 0.75, 1.55)), 0.62, 0.95);
float lash = (1 - STEP(length(ball * float3(0.8, 0.6, 1.0)), 0.75, 1.5)) * STEP(ball.z, 0.1, 0.7) * (1 - iris);
// A shut eye is lid skin with a dark seam.
float shut = (1 - STEP(length(ball * float3(1.0, 0.7, 1.0)), 0.85, 1.25)) * Blink;
iris *= 1 - Blink;
lash *= 1 - Blink;
c = lerp(c, around * SkinTone.rgb * 0.85, shut * (1 - strand));
c = lerp(c, c * float3(0.30, 0.24, 0.23), shut * (1 - STEP(abs(ball.z + 0.1 * ball.y * ball.y), 0.07, 0.22)) * (1 - strand));
float hole = 1 - STEP(length((side - float3(1.35, 86.8, 38.8)) * float3(1.15, 0.7, 0.85)), 0.55, 1.0);
c = lerp(c, c * float3(0.40, 0.38, 0.38), lash * (1 - strand));
c = lerp(c, float3(0.010, 0.008, 0.007), iris * (1 - strand));
c = lerp(c, c * float3(0.30, 0.20, 0.19), hole * (1 - strand));
rs = lerp(rs, 0.07, iris);
float rm = lerp(0.86, 0.46, damp * damp) * lerp(0.85, 1.08, pelt.g);
Rough = lerp(rs, rm, cover * (1 - iris));
Scatter = saturate((1 - cover) * SkinScatter);
// Light from the sky does not reach down between the clumps.
float hollow = lerp(1.0, lerp(Hollow, 1.0, STEP(pelt.g, 0.0, 0.50)), cover);
Spec = lerp(lerp(0.47, 1.0, iris) * (1 - 0.7 * hole), 0.34 * hollow, cover * (1 - iris));
AO = orm.r * hollow;
return c;
"""

# Runs per vertex, so it is a separate node.
PIG_SHIFT = f"""
float3 p = Texture2DSampleLevel(Pos, PosSampler, UV, 0).rgb;
p = lerp({LO}, {HI}, float3(p.x, 1 - p.y, p.z));
// Loose flesh: belly, hams and jowls move most, the back, legs and feet hardly.
float loose = STEP(p.z, 14, 30) * (1 - STEP(p.z, 38, 62));
// The jet presses a dent into the skin, a good hand wide and 12 mm deep. Nothing runs out from it.
float far = length(p - DentAt.xyz);
float dent = -1.2 * exp(-far * far / 20.0);
// The bristles are modelled lying straight back. Comb them the way the coat lies: down the sides and legs. Muddy tufts stand off the skin.
float3 r = float3(0, -1, -0.45), t = float3((p.x > 0 ? 0.45 : -0.45) * STEP(abs(p.x), 0, 8), -1, -0.15 - 2.1 * (1 - STEP(p.z, 50, 70)));
t = lerp(t, float3(0, -0.3, -2), 1 - STEP(p.z, 24, 34));
float3 comb = TransformLocalVectorToWorld(Parameters, normalize(t)) - TransformLocalVectorToWorld(Parameters, normalize(r));
comb = (comb - VN * dot(comb, VN)) * 1.7 * (1 - STEP(p.y, 54, 66)) + VN * 0.32;
return comb * Hair.y + Flesh.xyz * loose + VN * dent * DentAt.w * STEP(p.z, 4, 14);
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
""" + BRUSH_LOOP.replace("HARD", "Hard")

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
// Before anyone has hosed, wet tan sludge covers the slab.
float deep = STEP(left, 0.50, 0.80);
float crust = saturate(Bank * 1.3) * STEP(mid, 0.25, 0.6) * saturate(1.3 - w.r);
float tone = dot(mudc, 0.33) / 0.12;
float3 wetcon = con * float3(0.060, 0.056, 0.053) * lerp(0.75, 1.3, mid);
float3 sludge = lerp(SludgeThin.rgb, SludgeThick.rgb, thick) * lerp(0.88, 1.12, saturate(tone * 0.5)) * lerp(0.94, 1.05, fine);
sludge = lerp(sludge, SludgeDeep.rgb * lerp(0.72, 1.18, broad * 0.5 + mid * 0.5) * lerp(0.92, 1.06, fine), deep);
wetcon = lerp(wetcon, float3(0.16, 0.15, 0.135), STEP(Texture2DSample(Noise, NoiseSampler, xy * 3.7 + 0.2).b, 0.90, 0.985) * 0.8);
float3 c = lerp(wetcon, sludge, cover * lerp(0.72, 0.96, thick));
// Muddy water off the pigs: opaque brown where it gathers, thin and streaky at the edge.
float run = STEP(w.b * 1.15 + (mid - 0.5) * 0.55 + (fine - 0.5) * 0.30, 0.10, 1.15) * (1 - deep);
c = lerp(c, float3(0.0135, 0.0106, 0.0072) * lerp(0.75, 1.2, fine), run * 0.88);
// The jet rolls the sludge up into a frothy wave ahead of itself.
float2 we = float2(5.0 / 600, 5.0 / 900);
float surge = STEP(w.b + (fine - 0.5) * 0.35 + (mid - 0.5) * 1.1, 2.0, 3.6);
float2 swell = float2(w.b - Texture2DSample(Wash, WashSampler, UVU + float2(we.x, 0)).b, w.b - Texture2DSample(Wash, WashSampler, UVU + float2(0, we.y)).b);
c = lerp(c, SludgeDeep.rgb * lerp(0.90, 1.30, STEP(mid * 0.85 + fine * 0.15, 0.30, 0.75)), surge * 0.94);
c = lerp(c, mudc * float3(0.62, 0.48, 0.30), crust);
// Water stands in the hollows and lies thin and broken elsewhere.
float pool = STEP(Texture2DSample(Noise, NoiseSampler, xy * 0.16 + 0.55).g, 0.40, 0.66);
// Between the pools the film has drained: damp concrete with a satin sheen. Where nobody hoses it is nearly dry and matte.
float drained = (1 - pool) * STEP(broad * 0.55 + fine * 0.25 + grit * 0.20, 0.40, 0.90) * (1 - STEP(w.g, 0.1, 0.8));
float dry = STEP(Bank * 0.9 + mid * 0.35 + broad * 0.25 - w.g, 0.80, 1.20);
float r = (arm.g * 0.06 + 0.055) * lerp(1.2, 0.55, pool) + cover * lerp(0.0, 0.03, thick);
r = lerp(r, lerp(0.05, 0.11, arm.g), drained * 0.7);
r = lerp(r, 0.05, run * 0.7);
r = lerp(r, 0.80, dry * (1 - run));
c *= lerp(1.0, 1.45, dry * (1 - crust));
Rough = saturate(r + crust * 0.35 + Dry);
float t = Time;
// Ripples a few centimeters long. Close by, the mip stays high enough to leave whole smooth waves and no grain. Further off it lags, so they never blur into a mirror.
float foot = Depth * 0.0018;
float lod1 = max(1.7, log2(foot / 0.122) - 0.5), lod2 = max(2.7, log2(foot / 0.042) - 0.5);
float2 r1 = Texture2DSampleLevel(Ripple, RippleSampler, (xy + 0.5 * float2(mid, broad)) * float2(0.17, 0.80) + float2(0.013, 0.021) * t, lod1).xy * 2 - 1;
float2 r2 = Texture2DSampleLevel(Ripple, RippleSampler, float2(xy.x * 0.94 + xy.y * 0.34, xy.y * 0.94 - xy.x * 0.34) * float2(0.55, 2.3) + float2(-0.031, 0.017) * t, lod2).xy * 2 - 1;
float2 n = (r1 * 0.8 + r2 * 0.8) * float2(0.30, 1.35) * Ripples * lerp(0.7, 1.15, STEP(broad, 0.25, 0.75));
// Standing water is calm, so the sky shows in it as a solid glare. The thin film around it breaks up.
n *= lerp(1.12, 0.52, pool);
n *= 1 - max(0.55 * drained, 0.9 * dry);
n *= lerp(1.0, 0.45, deep * (1 - surge));
n += clamp(swell * 0.28, -0.35, 0.35) * surge;
n += cn * lerp(0.08 + 0.12 * drained + 0.7 * dry, 0.02, pool) * (1 - cover) + mudn * cover * lerp(0.03, 0.09, thick) + mudn * crust;
// The slab was floated by hand: it rises and dips by a few degrees over a hand's width to a meter, so reflected edges wander.
float2 e = float2(0.08, 0);
#define LIE(at) (Texture2DSampleLevel(Noise, NoiseSampler, (at) * 0.13 + 0.17, 3).g + 0.30 * Texture2DSampleLevel(Noise, NoiseSampler, (at) * 0.36 + 0.61, 3).r)
float lie = LIE(xy);
n += float2(lie - LIE(xy + e.xy), lie - LIE(xy + e.yx)) * Uneven;
Normal = normalize(VN + float3(n.x, n.y, 0));
Spec = 1.0;
return c;
"""

WALL = """
// Two casts of the same scan at different scales, so its joints do not repeat along a wall.
float pick = STEP(Texture2DSample(Noise, NoiseSampler, UV * 0.23).r, 0.42, 0.58);
float2 uv2 = UV.yx * 0.71 + 0.37;
float3 base = lerp(Texture2DSample(BC, BCSampler, UV).rgb, Texture2DSample(BC, BCSampler, uv2).rgb, pick);
float3 arm = lerp(Texture2DSample(ARM, ARMSampler, UV).rgb, Texture2DSample(ARM, ARMSampler, uv2).rgb, pick);
float2 n = lerp(Texture2DSample(N, NSampler, UV).xy, Texture2DSample(N, NSampler, uv2).yx, pick) * 2 - 1;
float z = World.z * 0.01;
float streak = Texture2DSample(Noise, NoiseSampler, float2(UV.x * 1.5, UV.y * 0.13)).g;
float runs = Texture2DSample(Noise, NoiseSampler, float2(UV.x * 1.9, UV.y * 0.30) + 0.6).b;
float blotch = Texture2DSample(Noise, NoiseSampler, UV * 0.55 + 0.4).r;
float mid = Texture2DSample(Noise, NoiseSampler, UV * 1.3 + 0.15).g;
float fine = Texture2DSample(Noise, NoiseSampler, UV * 5.1 + 0.2).b;
// Damp climbs from the floor and runs down from splashes. Damp concrete is dark, the dry top is grey.
float damp = STEP(streak * 0.22 + blotch * 0.78 + mid * 0.20 - z * 0.50, -0.14, 0.42);
float3 c = base * lerp(WallDry.rgb, WallDamp.rgb, damp) * lerp(0.86, 1.10, fine);
float wetrun = damp * STEP(runs * 0.40 + mid * 0.70 - z * 0.35, 0.25, 0.85);
c *= lerp(1.0, 0.60, wetrun);
// Hooves and years have knocked the render off along the foot of the wall, down to sandy mortar.
float low = blotch * 0.55 + mid * 0.45 + (fine - 0.5) * 0.22;
float flake = STEP(low - z * 1.35, 0.44, 0.48);
float lip = STEP(low - z * 1.35, 0.395, 0.44) * (1 - flake);
float3 mud = Texture2DSample(MudBC, MudBCSampler, UV * 1.7).rgb;
float2 mudn = Texture2DSample(MudN, MudNSampler, UV * 1.7).xy * 2 - 1;
c = lerp(c, dot(mud, 0.33) * float3(0.36, 0.265, 0.17), flake * 0.8) * (1 - 0.45 * lip);
// Mud thrown up by feet and by the hose: drops of every size, crowded near the floor, each run a little downwards.
float up = saturate(1 - z / 0.95);
float2 sp = UV * float2(1.0, 0.72);
float d1 = Texture2DSample(Noise, NoiseSampler, sp * 1.9 + 0.71).b, d2 = Texture2DSample(Noise, NoiseSampler, sp * 4.3 + 0.13).b, d3 = Texture2DSample(Noise, NoiseSampler, sp * 9.1 + 0.44).b;
float cloud = STEP(blotch * 0.5 + mid * 0.5, 0.30, 0.65);
float spat = max(max(STEP(d1, 1.0 - 0.30 * up * up * cloud, 1.03 - 0.30 * up * up * cloud), STEP(d2, 1.0 - 0.24 * up * cloud, 1.03 - 0.24 * up * cloud)), STEP(d3, 1.0 - 0.16 * up, 1.03 - 0.16 * up));
float3 dirt = mud * float3(0.60, 0.46, 0.31) * lerp(0.75, 1.2, fine);
c = lerp(c, dirt, spat * 0.92);
// The top is rubbed pale and dusty.
float cap = STEP(VN.z, 0.35, 0.8);
c = lerp(c, base * float3(3.6, 3.45, 3.2) * lerp(0.7, 1.1, mid), cap);
float r = lerp(lerp(0.88, 0.60, damp), 0.40, wetrun) * lerp(0.85, 1.15, arm.g);
r = lerp(r, 0.92, flake * (1 - damp * 0.3));
Rough = saturate(lerp(lerp(r, 0.80, spat), 0.9, cap));
n = n * lerp(1.3, 0.8, wetrun) + mudn * (flake * 1.3 + spat * 0.9);
Normal = normalize(float3(n, 1));
return c;
"""

DRY = """
Rough = Texture2DSample(ARM, ARMSampler, UV).g;
Normal = normalize(float3(Texture2DSample(N, NSampler, UV).xy * 2 - 1, 1));
return Texture2DSample(BC, BCSampler, UV).rgb * Tone.rgb;
"""

IRON = """
float a = Texture2DSample(Noise, NoiseSampler, UV * 0.9).g, b = Texture2DSample(Noise, NoiseSampler, UV * 3.1).b;
float3 scan = Texture2DSample(BC, BCSampler, UV * 0.6).rgb;
float3 arm = Texture2DSample(ARM, ARMSampler, UV * 0.6).rgb;
// Handled spots are worn to dark metal, the rest is scale and loose rust.
float rust = STEP(a * 0.7 + b * 0.3, 0.18, 0.42);
Metal = saturate(0.85 - rust) * 0.9;
Rough = lerp(0.38, saturate(arm.g * 1.15), rust);
Normal = normalize(float3((Texture2DSample(N, NSampler, UV * 0.6).xy * 2 - 1) * 1.6 * rust, 1));
return lerp(float3(0.045, 0.043, 0.042), scan * lerp(float3(0.22, 0.20, 0.19), float3(0.50, 0.46, 0.42), b), rust);
"""

STRAW = """
float v = frac(sin(dot(floor(Seed.xy * 0.37), float2(12.9898, 78.233))) * 43758.5453);
float3 c = lerp(float3(0.070, 0.047, 0.022), float3(0.028, 0.018, 0.009), saturate(Shade.r * 0.75 + v * 0.35));
c *= lerp(0.55, 1.05, UV.x);
Rough = lerp(0.35, 0.8, Shade.r);
return c;
"""

CLOD = """
float3 arm = Texture2DSample(ARM, ARMSampler, UV).rgb;
float wet = STEP(Texture2DSample(Noise, NoiseSampler, World.xy * 0.004).g, 0.35, 0.65);
Rough = lerp(arm.g, 0.24, wet * 0.8);
Normal = normalize(float3((Texture2DSample(N, NSampler, UV).xy * 2 - 1) * 1.3, 1));
return Texture2DSample(BC, BCSampler, UV).rgb * lerp(float3(0.34, 0.26, 0.18), float3(0.27, 0.205, 0.135), wet) * lerp(0.5, 1.0, arm.r);
"""

ROOF = """
float a = Texture2DSample(Noise, NoiseSampler, UV * float2(0.10, 0.35)).r;
Rough = 0.55;
Metal = 0.35;
return lerp(float3(0.16, 0.155, 0.15), float3(0.11, 0.05, 0.022), STEP(a, 0.55, 0.9));
"""

TARP = """
Rough = 0.45;
float3 c = lerp(float3(0.10, 0.16, 0.24), float3(0.17, 0.24, 0.33), Texture2DSample(Noise, NoiseSampler, UV * 0.4).r);
Glow = c * Light;
return c;
"""

HOSE = """
float dirt = STEP(Texture2DSample(Noise, NoiseSampler, UV * float2(1, 0.5)).g, 0.1, 0.8) * 0.60 + 0.40 * STEP(Texture2DSample(Noise, NoiseSampler, UV * 2.3).b, 0.3, 0.9);
float f = Texture2DSample(Noise, NoiseSampler, UV * 4).b;
Rough = lerp(RoughBase, 0.6, dirt) * lerp(0.8, 1.15, f);
Metal = MetalBase * (1 - dirt * 0.7);
return lerp(Clean.rgb, Dirty.rgb, dirt);
"""

# ---------------------------------------------------------------- water in the air
WATER = """
float2 a = Texture2DSampleBias(Film, FilmSampler, UV, Bias).rg;
a.x = lerp(a.x, smoothstep(0.07, 0.72, a.x), Crisp);
// With distance the jet frays: thin water goes first, so gaps open between the strands.
float fray = Fray * saturate((UV.x - 0.12) / 0.6);
Opacity = saturate((a.x * Dense - fray * 0.30) / (1 - fray * 0.30)) * lerp(1, 0.80, fray) * Alpha * saturate((Behind - Depth) / Soft);
return lerp(Water.rgb, Brown.rgb, Data.r) * lerp(0.45, 1.15, a.y);
"""

SPRAY = """
float2 a = Texture2DSampleBias(Sheet, SheetSampler, UV, -1.0).rg;
// A sprite of drops holds eight, of all sizes. They streak the way it flies, fade at both ends and never get thinner than a pixel.
if (Data.g > 0.8)
{
    float2 l = frac(UV * 4) * 2 - 1, px = fwidth(l);
    px = min(px, 0.2);
    float sum = 0;
    for (int i = 0; i < 8; i++)
    {
        float4 h = frac(sin((i + 1) * float4(12.99, 78.23, 37.72, 93.99) + Data.b * 255 * float4(3.17, 1.73, 2.39, 5.11) + floor(UV.x * 4) * 7.7) * 43758.55);
        float wide = lerp(0.006, 0.030, h.z * h.z * h.z), seen = max(wide, px.y * 0.6);
        float along = max(lerp(0.02, 0.15, h.w * h.w), max(wide, px.x * 0.6));
        float2 d = (l - (h.xy * 1.3 - 0.65)) / float2(along, seen);
        sum += exp(-dot(d, d) * 1.6) * wide / seen * lerp(0.5, 1.2, h.w);
    }
    a = float2(saturate(sum), 0.85);
}
// Seen almost end on, a sprite falls back to a blurred copy of the sheet. This keeps its square outline from showing.
float2 rim = min(frac(UV * 4), 1 - frac(UV * 4));
a.x *= smoothstep(0.0, 0.16, min(rim.x + (Data.g > 0.5 && Data.g < 0.7 ? 0.05 : 0.0), rim.y));
float soft = saturate((Behind - Depth) / (Data.g < 0.1 || (Data.g > 0.5 && Data.g < 0.7) ? 1.5 : max(4.0, Data.b * 32.0)));
Opacity = saturate(a.x * Alpha) * soft;
float3 c = lerp(lerp(Water.rgb, Brown.rgb, saturate(Data.r * 1.2)), float3(0.055, 0.037, 0.019), smoothstep(0.93, 0.99, Data.r)) * lerp(0.72, 1.12, a.y);
Glow = c * Light;
return c;
"""

# ---------------------------------------------------------------- the phone's lens, sensor and picture processing
PHONE = """
// Barrel distortion, scaled so the corners of the picture stay filled.
float2 size = View.ViewSizeAndInvSize.xy;
float2 q = UV * 2 - 1;
float aspect = size.x / size.y;
float r2 = dot(q * float2(aspect, 1), q * float2(aspect, 1)) / (aspect * aspect + 1);
float2 uv = 0.5 + 0.5 * q * (1 + Barrel * r2) / (1 + Barrel);
#define SHOT(at) max(SceneTextureLookup(ViewportUVToSceneTextureUV(at, 14), 14, true).rgb, 0)
#define GLOW(at) max(SceneTextureLookup(ViewportUVToSceneTextureUV(at, 15), 15, true).rgb, 0)
float gain = Eye / max(View.PreExposure, 1e-9);
// The colors part slightly towards the corners.
float2 split = q * r2 * Fringe / size;
float3 c = SHOT(uv);
c.r = SHOT(uv + split).r;
c.b = SHOT(uv - split).b;
// Phones sharpen what they have just denoised. Limited, so bright edges get no halo.
float2 d = 1.4 / size;
// The phone's noise reduction flattens faint texture and keeps edges. Color is stored at a quarter of the sharpness of brightness.
float2 w3 = 2.2 / size;
float3 wide = (SHOT(uv + w3) + SHOT(uv - w3) + SHOT(uv + float2(w3.x, -w3.y)) + SHOT(uv - float2(w3.x, -w3.y)) + c) * 0.2;
float3 luma = float3(0.2126, 0.7152, 0.0722);
float lc = dot(c, luma) + 1e-5, lw = dot(wide, luma) + 1e-5;
c = lerp(c, wide * lc / lw, 0.7);
c *= lerp(1, lw / lc, 0.40 * (1 - smoothstep(0.03, 0.12, abs(lc - lw) / max(lc, lw))));
float3 soft = (SHOT(uv + float2(d.x, 0)) + SHOT(uv - float2(d.x, 0)) + SHOT(uv + float2(0, d.y)) + SHOT(uv - float2(0, d.y))) * 0.25;
c = max(c + clamp((c - soft) * Sharpen, -0.25 * c, 0.25 * c), 0);
// Smears and dried drops on the lens cover only show where bright light scatters in them.
float smear = Texture2DSample(Noise, NoiseSampler, q * float2(0.09, 0.05) + 0.31).g * Texture2DSample(Noise, NoiseSampler, float2(q.x * 0.35 + q.y * 0.2, q.y * 0.05) + 0.12).r;
float spots = smoothstep(0.90, 1.0, Texture2DSample(Noise, NoiseSampler, q * float2(aspect, 1) * 0.10 + 0.47).g);
c += GLOW(uv) * (1 + Dirt * (smear * 2.2 + spots * 1.5));
c *= gain * (1 - Vignette * r2 * r2);
c *= White.rgb;
float light = max(dot(c, luma), 1e-6);
float3 hue = c / light;

// AgX: inset, log curve with a long shoulder, outset. Bright light runs out to white instead of to a pure color.
float3 a = float3(dot(c, float3(0.842479062253094, 0.0784335999999992, 0.0792237451477643)),
                  dot(c, float3(0.0423282422610123, 0.878468636469772, 0.0791661274605434)),
                  dot(c, float3(0.0423756549057051, 0.0784336, 0.879142973793104)));
a = saturate((log2(max(a, 1e-10)) + 12.47393) / 16.5);
float3 x2 = a * a, x4 = x2 * x2;
a = 15.5 * x4 * x2 - 40.14 * x4 * a + 31.96 * x4 - 6.868 * x2 * a + 0.4298 * x2 + 0.1191 * a - 0.00232;
// The grade a phone adds on top.
a = pow(max(a, 0), Contrast);
float grey = dot(a, float3(0.2126, 0.7152, 0.0722));
a = max(grey + (a - grey) * Saturation, 0);
c = float3(dot(a, float3(1.19687900512017, -0.0980208811401368, -0.0990297440797205)),
           dot(a, float3(-0.0528968517574562, 1.15190312990417, -0.0989611768448433)),
           dot(a, float3(-0.0529716355144438, -0.0980434501171241, 1.15107367264116)));
c = lerp(Black, 1, saturate(c));
// That curve bleaches lit skin to chalk. Mostly use the same tones with the color of the light kept as it was.
float l = saturate((log2(light) + 12.47393) / 16.5), l2 = l * l, l4 = l2 * l2;
float tone = lerp(Black, 1, saturate(pow(max(15.5 * l4 * l2 - 40.14 * l4 * l + 31.96 * l4 - 6.868 * l2 * l + 0.4298 * l2 + 0.1191 * l - 0.00232, 0), Contrast)));
c = lerp(c, pow(saturate(hue * pow(tone, 2.2)), 1 / 2.2), KeepHue);

// Sensor noise, strongest in the dark, smoothed into small blotches by the denoiser.
float2 px = UV * size / 1.6;
float2 jump = frac(float2(0.754877, 0.569840) * (View.StateFrameIndex % 1024)) * 1024;
float3 g = Texture2DSampleLevel(Grains, GrainsSampler, (px + jump) / 1024, 0).rgb - 0.5;
c += lerp(g.b, g, 0.3) * Grain * lerp(1.0, 0.30, saturate(dot(c, 0.4)));
return saturate(c);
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
// In the haze outside, a phone records leaves as a dull green.
c = lerp(dot(c, float3(0.2126, 0.7152, 0.0722)), c, 0.62);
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
    build("M_Pig", PIG, dict(UV=UV0, VN=NORMAL, Hair=UV1, BC=tex("T_Pig_BC"), Mud=tex("T_Pig_Mud"), ORM=tex("T_Pig_ORM"), N=tex("T_Pig_N"), Pos=tex("T_Pig_Pos"), Wash=("texparam", "T_Black"),
                             Coat=tex("T_Coat"), Pelt=tex("T_Pig_Coat"), PeltN=tex("T_Pig_CoatN"), Noise=noise, StartWash=0.0, Need=0.20, GrainNeed=2.9, Clumps=0.0, Baked=5.0, Torn=2.5, Patchiness=0.3, Seed=0.0, Tint=0.0, Wet=0.80, Detail=1.9, Blink=0.0, NormalStrength=2.6, Relief=2.1, Hollow=0.34, Depth=1.0, SkinScatter=0.42,
                             MudOlive=(0.080, 0.0600, 0.0325, 1.0), MudGrey=(0.083, 0.067, 0.048, 1.0), MudOchre=(0.084, 0.052, 0.025, 1.0), MudUmber=(0.031, 0.020, 0.011, 1.0), SkinTone=(0.385, 0.358, 0.392, 1.0)),
          {**std, "Scatter": ("OPACITY", 1), "Spec": ("SPECULAR", 1), "AO": ("AMBIENT_OCCLUSION", 1)},
          profile=profile() if FILTER in "M_Pig" else None, shift=(PIG_SHIFT, dict(UV=UV0, Hair=UV1, Pos=tex("T_Pig_Pos"), VN=NORMAL, Flesh=(0.0, 0.0, 0.0, 0.0), DentAt=(0.0, 0.0, -1000.0, 0.0))), shading_model=S.MSM_SUBSURFACE_PROFILE, used_with_skeletal_mesh=True)
    add = dict(shading_model=S.MSM_UNLIT, blend_mode=B.BLEND_ADDITIVE)
    strokes = {k: v for i in range(16) for k, v in ((f"A{i}", (0.0, 0.0, -10000.0, 1.0)), (f"S{i}", (0.0, 0.0, 0.0, 0.0)))}
    # Drawn ten times a second: skin dries in a few seconds and brown water drains away.
    build("M_WashFade", "return float3(1, 0.96, Drain);", dict(Drain=0.945), {}, "EMISSIVE_COLOR", shading_model=S.MSM_UNLIT, blend_mode=B.BLEND_MODULATE)
    build("M_PigBrush", PIG_BRUSH, dict(Hard=0.20, UV=UV0, Pos=tex("T_Pig_Pos"), Noise=noise, **strokes), {}, "EMISSIVE_COLOR", **add)
    build("M_FloorBrush", FLOOR_BRUSH, dict(UV=UV0, Noise=noise, **strokes), {}, "EMISSIVE_COLOR", **add)
    build("M_Floor", FLOOR, dict(UV=UV0, Depth=unreal.MaterialExpressionPixelDepth, UVU=UV1, World=WORLD, VN=NORMAL, Time=TIME, Bank=[unreal.MaterialExpressionVertexColor, {"pin": "R"}],
                                 BC=tex("T_brushed_concrete_Diffuse"), ARM=tex("T_brushed_concrete_arm"), N=tex("T_brushed_concrete_nor_gl"),
                                 MudBC=tex("T_brown_mud_03_Diffuse"), MudN=tex("T_brown_mud_03_nor_gl"), Noise=noise, Ripple=ripple, Wash=("texparam", "T_Black"),
                                 StartWash=0.38, Ripples=0.80, Uneven=0.16, Dry=0.0, SludgeThin=(0.0085, 0.0078, 0.0066, 1.0), SludgeThick=(0.0165, 0.0145, 0.0112, 1.0), SludgeDeep=(0.053, 0.040, 0.0245, 1.0)),
          {**std, "Spec": ("SPECULAR", 1)}, tangent_space_normal=False, used_with_nanite=True)
    solid = dict(used_with_nanite=True)
    build("M_Wall", WALL, dict(UV=UV0, World=WORLD, VN=NORMAL, BC=tex("T_concrete_wall_006_Diffuse"), ARM=tex("T_concrete_wall_006_arm"), N=tex("T_concrete_wall_006_nor_gl"),
                               MudBC=tex("T_brown_mud_02_Diffuse"), MudN=tex("T_brown_mud_02_nor_gl"), Noise=noise, WallDry=(0.066, 0.0385, 0.0110, 1.0), WallDamp=(0.032, 0.0185, 0.0052, 1.0)), std, **solid)
    build("M_Column", DRY, dict(UV=UV0, BC=tex("T_concrete_wall_007_Diffuse"), ARM=tex("T_concrete_wall_007_arm"), N=tex("T_concrete_wall_007_nor_gl"),
                                Tone=(0.27, 0.215, 0.165, 1.0)), std, **solid)
    mr = {"Rough": ("ROUGHNESS", 1), "Metal": ("METALLIC", 1)}
    build("M_Iron", IRON, dict(UV=UV0, Noise=noise, BC=tex("T_rust_coarse_01_Diffuse"), ARM=tex("T_rust_coarse_01_arm"), N=tex("T_rust_coarse_01_nor_gl")), {**mr, "Normal": ("NORMAL", 3)}, **solid)
    build("M_Straw", STRAW, dict(UV=UV0, Shade=VCOLOR, Seed=WORLD), {"Rough": ("ROUGHNESS", 1)}, two_sided=True, used_with_instanced_static_meshes=True, **solid)
    build("M_Clod", CLOD, dict(UV=UV0, World=WORLD, Noise=noise, BC=tex("T_brown_mud_02_Diffuse"), ARM=tex("T_brown_mud_02_arm"), N=tex("T_brown_mud_02_nor_gl")), std, used_with_instanced_static_meshes=True, **solid)
    build("M_Roof", ROOF, dict(UV=UV0, Noise=noise), mr, two_sided=True, **solid)
    build("M_Tarp", TARP, dict(UV=UV0, Noise=noise, Light=330.0), {"Rough": ("ROUGHNESS", 1), "Glow": ("EMISSIVE_COLOR", 3)}, two_sided=True, **solid)
    for name, clean, dirty, rough, metal in (("M_HosePVC", (0.36, 0.29, 0.20), (0.075, 0.050, 0.028), 0.42, 0.0), ("M_PipeGrey", (0.15, 0.17, 0.19), (0.050, 0.040, 0.030), 0.36, 0.0),
                                             ("M_ClampSteel", (0.48, 0.47, 0.45), (0.13, 0.070, 0.038), 0.36, 0.95)):
        build(name, HOSE, dict(UV=UV0, Noise=noise, Clean=(*clean, 1.0), Dirty=(*dirty, 1.0), RoughBase=rough, MetalBase=metal), mr, **solid)
    build("M_Spray", SPRAY, dict(UV=UV0, Data=VCOLOR, Alpha=[unreal.MaterialExpressionVertexColor, {"pin": "A"}], Sheet=tex("T_Spray"), Depth=unreal.MaterialExpressionPixelDepth, Behind=unreal.MaterialExpressionSceneDepth,
                                 Water=(0.88, 0.88, 0.86, 1.0), Brown=(0.34, 0.24, 0.13, 1.0), Light=0.0),
          {"Opacity": ("OPACITY", 1), "Glow": ("EMISSIVE_COLOR", 3)}, blend_mode=B.BLEND_TRANSLUCENT, two_sided=True,
          translucency_lighting_mode=unreal.TranslucencyLightingMode.TLM_VOLUMETRIC_NON_DIRECTIONAL)
    for part in ("Jet", "Hit"):
        build(f"M_Film{part}", WATER, dict(UV=UV0, Data=VCOLOR, Alpha=[unreal.MaterialExpressionVertexColor, {"pin": "A"}], Film=tex(f"T_Film{part}"), Depth=unreal.MaterialExpressionPixelDepth, Behind=unreal.MaterialExpressionSceneDepth,
                                            Water=(0.92, 0.94, 0.95, 1.0), Brown=(0.30, 0.20, 0.10, 1.0), Dense=1.0, Fray=1.0 if part == "Jet" else 0.0, Bias=0.6 if part == "Jet" else -1.0, Crisp=0.0 if part == "Jet" else 0.85, Soft=5.0 if part == "Jet" else 14.0),
              {"Opacity": ("OPACITY", 1)}, blend_mode=B.BLEND_TRANSLUCENT, two_sided=True, translucency_lighting_mode=unreal.TranslucencyLightingMode.TLM_VOLUMETRIC_NON_DIRECTIONAL)
    build("M_Sky", SKY, dict(World=WORLD, Sky=("cube", "HDR_green_sanctuary"), Turn=0.0, Light=3400.0), {}, "EMISSIVE_COLOR", shading_model=S.MSM_UNLIT, two_sided=True)
    for plant in ("shrub_02", "fern_02", "grass_bermuda_01", "weed_plant_02"):
        build(f"M_{plant}", LEAF, dict(UV=UV0, World=WORLD, BC=tex(f"T_{plant}_BC"), N=tex(f"T_{plant}_N"), Tone=(6.4, 6.3, 4.9, 1.0)),
              {**std, "Mask": ("OPACITY_MASK", 1), "Through": ("SUBSURFACE_COLOR", 3)}, blend_mode=B.BLEND_MASKED, shading_model=S.MSM_TWO_SIDED_FOLIAGE, two_sided=True,
              used_with_instanced_static_meshes=True, **solid)
    build("M_Bank", DRY, dict(UV=UV0, BC=tex("T_brown_mud_02_Diffuse"), ARM=tex("T_brown_mud_02_arm"), N=tex("T_brown_mud_02_nor_gl"), Tone=(3.4, 2.35, 1.55, 1.0)), std, **solid)
    build("M_Sack", DRY, dict(UV=UV0, BC=tex("T_concrete_wall_006_Diffuse"), ARM=tex("T_concrete_wall_006_arm"), N=tex("T_concrete_wall_006_nor_gl"), Tone=(2.3, 2.15, 1.95, 1.0)), std, two_sided=True, **solid)
    build("M_Ground", GROUND, dict(World=WORLD, Noise=noise, BC=tex("T_grass_ground_Diffuse"), BC2=tex("T_brown_mud_03_Diffuse"), Tone=(0.95, 0.76, 0.56, 1.0)), {"Rough": ("ROUGHNESS", 1)}, **solid)
    if FILTER in "M_Phone":
        shot = lambda i: [unreal.MaterialExpressionSceneTexture, {"scene_texture_id": getattr(unreal.SceneTextureId, f"PPI_POST_PROCESS_INPUT{i}"), "pin": "Color"}]
        build("M_Phone", PHONE, dict(UV=UV0, Shot0=shot(0), Shot1=shot(1), Eye=unreal.MaterialExpressionEyeAdaptation, Noise=noise, Grains=tex("T_Grain"),
                                     Barrel=0.035, Fringe=0.9, Sharpen=0.35, Dirt=1.0, Vignette=0.30, White=(1.030, 1.0, 0.950, 1.0), Contrast=1.86, Saturation=1.22, KeepHue=0.45, Black=0.030, Grain=0.05),
              {}, "EMISSIVE_COLOR", material_domain=D.MD_POST_PROCESS, blendable_location=unreal.BlendableLocation.BL_REPLACING_TONEMAPPER)
    print("FAILED", FAILED)


main()
