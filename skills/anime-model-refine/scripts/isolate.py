"""部品を選んで、向きを変えて並べた 1 枚の画像を書く。上に載った部品に隠れて見えない崩れを探すのに使う。

    blender -b 下書き.blend --python-exit-code 1 -P isolate.py -- 設定.json 出力フォルダ [画像の名前 ...]

設定の例。座標はどれも設定画の画素で、at は [左右, 前後]、y は [上, 下]、dirs は [方位角, 見上げる角度]。

    {"unit": {"m_per_px": 0.00175, "ground": 983, "axis": 565},
     "sheets": {"head": {"at": [0, 565], "y": [100, 260], "width": 170, "zoom": 2, "dirs": [[0, 0], [45, 0], [90, 0], [0, 70]],
                         "rows": [{"hide": ["Helmet*", "Hair*"]},
                                  {"show": ["Face*", "Head*"], "mode": "normal"},
                                  {"show": ["Bang*"], "behind": ["Face*", "Head*"], "mode": "gap", "max": 12}]}}}

- show と hide は部品の名前（* が使える）。輪郭線の "Outline_..." は元の部品と一緒に扱う
- mode は color（そのまま）、clay（灰色の粘土）、normal（面の向きの色）、gap（show の部品と behind の部品のすき間）
- 行に "expr": "joy" のように書くと、その名前のシェイプキーを 1 にして描く。表情ごとの行と dirs の向きで、表情 × 向きの一覧になる
- 行に "dirs" を書くと、その行だけ向きを替える。画像の側の dirs も省かずに書く
- gap の色は、青がすき間 0、赤が max 以上。behind が手前に 2px 未満だけ出ている所は桃色で、突き抜けの候補になる。桃色の画素数は印字する
部品を少ないメッシュにまとめた書き出し後の blend では選べないので、まとめる前の下書きを渡す。
"""

import fnmatch
import json
import math
import os
import sys
import tempfile

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

argv = sys.argv[sys.argv.index("--") + 1 :]
out, names = argv[1], argv[2:]
with open(argv[0], encoding="utf-8") as f:
    cfg = json.load(f)
U = cfg["unit"]
S, GROUND, AXIS = U["m_per_px"], U["ground"], U["axis"]
os.makedirs(out, exist_ok=True)
scene = bpy.context.scene
cam = bpy.data.objects.new("IsolateCam", bpy.data.cameras.new("IsolateCam"))
scene.collection.objects.link(cam)
scene.camera, cam.data.type = cam, "ORTHO"
scene.render.film_transparent = False
scene.render.image_settings.color_mode = "RGB"
engine = scene.render.engine
if scene.world and scene.world.node_tree and "Background" in scene.world.node_tree.nodes:
    scene.world.node_tree.nodes["Background"].inputs[0].default_value = (1, 1, 1, 1)
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
hidden = {o: o.hide_render for o in meshes}


def picked(name, patterns):
    name = name.removeprefix("Outline_")
    return any(fnmatch.fnmatchcase(name, p) for p in patterns)


def frame(sheet, az, el):
    """カメラの右・上・奥の向きと、中心の世界座標。"""
    a, e = math.radians(az), math.radians(el)
    right = Vector((math.cos(a), math.sin(a), 0))
    toward = Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), -math.sin(e)))
    (x, d), (y0, y1) = sheet["at"], sheet["y"]
    return right, toward.cross(right), toward, Vector((x * S, (d - AXIS) * S, (GROUND - (y0 + y1) / 2) * S))


def shot(sheet, row, az, el):
    right, up, toward, center = frame(sheet, az, el)
    w, h, k = sheet["width"], sheet["y"][1] - sheet["y"][0], sheet.get("zoom", 3)
    if row.get("mode") == "gap":
        return gap(row, right, up, toward, center, w, h, k)
    mode = row.get("mode", "color")
    for o in meshes:
        for key in o.data.shape_keys.key_blocks[1:] if o.data.shape_keys else []:
            key.value = float(key.name == row.get("expr"))
    for o in meshes:
        on = picked(o.name, row.get("show", ["*"])) and not picked(o.name, row.get("hide", []))
        o.hide_render = hidden[o] or not on or (mode != "color" and o.name.startswith("Outline_"))
    cam.location = center + toward * 5
    cam.rotation_euler = (math.pi / 2 + math.radians(el), 0, math.radians(az))
    cam.data.ortho_scale = max(w, h) * S
    scene.render.resolution_x, scene.render.resolution_y = int(w * k), int(h * k)
    scene.render.engine = engine
    if mode != "color":
        scene.render.engine = "BLENDER_WORKBENCH"
        sh = scene.display.shading
        sh.light, sh.color_type, sh.single_color = "MATCAP", "SINGLE", (0.8, 0.8, 0.8)
        sh.studio_light = "check_normal+y.exr" if mode == "normal" else "clay_studio.exr"
        sh.show_cavity = mode == "clay"
        sh.background_type, sh.background_color = "VIEWPORT", (1, 1, 1)
    path = os.path.join(tempfile.gettempdir(), f"isolate_{os.getpid()}.png")
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    im = bpy.data.images.load(path, check_existing=False)
    px = np.array(im.pixels[:], np.float32).reshape(im.size[1], im.size[0], -1)[::-1, :, :3]
    bpy.data.images.remove(im)
    return px


def tree(patterns):
    verts, faces = [], []
    dg = bpy.context.evaluated_depsgraph_get()
    for o in meshes:
        if o.name.startswith("Outline_") or hidden[o] or not picked(o.name, patterns):
            continue
        me = o.evaluated_get(dg).data
        n = len(verts)
        verts += [o.matrix_world @ v.co for v in me.vertices]
        faces += [[n + i for i in p.vertices] for p in me.polygons]
    if not faces:
        raise SystemExit(f"部品が見つからない: {patterns}")
    return BVHTree.FromPolygons(verts, faces)


trees = {}


def gap(row, right, up, toward, center, w, h, k):
    a, b = (
        trees.setdefault(json.dumps(p), tree(p)) if json.dumps(p) not in trees else trees[json.dumps(p)]
        for p in (row["show"], row["behind"])
    )
    img = np.ones((int(h * k), int(w * k), 3), np.float32)
    top, poke = row.get("max", 12), 0
    for i in range(img.shape[0]):
        for j in range(img.shape[1]):
            o = center + right * ((j + 0.5) / k - w / 2) * S - up * ((i + 0.5) / k - h / 2) * S + toward * 5
            da, db = a.ray_cast(o, -toward)[3], b.ray_cast(o, -toward)[3]
            if da is None:
                img[i, j] = 1 if db is None else 0.8
            elif db is None:
                img[i, j] = (0.35, 0.35, 0.35)
            else:
                g = (db - da) / S
                if g < 0:
                    img[i, j] = (1, 0.2, 0.8) if g > -2 else 0.8
                    poke += g > -2
                else:
                    t = min(g / top, 1)
                    img[i, j] = np.clip(
                        [4 * t - 1.5 if t < 0.75 else 4.5 - 4 * t, 1.5 - abs(4 * t - 2), 1.5 - 4 * t + 1], 0, 1
                    )
    print(f"GAP {row['show']} の手前に {row['behind']} が 2px 未満だけ出た画素: {poke / k / k:.0f}px²")
    return img


def save(path, px):
    im = bpy.data.images.new("sheet", px.shape[1], px.shape[0])
    im.pixels.foreach_set(np.dstack([px, np.ones(px.shape[:2])])[::-1].astype(np.float32).ravel())
    im.filepath_raw, im.file_format = os.path.abspath(path), "PNG"
    im.save()


todo = {n: s for n, s in cfg["sheets"].items() if not names or n in names}
for name in todo:  # 途中で落ちたときに、前の回の画像を見て取り違えないようにする
    save(os.path.join(out, f"{name}.png"), np.tile(np.array([0.9, 0.15, 0.15], np.float32), (120, 480, 1)))
for name, sheet in todo.items():
    line = lambda n: np.tile(np.array([1, 0, 0], np.float32), (n, 4, 1))
    rows = []
    for row in sheet["rows"]:
        cells = [shot(sheet, row, *d) for d in row.get("dirs", sheet["dirs"])]
        rows.append(np.hstack([c for cell in cells for c in (cell, line(cell.shape[0]))]))
    wide = max(r.shape[1] for r in rows)
    rows = [np.hstack([r, np.ones((r.shape[0], wide - r.shape[1], 3), np.float32)]) for r in rows]
    bar = np.tile(np.array([1, 0, 0], np.float32), (4, wide, 1))
    save(os.path.join(out, f"{name}.png"), np.vstack([x for r in rows for x in (r, bar)]))
    print("SHEET", os.path.join(out, f"{name}.png"))
