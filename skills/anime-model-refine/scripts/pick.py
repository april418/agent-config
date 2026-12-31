"""モデルの目印の位置を 3 次元で取り、limit.py に渡す表に足す。

    blender -b 下書き.blend --python-exit-code 1 -P pick.py -- points.json 出力.json

points.json は limit.py と同じもので、次の項目も読む。
  "unit": {"m_per_px": 0.00175, "ground": 984, "axis": 565}   設定画の 1 画素の長さ（m）、地面の y、奥行きの原点の x
  "center": [239.33, 0.33]                                       描画で正面図と重ねている原点。views.json の、正面図の zero と同じ値で、数 1 つでもよい
  "on": {"iris": ["Face", "Head"], "chk": ["Cheek*"]}            目印ごとの、当てる部品の名前（* が使える）。末尾の R・L は省ける。空にすると取らない

正面図の目印の所へ正面から光線を当て、名前を挙げた部品のうち、いちばん手前の面の奥行きを取る。ほかの部品に隠れていてもよい。
裏面を消した材質の、裏を向いた面は飛ばす。毛先のように細い所では外れるので、当たるまで 8px 上、横 3px までずらして探す。
"""

import fnmatch
import json
import sys

import bpy
from mathutils import Vector

src, out = sys.argv[sys.argv.index("--") + 1 :]
with open(src, encoding="utf-8") as f:
    c = json.load(f)
S, ground, axis = (c["unit"][k] for k in ("m_per_px", "ground", "axis"))
near = Vector((0, -1, 0))
objs = [(o, o.matrix_world.inverted()) for o in bpy.data.objects if o.type == "MESH" and not o.hide_render]


def hit(x, y, names):
    """正面の画面の (x, y) にある、名前が names に当たる部品の面の奥行き。"""
    eye, best = Vector((x * S, 0, (ground - y) * S)) + near * 3, None
    for o, m in objs:
        if not any(fnmatch.fnmatchcase(o.name, n) for n in names):
            continue
        at, way = m @ eye, (m.to_3x3() @ -near).normalized()
        while (q := o.ray_cast(at, way))[0]:
            _, p, n, i = q
            mat = o.data.materials[o.data.polygons[i].material_index] if o.data.materials else None
            if n.dot(way) < 0 or not (mat and mat.use_backface_culling):
                d = (o.matrix_world @ p).y / S + axis
                best = d if best is None else min(best, d)
                break
            at = p + way * 1e-5
    return best


cx, cy = c["center"] if isinstance(c["center"], list) else (c["center"], 0)
c["model"] = {}
for k, (x, y) in c["front"].items():
    names = c["on"].get(k, c["on"].get(k[:-1] if k[-1] in "RL" else k, ["*"]))
    if not names:
        continue
    x, y = x + 0.5 - cx, y + 0.5 - cy
    for dy, dx in sorted(
        ((-a / 2, b * 0.4) for a in range(17) for b in range(-8, 9)), key=lambda q: q[0] ** 2 + q[1] ** 2
    ):
        d = hit(x + dx, y + dy, names)
        if d is not None:
            c["model"][k] = [round(x + dx, 2), round(d, 2), round(y + dy, 2)]
            break
    else:
        print(f"PICK {k}: {names} の面が近くに無い")
with open(out, "w", encoding="utf-8") as f:
    json.dump(c, f, ensure_ascii=False)
print(f"PICK {len(c['model'])} / {len(c['front'])} 点")
