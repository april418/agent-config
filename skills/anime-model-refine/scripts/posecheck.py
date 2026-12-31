"""骨を曲げた姿ごとに、服からはみ出した肌と、体や顔へ食い込んだ髪を数え、4 方向の一覧を書く。

    blender -b 書き出し後.blend --python-exit-code 1 -P posecheck.py -- gate.json 出力フォルダ [ポーズ名 ...]

gate.json の書き方。部品はメッシュの名前（* が使える）、limit は許す数で、超えると終了コードが 1 になる。

    {"unit": {"m_per_px": 0.00175, "ground": 983, "axis": 565},
     "pose": {"rig": "Rig", "skin": ["Body"], "cloth": ["Outfit"], "hair": ["Hair"], "solid": ["Body", "Face"],
              "reach": 14, "view": {"at": [0, 565], "y": [0, 1000], "width": 620, "zoom": 1}, "dirs": [0, 45, 90, 180],
              "poses": {"arm_up": {"turn": [["upper_arm.L", "Y", -120]], "limit": {"skin": 40, "hair": 60}}}}}

- turn は [骨, 世界の軸, 角度]。骨の根元を中心に、上から順に回す
- 肌: 休めの姿で服に覆われていた頂点のうち、曲げた姿で服より外に出た数。reach px 以内に服が無くなった頂点も数える。
  ただし、外へ伸ばした線が reach の 20 倍までに、服の裏側か、休めの姿で覆っていたのと同じひと続きの布に当たれば、数えない。裾の広い服は、中で脚が動くと reach より離れるが、肌は出ていない。
  覆っていた布がめくれて、線がその布のほかの所に当たる姿は見落とす。描いた一覧でも確かめる。
  覆われていた頂点が 0 なら「判定できない」として落とす
- 髪: 休めの姿で体の外にあった頂点のうち、曲げた姿で体の中へ入った数。いちばん近い面までの距離が変わらない頂点は、面と一緒に動いただけなので数えない。
  薄い帯の縁の近くでは同じ距離に 2 枚の面があり、どちらが選ばれるかで、動いていない頂点でも表裏の判定が入れ替わる
"""

import fnmatch
import json
import math
import os
import sys
import tempfile

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

argv = sys.argv[sys.argv.index("--") + 1 :]
out, names = argv[1], argv[2:]
with open(argv[0], encoding="utf-8") as f:
    cfg = json.load(f)
U, C = cfg["unit"], cfg["pose"]
S, REACH = U["m_per_px"], C.get("reach", 14)
os.makedirs(out, exist_ok=True)
rig = bpy.data.objects[C["rig"]]
AXES = {"X": (1, 0, 0), "Y": (0, 1, 0), "Z": (0, 0, 1)}
rest = {p.name: p.matrix_basis.copy() for p in rig.pose.bones}


def turn(name, axis, deg):
    p = rig.pose.bones[name]
    h = p.matrix.translation.copy()
    p.matrix = (
        Matrix.Translation(h)
        @ Matrix.Rotation(math.radians(deg), 4, Vector(AXES[axis]))
        @ Matrix.Translation(-h)
        @ p.matrix
    )
    bpy.context.view_layer.update()


def mesh(patterns):
    """曲げた後の頂点・法線・面。"""
    dg = bpy.context.evaluated_depsgraph_get()
    V, N, F, off = [], [], [], 0
    for o in bpy.data.objects:
        if o.type != "MESH" or not any(fnmatch.fnmatchcase(o.name, p) for p in patterns):
            continue
        me = o.evaluated_get(dg).data
        co, no = np.empty(len(me.vertices) * 3, np.float32), np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", co)
        me.vertices.foreach_get("normal", no)
        M = np.array(o.matrix_world, np.float32)
        no = no.reshape(-1, 3) @ np.linalg.inv(M[:3, :3])
        V.append(co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3])
        N.append(no / np.maximum(np.linalg.norm(no, axis=1, keepdims=True), 1e-12))
        F += [
            [off + i for i in p.vertices][:: -1 if np.linalg.det(M[:3, :3]) < 0 else 1] for p in me.polygons
        ]  # 倍率が負だと、面の表裏が入れ替わる
        off += len(me.vertices)
    return np.vstack(V), np.vstack(N), F


def tree(patterns):
    V, _, F = mesh(patterns)
    return BVHTree.FromPolygons(V.tolist(), F)


def hit(t, V, N, way, idx):
    """頂点から法線の向き（way=1 は外、-1 は中）へ伸ばした線が、REACH の内側で面に当たるか。"""
    got = np.zeros(len(V), bool)
    for i in idx:
        n = Vector(N[i]) * way
        got[i] = t.ray_cast(Vector(V[i]) + n * S * 0.05, n, REACH * S)[3] is not None
    return got


def strike(t, V, N, idx, far):
    """頂点から外へ伸ばした線が、REACH の far 倍の内側で最初に当たる面の番号と、その面の裏に当たったか。当たらなければ -1。"""
    face, back = np.full(len(V), -1), np.zeros(len(V), bool)
    for i in idx:
        n = Vector(N[i])
        _, nr, k, _ = t.ray_cast(Vector(V[i]) + n * S * 0.05, n, REACH * far * S)
        if k is not None:
            face[i], back[i] = k, nr.dot(n) > 0
    return face, back


def pieces(n, F):
    """面ごとに、頂点でつながった布の番号を返す。"""
    up = list(range(n))

    def root(i):
        while up[i] != i:
            up[i] = up[up[i]]
            i = up[i]
        return i

    for f in F:
        a = root(f[0])
        for i in f[1:]:
            up[root(i)] = a
    return np.array([root(f[0]) for f in F])


def inside(t, V, idx):
    """いちばん近い面の裏側にある頂点と、その面までの距離。面から 0.4px 以内は、触れているだけとみなす。"""
    got, gap = np.zeros(len(V), bool), np.full(len(V), 1e9)
    for i in idx:
        loc, nr, _, far = t.find_nearest(Vector(V[i]), REACH * S)
        if loc is not None:
            gap[i] = far
            got[i] = far > 0.4 * S and (Vector(V[i]) - loc).dot(nr) < -0.5 * far
    return got, gap


def save(path, px):
    im = bpy.data.images.new("sheet", px.shape[1], px.shape[0])
    im.pixels.foreach_set(np.dstack([px, np.ones(px.shape[:2])]).astype(np.float32).ravel())
    im.filepath_raw, im.file_format = os.path.abspath(path), "PNG"
    im.save()


def shots(path):
    sc, v = bpy.context.scene, C["view"]
    cam = bpy.data.objects.get("PoseCam")
    if not cam:
        cam = bpy.data.objects.new("PoseCam", bpy.data.cameras.new("PoseCam"))
        sc.collection.objects.link(cam)
        cam.data.type = "ORTHO"
        sc.render.film_transparent, sc.render.image_settings.color_mode = False, "RGB"
        if sc.world and sc.world.node_tree and "Background" in sc.world.node_tree.nodes:
            sc.world.node_tree.nodes["Background"].inputs[0].default_value = (1, 1, 1, 1)
    sc.camera = cam
    (x, d), (y0, y1), w = v["at"], v["y"], v["width"]
    c = Vector((x * S, (d - U["axis"]) * S, (U["ground"] - (y0 + y1) / 2) * S))
    cam.data.ortho_scale = max(w, y1 - y0) * S
    sc.render.resolution_x, sc.render.resolution_y = int(w * v["zoom"]), int((y1 - y0) * v["zoom"])
    cells = []
    for az in C["dirs"]:
        t = math.radians(az)
        cam.location = c + Vector((math.sin(t), -math.cos(t), 0)) * 5
        cam.rotation_euler = (math.pi / 2, 0, t)
        sc.render.filepath = os.path.join(tempfile.gettempdir(), f"pose_{os.getpid()}.png")
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(sc.render.filepath, check_existing=False)
        cells.append(np.array(im.pixels[:], np.float32).reshape(im.size[1], im.size[0], -1)[..., :3])
        bpy.data.images.remove(im)
    save(path, np.hstack(cells))


if (
    odd := (set(names) - set(C["poses"]))
    | {k for p in C["poses"].values() for k in p.get("limit", {})} - {"skin", "hair"}
    | {k for p in C["poses"].values() for k in p} - {"turn", "limit"}
):
    raise SystemExit(f"知らないポーズか、ポーズの知らない項目がある: {'、'.join(sorted(odd))}")
todo = {n: p for n, p in C["poses"].items() if not names or n in names}
for name in todo:  # 途中で落ちたときに、前の回の画像を見て取り違えないようにする
    save(os.path.join(out, f"{name}.png"), np.tile(np.array([0.9, 0.15, 0.15], np.float32), (120, 480, 1)))
V, N, _ = mesh(C["skin"])
W, _, F = mesh(C["cloth"])
face0, _ = strike(BVHTree.FromPolygons(W.tolist(), F), V, N, range(len(V)), 1)
covered, piece = np.flatnonzero(face0 >= 0), pieces(len(W), F)
H, _, _ = mesh(C["hair"])
sunk, gap0 = inside(tree(C["solid"]), H, range(len(H)))
free = np.flatnonzero(~sunk)
print(f"POSE 休めの姿で服に覆われた肌の頂点 {len(covered)}、体の外にある髪の頂点 {len(free)}")
bad = not len(covered) or not len(free)
for name, p in todo.items():
    for b in rig.pose.bones:
        b.matrix_basis = rest[b.name]
    bpy.context.view_layer.update()
    for t in p["turn"]:
        turn(*t)
    V, N, _ = mesh(C["skin"])
    cloth = tree(C["cloth"])
    lost = covered[~hit(cloth, V, N, 1, covered)[covered]]
    # 服がすぐ裏にある頂点と、近くに服が無くなった頂点。裾のそばで覆いから外れただけの頂点は、どちらにも当たらない
    face, back = strike(cloth, V, N, lost, 20)
    held = (face[lost] >= 0) & (
        back[lost] | (piece[face[lost]] == piece[face0[lost]])
    )  # 前へ出した腕の袖に当たっただけなら、胸は覆われていない
    alone = np.array([cloth.find_nearest(Vector(V[i]), REACH * S)[0] is None for i in lost], bool) & ~held
    out_ = lost[hit(cloth, V, N, -1, lost)[lost] | alone]
    H, _, _ = mesh(C["hair"])
    sunk, gap = inside(tree(C["solid"]), H, free)
    ate = free[(sunk & (np.abs(gap - gap0) > 0.02 * S))[free]]
    lim = p.get("limit", {})
    ng = [k for k, n in (("skin", len(out_)), ("hair", len(ate))) if n > lim.get(k, 1e9)]
    bad |= bool(ng)
    where = lambda P: (
        ""
        if not len(P)
        else " 中心 "
        + str(
            np.round([P[:, 0].mean() / S, P[:, 1].mean() / S + U["axis"], U["ground"] - P[:, 2].mean() / S])
            .astype(int)
            .tolist()
        )
    )
    print(
        f"POSE {name}: 服の外へ出た肌 {len(out_)}{where(V[out_])}、体へ入った髪 {len(ate)}{where(H[ate])} {'不合格 ' + str(ng) if ng else '合格' if lim else ''}"
    )
    shots(os.path.join(out, f"{name}.png"))
if bad:
    raise SystemExit(1)
