"""描画の 1 点に重なっている部品を、手前から順に出す。

    blender -b 下書き.blend --python-exit-code 1 -P probe.py -- gate.json 方位角 h y [h y ...] [--crop x0 y0 倍率] [--show 4]

覚えの無い線や筋が、どの部品のものかを調べるのに使う。先頭が、その点に見えている部品になる。
2 つ目との奥行きの差が小さければ、面どうしが交わって境目が荒れる所だと分かる。
h は画面の横の位置（正面なら X）、y は下向きの高さで、どちらも設定画の画素で書く。方位角は正面 0、彼女の左の真横 90、真後ろ 180。
拡大した絵の画素で読んだ点は、その絵の左上の h と y、拡大の倍率を --crop に渡すと、画素のまま書ける。
部品を 1 つのメッシュにまとめる前の下書きを渡す。裏面を描かない材質の面は、その向きから描かれるものだけを数える。gate.json は unit だけを読む。
"""

import argparse
import json
import math
import sys

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

ap = argparse.ArgumentParser()
ap.add_argument("config")
ap.add_argument("az", type=float)
ap.add_argument("points", nargs="+", type=float)
ap.add_argument("--crop", nargs=3, type=float, default=(0, 0, 1))
ap.add_argument("--show", type=int, default=4)
a = ap.parse_args(sys.argv[sys.argv.index("--") + 1 :])
with open(a.config, encoding="utf-8") as f:
    unit = json.load(f)["unit"]
S, far = unit["m_per_px"], 1000
if len(a.points) % 2:
    sys.exit("点は h と y の組で書く")

parts, dg = [], bpy.context.evaluated_depsgraph_get()
for o in bpy.data.objects:
    if o.type != "MESH" or o.hide_render:
        continue
    me = o.evaluated_get(dg).to_mesh()
    if len(me.polygons):
        tree = BVHTree.FromPolygons(
            [o.matrix_world @ v.co for v in me.vertices], [tuple(p.vertices) for p in me.polygons]
        )
        cull = [m is not None and m.use_backface_culling for m in o.data.materials] or [False]
        parts.append((o.name, tree, [cull[min(p.material_index, len(cull) - 1)] for p in me.polygons]))

t = math.radians(a.az)
way = Vector((-math.sin(t), math.cos(t), 0))  # 見る向き
x0, y0, zoom = a.crop
for px, py in zip(a.points[::2], a.points[1::2], strict=True):
    h, y = x0 + px / zoom, y0 + py / zoom
    start, hits = Vector((h * math.cos(t), h * math.sin(t), unit["ground"] - y)) * S - way * far * S, []
    for name, tree, cull in parts:
        p = start.copy()
        while (q := tree.ray_cast(p, way))[0] is not None:
            if not cull[q[2]] or q[1].dot(way) < 0:
                hits.append(((q[0] - start).length / S - far, name, q[0]))
            p = q[0] + way * 1e-5
    hits.sort(key=lambda v: v[0])
    print(
        f"PROBE h={h:.1f} y={y:.1f}:",
        " > ".join(
            f"{n}（奥行き {d:.1f}、X={p.x / S:.1f} D={p.y / S + unit['axis']:.1f}）" for d, n, p in hits[: a.show]
        )
        or "何も無い",
    )
