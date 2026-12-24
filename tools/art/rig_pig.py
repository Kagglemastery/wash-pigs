"""Rig and animate the pig. Imported by build_pig.py.

Bones use Unreal-style names. Left is +X (the pig faces -Y). Legs are posed by helper empties through IK, then baked.
"""
import math
import bpy
import numpy as np
from mathutils import Vector, Matrix
import pig_shape as P

FPS = 30
# Joint positions in the source's units, (x, y, z). Mirrored for the right side.
SPINE = [("pelvis", (0, 0.50, 0.66)), ("spine_01", (0, 0.30, 0.68)), ("spine_02", (0, 0.06, 0.68)), ("spine_03", (0, -0.18, 0.66)),
         ("neck_01", (0, -0.44, 0.62)), ("head", (0, -0.70, 0.59)), (None, (0, -1.00, 0.49))]
FRONT = [("clavicle", (0.11, -0.36, 0.73)), ("upperarm", (0.135, -0.465, 0.50)), ("lowerarm", (0.108, -0.365, 0.38)),
         ("hand", (0.098, -0.385, 0.205)), ("fronthoof", (0.100, -0.375, 0.085)), (None, (0.102, -0.440, 0.015))]
HIND = [("thigh", (0.105, 0.44, 0.58)), ("calf", (0.120, 0.375, 0.375)), ("foot", (0.110, 0.515, 0.235)),
        ("hindhoof", (0.110, 0.480, 0.085)), (None, (0.112, 0.415, 0.015))]
TAIL = [(0, 0.655, 0.745), (0, 0.666, 0.767), (0.010, 0.665, 0.803), (0.062, 0.620, 0.780)]


def smooth_step(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def build(ob, ear):
    k = P.SCALE
    arm = bpy.data.armatures.new("SKEL_Pig")
    rig = bpy.data.objects.new("Armature", arm)
    bpy.context.scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")

    def bone(name, a, b, parent, connect=False):
        e = arm.edit_bones.new(name)
        e.head, e.tail = Vector(a) * k, Vector(b) * k
        e.parent, e.use_connect = parent and arm.edit_bones[parent], connect
        return e

    bone("root", (0, 0, 0), (0, -0.2, 0), None).use_deform = False
    parent = "root"
    for (n, a), (_, b) in zip(SPINE, SPINE[1:]):
        bone(n, a, b, parent, parent != "root")
        parent = n
    bone("jaw", (0, -0.775, 0.515), (0, -0.985, 0.445), "head")
    parent = "pelvis"
    for i, (a, b) in enumerate(zip(TAIL, TAIL[1:])):
        bone(f"tail_{i + 1:02d}", a, b, parent, i > 0)
        parent = f"tail_{i + 1:02d}"
    p = P.coords(ob) / k
    for side, s in (("l", 1), ("r", -1)):
        m = lambda v: (v[0] * s, v[1], v[2])
        for chain, top in ((FRONT, "spine_03"), (HIND, "pelvis")):
            parent = top
            for (n, a), (_, b) in zip(chain, chain[1:]):
                bone(f"{n}_{side}", m(a), m(b), parent, parent != top)
                parent = f"{n}_{side}"
        c = [p[(p[:, 0] * s > 0) & (np.abs(ear - w) < 0.06)].mean(0) for w in (0.12, 0.55, 0.97)]
        bone(f"ear_01_{side}", c[0], c[1], "head")
        bone(f"ear_02_{side}", c[1], c[2], f"ear_01_{side}", True)
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    heat_bind(ob, rig)
    weights(ob, rig, ear)
    return rig


def heat_bind(ob, rig):
    """Bone heat fails on a mesh this dense, so solve it on a coarse, enlarged copy and transfer the weights."""
    proxy = ob.copy()
    proxy.data = ob.data.copy()
    bpy.context.scene.collection.objects.link(proxy)
    big = rig.copy()
    big.data = rig.data.copy()
    bpy.context.scene.collection.objects.link(big)
    d = proxy.modifiers.new("Decimate", "DECIMATE")
    d.ratio = 0.16
    bpy.ops.object.select_all(action="DESELECT")
    proxy.select_set(True)
    bpy.context.view_layer.objects.active = proxy
    bpy.ops.object.modifier_apply(modifier="Decimate")
    grow = Matrix.Scale(10, 4)
    proxy.data.transform(grow)
    big.data.transform(grow)
    big.select_set(True)
    bpy.context.view_layer.objects.active = big
    bpy.ops.object.parent_set(type="ARMATURE_AUTO")
    bare = sum(1 for v in proxy.data.vertices if not any(g.weight > 0 for g in v.groups))
    print("HEAT proxy verts", len(proxy.data.vertices), "without weight", bare)
    if bare > 0.02 * len(proxy.data.vertices):
        raise RuntimeError("bone heat failed")
    proxy.modifiers.clear()
    proxy.parent = None
    proxy.matrix_world = Matrix.Identity(4)
    proxy.data.transform(grow.inverted())
    for g in proxy.vertex_groups:
        ob.vertex_groups.new(name=g.name)
    t = ob.modifiers.new("Weights", "DATA_TRANSFER")
    t.object, t.use_vert_data, t.data_types_verts = proxy, True, {"VGROUP_WEIGHTS"}
    t.vert_mapping, t.layers_vgroup_select_src, t.layers_vgroup_select_dst = "POLYINTERP_NEAREST", "ALL", "NAME"
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.modifier_apply(modifier="Weights")
    bpy.data.objects.remove(proxy)
    bpy.data.objects.remove(big)
    ob.parent = rig
    ob.modifiers.new("Armature", "ARMATURE").object = rig


def weights(ob, rig, ear):
    """Ears follow only head and ear bones. Everything is limited to four influences and smoothed."""
    names = [b.name for b in rig.data.bones if b.use_deform]
    idx = {ob.vertex_groups[n].index: i for i, n in enumerate(names)}
    w = np.zeros((len(ob.data.vertices), len(names)))
    for v in ob.data.vertices:
        for g in v.groups:
            if g.group in idx:
                w[v.index, idx[g.group]] = g.weight
    x = P.coords(ob)[:, 0]
    ears = [i for i, n in enumerate(names) if n.startswith("ear")]
    w[:, ears] = 0
    e = P.edges(ob)
    w = P.relax(w, e, np.full(len(w), 0.5), 14)
    a, b = P.smooth(ear, 0.05, 0.40), P.smooth(ear, 0.42, 0.75)
    w /= np.maximum(w.sum(1, keepdims=True), 1e-9)
    w *= (1 - a)[:, None]
    for s, m in (("l", x > 0), ("r", x < 0)):
        w[m, names.index(f"ear_01_{s}")] = (a * (1 - b))[m]
        w[m, names.index(f"ear_02_{s}")] = (a * b)[m]
    cut = np.sort(w, 1)[:, -4][:, None]
    w = np.where((w >= cut) & (w > 0.004), w, 0)
    w /= w.sum(1, keepdims=True)
    ob.vertex_groups.clear()
    for i, n in enumerate(names):
        vg = ob.vertex_groups.new(name=n)
        for v in np.nonzero(w[:, i])[0]:
            vg.add([int(v)], float(w[v, i]), "REPLACE")
    if not np.isfinite(w).all():
        raise RuntimeError("some vertices have no weights")
    print("WEIGHTS max influences", int((w > 0).sum(1).max()), "unweighted", int((w.sum(1) < 0.99).sum()))


LEGS = [(c, s) for c in ("front", "hind") for s in ("l", "r")]
PARTS = {"front": ("lowerarm", "hand", "fronthoof"), "hind": ("calf", "foot", "hindhoof")}


class Animator:
    def __init__(self, rig):
        self.rig = rig
        self.ctl = {}
        for leg, side in LEGS:
            for part, chain in zip(PARTS[leg], (2, 1, 1)):
                b = rig.data.bones[f"{part}_{side}"]
                e = bpy.data.objects.new(f"IK_{part}_{side}", None)
                bpy.context.scene.collection.objects.link(e)
                self.ctl[part, side] = (e, b.tail_local.copy(), b.head_local.copy())
                c = rig.pose.bones[b.name].constraints.new("IK")
                c.target, c.chain_count, c.iterations = e, chain, 60
        for b in rig.pose.bones:
            b.rotation_mode = "XYZ"

    def foot(self, leg, side, shift=(0, 0, 0), pitch=0.0):
        """Move a hoof by `shift` meters. Positive pitch folds the cannon and hoof backwards about the hoof."""
        up, cannon, hoof = PARTS[leg]
        s = Vector(shift)
        r1, r2 = Matrix.Rotation(-pitch, 3, "X"), Matrix.Rotation(-pitch * 0.8, 3, "X")
        joint, toe = self.ctl[cannon, side][1], self.ctl[hoof, side][1]
        carpus = self.ctl[up, side][1]
        self.ctl[cannon, side][0].location = joint + s
        self.ctl[up, side][0].location = joint + s + r1.inverted() @ (carpus - joint)
        self.ctl[hoof, side][0].location = joint + s + r2.inverted() @ (toe - joint)

    def turn(self, name, axis, deg):
        """Rotate a bone about an armature-space axis."""
        b = self.rig.pose.bones[name]
        m = self.rig.data.bones[name].matrix_local.to_3x3()
        q = Matrix.Rotation(math.radians(deg), 3, axis)
        b.rotation_euler = (b.rotation_euler.to_matrix() @ (m.inverted() @ q @ m)).to_euler("XYZ")

    def clip(self, name, frames, pose):
        rig, s = self.rig, bpy.context.scene
        s.render.fps, s.frame_start, s.frame_end = FPS, 0, frames
        mats = []
        for f in range(frames + 1):
            for b in rig.pose.bones:
                b.location, b.rotation_euler = (0, 0, 0), (0, 0, 0)
            for leg in LEGS:
                self.foot(*leg)
            pose(self, f / frames)
            bpy.context.view_layer.update()
            mats.append({b.name: b.matrix.copy() for b in rig.pose.bones})
        return name, mats

    def bake(self, clips):
        """Write each sampled clip as a plain FK action without constraints."""
        rig = self.rig
        for b in rig.pose.bones:
            for c in list(b.constraints):
                b.constraints.remove(c)
            b.rotation_mode = "QUATERNION"
        for e, *_ in self.ctl.values():
            bpy.data.objects.remove(e)
        rig.animation_data_create()
        out = []
        for name, mats in clips:
            act = bpy.data.actions.new(name)
            act.use_fake_user = True
            rig.animation_data.action = act
            last = {}
            for f, pose in enumerate(mats):
                for b in rig.pose.bones:
                    rest = b.bone.matrix_local
                    if b.parent:
                        basis = (b.parent.bone.matrix_local.inverted() @ rest).inverted() @ (pose[b.parent.name].inverted() @ pose[b.name])
                    else:
                        basis = rest.inverted() @ pose[b.name]
                    loc, q, _ = basis.decompose()
                    if b.name in last and q.dot(last[b.name]) < 0:
                        q.negate()
                    last[b.name] = q
                    b.location, b.rotation_quaternion = loc, q
                    b.keyframe_insert("rotation_quaternion", frame=f, group=b.name)
                    if b.name in ("root", "pelvis"):
                        b.keyframe_insert("location", frame=f, group=b.name)
            act.frame_range  # evaluate
            out.append(act)
        return out


def wave(t, n=1, phase=0.0):
    return math.sin(2 * math.pi * (n * t + phase))


def bump(t, a, b):
    """Smooth pulse between a and b."""
    return math.sin(math.pi * (t - a) / (b - a)) ** 2 if a < t < b else 0.0


def body(a, dz=0.0, dx=0.0, pitch=0.0, roll=0.0, yaw=0.0):
    b = a.rig.pose.bones["pelvis"]
    b.location = a.rig.data.bones["pelvis"].matrix_local.to_3x3().inverted() @ Vector((dx, 0, dz))
    for ax, v in (("X", pitch), ("Y", roll), ("Z", yaw)):
        a.turn("pelvis", ax, v)


def breathe(a, t, n):
    a.turn("spine_02", "X", 0.35 * wave(t, n))
    a.turn("spine_03", "X", -0.5 * wave(t, n, 0.05))
    a.turn("neck_01", "X", 0.5 * wave(t, n, 0.1))


def ears(a, l=0.0, r=0.0, sway=0.0):
    for s, v, k in (("l", l, 1), ("r", r, -1)):
        a.turn(f"ear_01_{s}", "X", -v * 0.6 + sway)
        a.turn(f"ear_02_{s}", "X", -v + sway * 1.5)
        a.turn(f"ear_01_{s}", "Y", -k * v * 0.4)


def tail(a, t, n, amp):
    a.turn("tail_01", "X", -112)  # hangs relaxed
    a.turn("tail_02", "X", -28)
    for i in range(3):
        a.turn(f"tail_{i + 1:02d}", "Z", amp * wave(t, n, -0.12 * i))
        a.turn(f"tail_{i + 1:02d}", "Y", amp * wave(t, n, -0.12 * i))


def idle(a, t):
    body(a, dz=-0.004 + 0.002 * wave(t), dx=0.012 * wave(t), roll=0.8 * wave(t))
    breathe(a, t, 3)
    a.turn("neck_01", "Z", 5 * wave(t, 1, 0.1))
    a.turn("head", "Z", 5 * wave(t, 1, 0.05) + 2 * wave(t, 2))
    a.turn("head", "X", 2.5 * wave(t, 2, 0.3))
    ears(a, 24 * (bump(t, 0.20, 0.25) + bump(t, 0.26, 0.31)), 24 * bump(t, 0.62, 0.68), 1.5 * wave(t, 2))
    tail(a, t, 4, 12)
    a.turn("jaw", "X", 1.5 + 1.5 * wave(t, 6))


STRIDE, DUTY, LIFT = 0.42, 0.66, 0.055
WALK_FRAMES = 32
# Lateral sequence walk: hind left, front left, hind right, front right.
PHASE = {("hind", "l"): 0.0, ("front", "l"): 0.23, ("hind", "r"): 0.5, ("front", "r"): 0.73}


def walk(a, t):
    """In place. Ground speed is STRIDE / DUTY per cycle; -Y is forward."""
    body(a, dz=-0.016 + 0.005 * wave(t, 2, 0.1), dx=0.010 * wave(t, 1, 0.1), roll=1.8 * wave(t, 1, 0.1), yaw=2.0 * wave(t, 1, 0.2))
    a.turn("spine_02", "Z", -2.2 * wave(t, 1, 0.2))
    a.turn("spine_03", "Z", -1.6 * wave(t, 1, 0.2))
    a.turn("neck_01", "X", 3 + 2.0 * wave(t, 2, 0.35))
    a.turn("head", "X", -1.5 * wave(t, 2, 0.30))
    ears(a, sway=5 * wave(t, 2, 0.15))
    tail(a, t, 1, 10)
    for leg, ph in PHASE.items():
        u = (t - ph) % 1.0
        if u < DUTY:
            y, z, pitch = STRIDE * (u / DUTY - 0.5), 0.0, 0.35 * smooth_step((u / DUTY - 0.72) / 0.28)
            z = 0.018 * smooth_step((u / DUTY - 0.72) / 0.28)
        else:
            v = (u - DUTY) / (1 - DUTY)
            y = STRIDE * (0.5 - smooth_step(v))
            z = 0.018 * (1 - smooth_step(v / 0.4)) + LIFT * math.sin(math.pi * v) ** 1.2
            pitch = 0.35 * (1 - smooth_step(v)) + 0.75 * math.sin(math.pi * min(1, v * 1.05)) ** 2
        a.foot(*leg, (0, y, z), pitch)


def shake(a, t):
    """Shaking off water: head leads, ears slap, the roll travels down the back."""
    env = math.sin(math.pi * min(1, t / 0.9)) ** 1.5 if t < 0.9 else 0.0
    n = 9
    body(a, dz=-0.012 * env, roll=3 * env * wave(t, n, -0.35))
    a.turn("spine_02", "Y", 4 * env * wave(t, n, -0.25))
    a.turn("spine_03", "Y", 5 * env * wave(t, n, -0.16))
    a.turn("neck_01", "Y", 10 * env * wave(t, n, -0.08))
    a.turn("head", "Y", 15 * env * wave(t, n))
    a.turn("neck_01", "X", 8 * env)
    for s, k in (("l", 1), ("r", -1)):
        a.turn(f"ear_01_{s}", "Y", 38 * env * wave(t, n, -0.15))
        a.turn(f"ear_02_{s}", "Y", 45 * env * wave(t, n, -0.28))
    tail(a, t, n, 14 * env)


def sniff(a, t):
    """Nose to the floor and back."""
    d = smooth_step(t / 0.22) * smooth_step((1 - t) / 0.22)
    body(a, dz=-0.02 * d, pitch=2.5 * d)
    a.turn("spine_03", "X", 6 * d)
    a.turn("neck_01", "X", 27 * d + 1.5 * d * wave(t, 5))
    a.turn("head", "X", 14 * d + 2.5 * d * wave(t, 7))
    a.turn("neck_01", "Z", 9 * d * wave(t, 1.5))
    a.turn("jaw", "X", 3 * d * max(0, wave(t, 8)))
    ears(a, sway=-14 * d + 2 * wave(t, 4))
    tail(a, t, 3, 10)


CLIPS = [("A_Pig_Idle", 180, idle), ("A_Pig_Walk", WALK_FRAMES, walk), ("A_Pig_Shake", 48, shake), ("A_Pig_Sniff", 150, sniff)]


def animate(rig):
    a = Animator(rig)
    return a.bake([a.clip(*c) for c in CLIPS])
