"""面と部品の崩れを数える。まとめる前の下書き（部品が分かれた blend）と、書き出し後の blend の両方に使える。

    blender -b 下書き.blend --python-exit-code 1 -P meshcheck.py -- gate.json [--list] [--key mesh]

gate.json の "mesh" に、部品の名前（* が使える）と許す数を書く。超えると終了コードが 1 になる。
姿の違う書き出しを調べるときは、別の名前の項目に書いて --key で選ぶ。

    {"unit": {"m_per_px": 0.00175, "ground": 983, "axis": 565},
     "mesh": {"skip": ["Outline_*"], "tips": ["Bang*", "SideLock.*"], "near": 2.5, "overlap_faces": 12,
              "hidden": [{"name": "左の目尻", "on": ["Face"], "at": [[38, 199]], "dirs": [114, 122, 130]}],
              "limit": {"nan": 0, "flat": 0, "image": 0, "float": 0, "overlap": 0, "tip": 0, "key_flip": 0, "key_stray": 0, "hidden": 0}}}

- nan 座標が数でない頂点、flat 面積 0 の面、image 中身の無い画像
- float どの部品からも near px より離れた、宙に浮いたかたまり。near を少し超えるだけの離れ方は、置き場所によって見逃す。
  X・Y・Z のどれかの向きに near の 2 倍を超えて離れると、必ず数える。斜めの向きでは、3.5 倍ほどまで見逃すことがある
- overlap 同じ向きのまま 0.03px より近くに重なる、別の部品の面。面がちらつく。外から見えない面と、同じ材質どうしは数えない。
  2 つの面が浅く交わる線の近くでも数面は当てはまるので、overlap_faces 面以下の組は除く。面の粗い部品では、広く重なっても数面にしかならないので 0 に下げる
- tip 毛先が 1 点に集まっていない房。付け根（いちばん上の頂点）から面をたどっていちばん遠い点を毛先とみなし、1px 戻った所の幅が 2.5px を超えるものを数える。
  見るのは房ごとに 1 つの毛先だけなので、先が分かれた部品では、短いほうの毛先は調べない。
  部品をまとめた blend では、房を選べない。調べた房の本数も印字する
- key_flip 表情で裏返る面、key_stray 隣の頂点と離れて 1 つだけ飛ぶ頂点
- hidden 隠れていてほしい点が、向き dirs（正面 0、彼女の左の真横 90、真後ろ 180）から見えてしまう組。点は at（X, 下向きの y）を
  正面から部品 on の面へ当てた所に置く。正面図と側面図だけを合わせると、間の角度で目や内側がのぞく。
  裏面を消した材質は、カメラを向いた面だけを遮るものに数える
"""

import argparse
import fnmatch
import heapq
import json
import math
import sys
from collections import Counter, defaultdict

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

ap = argparse.ArgumentParser()
ap.add_argument("gate")
ap.add_argument("--list", action="store_true", help="見つかった部品の名前と位置も出す")
ap.add_argument("--key", default="mesh", help="gate.json の、設定を読む項目")
a = ap.parse_args(sys.argv[sys.argv.index("--") + 1 :])
with open(a.gate, encoding="utf-8") as f:
    cfg = json.load(f)
U, C = cfg["unit"], cfg[a.key]
S = U["m_per_px"]
KINDS = ("nan", "flat", "image", "float", "overlap", "tip", "key_flip", "key_stray", "hidden")
if odd := (set(C) - {"skip", "near", "overlap_faces", "tips", "hidden", "limit"}) | (
    set(C.get("limit", {})) - set(KINDS)
):
    raise SystemExit(f"{a.gate} の {a.key} に、知らない項目がある: {'、'.join(sorted(odd))}")
match = lambda n, pats: any(fnmatch.fnmatchcase(n, p) for p in pats)
px = lambda v: [round(float(t), 1) for t in (v[0] / S, v[1] / S + U["axis"], U["ground"] - v[2] / S)]
found = defaultdict(list)
objs = [o for o in bpy.data.objects if o.type == "MESH"]
for o in objs:  # 位置・向き・倍率で置いた部品も、実際の場所で測る
    if o.data.users > 1:
        o.data = o.data.copy()
    o.data.transform(o.matrix_world, shape_keys=True)
    if o.matrix_world.determinant() < 0:  # 倍率が負だと、面の表裏が入れ替わる
        o.data.flip_normals()
solid = [o for o in objs if not match(o.name, C.get("skip", ["Outline_*"]))]


def coords(data, n, attr="co"):
    out = np.empty(n * 3, np.float32)
    data.foreach_get(attr, out)
    return out.reshape(-1, 3)


for im in bpy.data.images:
    if im.type != "RENDER_RESULT" and not im.size[0]:
        found["image"].append(im.name)
for o in objs:
    V = coords(o.data.vertices, len(o.data.vertices))
    if not np.isfinite(V).all():
        found["nan"].append(o.name)
    ar = np.empty(len(o.data.polygons), np.float32)
    o.data.polygons.foreach_get("area", ar)
    found["flat"] += [f"{o.name} {px(o.data.polygons[int(i)].center)}" for i in np.flatnonzero(ar < 1e-12)]

# 宙に浮いたかたまり: つながった頂点の集まりを、near px の升目で隣どうしとみなしてまとめる
near = C.get("near", 2.5) * S
label, cells, info = 0, defaultdict(set), []
for o in solid:
    me, n = o.data, len(o.data.vertices)
    root = np.arange(n)
    E = np.empty(len(me.edges) * 2, np.int64)
    me.edges.foreach_get("vertices", E)
    E = E.reshape(-1, 2)
    while True:
        low = np.minimum(root[E[:, 0]], root[E[:, 1]])
        nxt = root.copy()
        np.minimum.at(nxt, E[:, 0], low)
        np.minimum.at(nxt, E[:, 1], low)
        nxt = nxt[nxt]
        if (nxt == root).all():
            break
        root = nxt
    V = coords(me.vertices, n)
    P = np.vstack([V, coords(me.polygons, len(me.polygons), "center")])
    first = np.array([p.vertices[0] for p in me.polygons], int) if len(me.polygons) else np.empty(0, int)
    R = np.concatenate([root, root[first]])
    for r in np.unique(root):
        for c in set(map(tuple, np.floor(P[R == r] / near).astype(int))):
            cells[c].add(label)
        info.append((o.name, V[root == r].mean(0), int((root == r).sum())))
        label += 1
up = list(range(label))


def top(i):
    while up[i] != i:
        up[i] = up[up[i]]
        i = up[i]
    return i


step = [(x, y, z) for x in (0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1)]
for c, ids in cells.items():
    ids = sorted(ids)
    for i in ids[1:]:
        up[top(i)] = top(ids[0])
    for d in step:
        for i in cells.get((c[0] + d[0], c[1] + d[1], c[2] + d[2]), ()):
            up[top(i)] = top(ids[0])
size = Counter()
for i, (_, _, n) in enumerate(info):
    size[top(i)] += n
main = size.most_common(1)[0][0]
found["float"] = [f"{info[i][0]} {px(info[i][1])} {info[i][2]}頂点" for i in range(label) if top(i) != main]

# 同じ向きの面の重なり
verts, faces, owner, mat = [], [], [], []
for o in solid:
    n = len(verts)
    verts += [v.co for v in o.data.vertices]
    faces += [[n + i for i in p.vertices] for p in o.data.polygons]
    owner += [o.name] * len(o.data.polygons)
    mat += [o.data.materials[p.material_index].name if o.data.materials else "" for p in o.data.polygons]
tree = BVHTree.FromPolygons(verts, faces)
pairs = Counter()
for k, f in enumerate(faces):
    if len(f) < 3:
        continue
    c = sum((verts[i] for i in f), Vector()) / len(f)
    n = (verts[f[1]] - verts[f[0]]).cross(verts[f[-1]] - verts[f[0]])
    if n.length < 1e-14:
        continue
    n.normalize()
    if tree.ray_cast(c + n * 0.05 * S, n, 6 * S)[3] is not None:
        continue
    for _, nr, j, _ in tree.find_nearest_range(c, 0.03 * S):
        if owner[j] != owner[k] and mat[j] != mat[k] and nr.dot(n) > 0.98:
            pairs[tuple(sorted((owner[j], owner[k])))] += 1
            break
found["overlap"] = [f"{x} と {y} {n}面" for (x, y), n in pairs.most_common() if n > C.get("overlap_faces", 12)]

# 隠れていてほしい点。点からカメラへ光線を伸ばし、途中で遮る面を探す
cull = {m.name: m.use_backface_culling for m in bpy.data.materials}


def front(o, x, y):
    """正面から見える、部品 o の面の点。裏を向いて消える輪郭線の殻は飛ばす。"""
    t = BVHTree.FromPolygons([v.co for v in o.data.vertices], [p.vertices for p in o.data.polygons])
    at, way = Vector((x * S, -1000 * S, (U["ground"] - y) * S)), Vector((0, 1, 0))
    while (h := t.ray_cast(at, way))[0] is not None:
        if h[1].dot(way) < 0 or not cull.get(o.data.materials[o.data.polygons[h[2]].material_index].name):
            return h[0]
        at = h[0] + way * 0.01 * S
    return None


for q in C.get("hidden", []):
    for x, y in q["at"]:
        hits = [p for o in solid if match(o.name, q["on"]) and (p := front(o, x, y)) is not None]
        if not hits:
            found["hidden"].append(f"{q['name']} ({x}, {y}) に面が無い")
            continue
        for az in q["dirs"]:
            way = Vector((math.sin(math.radians(az)), -math.cos(math.radians(az)), 0))
            at = min(hits, key=lambda p: p.y) + way * 0.4 * S
            while True:
                hit, nr, j, _ = tree.ray_cast(at, way)
                if hit is None:
                    found["hidden"].append(f"{q['name']} ({x}, {y}) 向き {az} 度")
                    break
                if nr.dot(way) > 0 or not cull.get(mat[j]):
                    break
                at = hit + way * 0.01 * S

# 毛先
locks = [o for o in objs if match(o.name, C.get("tips", []))]
for o in locks:
    if len(o.data.vertices):
        V = coords(o.data.vertices, len(o.data.vertices))
        E = np.empty(len(o.data.edges) * 2, np.int64)
        o.data.edges.foreach_get("vertices", E)
        E = E.reshape(-1, 2)
        link = defaultdict(list)
        for i, j, w in zip(*E.T.tolist(), np.linalg.norm(V[E[:, 0]] - V[E[:, 1]], axis=1).tolist(), strict=True):
            link[i].append((j, w))
            link[j].append((i, w))

        def reach(at, link=link):
            """頂点 at から、面の辺をたどった道のり。"""
            far, heap = {}, [(0.0, at)]
            while heap:
                w, i = heapq.heappop(heap)
                if i not in far:
                    far[i] = w
                    for j, e in link[i]:
                        heapq.heappush(heap, (w + e, j))
            return far

        far = reach(int(V[:, 2].argmax()))
        end = max(far, key=far.get)
        # 近すぎると、平らに切れた先に並ぶ頂点が混ざり、切る面が斜めになって角だけを測る
        # 付け根からの道のりで選ぶと、毛先が 2 つ以上ある部品で、隣の毛先の頂点が混ざる
        ring = [i for i, w in reach(end).items() if 12 * S < w < 40 * S]
        if not ring:
            found["tip"].append(f"{o.name} 測れない（毛先から 12〜40px 戻った所に頂点が無い）")
            continue
        way = V[ring].mean(0) - V[end]
        way /= np.linalg.norm(way)
        h = (V - V[end]) @ way - S  # 毛先から 1px 戻った面までの符号付きの距離
        cut = h[E[:, 0]] * h[E[:, 1]] < 0
        i, j = E[cut].T
        Q = V[i] + (V[j] - V[i]) * (h[i] / (h[i] - h[j]))[:, None]
        Q = Q[np.linalg.norm(Q - V[end], axis=1) < 8 * S]
        wide = max((np.linalg.norm(Q - q, axis=1).max() for q in Q), default=0) / S
        if wide > 2.5:
            found["tip"].append(f"{o.name} {px(V[end])} 幅{wide:.1f}px")

# 表情
for o in objs:
    if not o.data.shape_keys:
        continue
    keys = o.data.shape_keys.key_blocks
    n = len(o.data.vertices)
    base = coords(keys[0].data, n)
    E = np.empty(len(o.data.edges) * 2, np.int64)
    o.data.edges.foreach_get("vertices", E)
    E = E.reshape(-1, 2)
    tri = np.array(
        [
            (p.vertices[0], p.vertices[i], p.vertices[i + 1])
            for p in o.data.polygons
            for i in range(1, len(p.vertices) - 1)
        ]
    )
    normal = lambda P, t=tri: np.cross(P[t[:, 1]] - P[t[:, 0]], P[t[:, 2]] - P[t[:, 0]])
    n0 = normal(base)
    for k in keys[1:]:
        P = coords(k.data, n)
        flip = ((normal(P) * n0).sum(1) < 0) & (np.linalg.norm(n0, axis=1) > 1e-12)
        if flip.any():
            found["key_flip"].append(f"{o.name}/{k.name} {int(flip.sum())}面")
        move = P - base
        jump = np.linalg.norm(move[E[:, 0]] - move[E[:, 1]], axis=1) > 3 * np.maximum(
            np.linalg.norm(base[E[:, 0]] - base[E[:, 1]], axis=1), S
        )
        lone = np.bincount(E[jump].ravel(), minlength=n) == np.maximum(np.bincount(E.ravel(), minlength=n), 1)
        if lone.any():
            found["key_stray"].append(f"{o.name}/{k.name} {int(lone.sum())}頂点")

bad = False
for k in KINDS:
    lim = C.get("limit", {}).get(k)
    ng = lim is not None and len(found[k]) > lim
    bad |= ng
    print(
        f"MESH {k}: {len(found[k])}"
        + (f"（許す数 {lim}）" if lim is not None else "")
        + (f" 調べた房 {len(locks)} 本" if k == "tip" else "")
        + (" 不合格" if ng else "")
    )
    for line in found[k][:40] if a.list or ng else []:
        print("MESH    ", line)
if bad:
    raise SystemExit(1)
