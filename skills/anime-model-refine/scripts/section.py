"""組み上がったモデルを部品別に切り、断面の線を並べて描く。

    blender -b 下書き.blend --python-exit-code 1 -P section.py -- gate.json 断面.json y 318 326 334 [--only Sleeve Top] [--box 35 105 535 612]
    uv run python section.py 断面.json 断面.png

線の二重、縞の途切れ、浮いた板のように、部品どうしの離れ方が原因の崩れを探すのに使う。描画では、手前の部品が奥の形を隠す。
y は高さをそろえた水平の断面で、横が X、縦が D（奥行き。上が前）。x は左右の位置をそろえた縦の断面で、横が D、縦が Y。値は設定画の画素の座標で書く。
--box は描く範囲（横の始めと終わり、縦の始めと終わり）、--only は名前にどれかを含む部品だけを切る指定。
部品を 1 つのメッシュにまとめる前の下書きを渡す。輪郭線の殻（Outline_）は切らない。gate.json は unit だけを読む。
"""

import argparse
import json
import sys

try:
    import bpy
except ImportError:
    bpy = None
import numpy as np


def cut(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("config")
    ap.add_argument("out")
    ap.add_argument("axis", choices=("x", "y"))
    ap.add_argument("at", nargs="+", type=float)
    ap.add_argument("--only", nargs="+", default=[""])
    ap.add_argument("--box", nargs=4, type=float)
    a = ap.parse_args(argv)
    with open(a.config, encoding="utf-8") as f:
        u = json.load(f)["unit"]
    k, show = (2, (0, 1)) if a.axis == "y" else (0, (1, 2))  # 座標は (X, D, Y)
    dg, parts = bpy.context.evaluated_depsgraph_get(), {}
    for o in bpy.data.objects:
        if o.type != "MESH" or o.hide_render or o.name.startswith("Outline_") or not any(w in o.name for w in a.only):
            continue
        me = o.evaluated_get(dg).to_mesh()
        me.calc_loop_triangles()
        co, tri = np.empty(len(me.vertices) * 3), np.empty(len(me.loop_triangles) * 3, int)
        me.vertices.foreach_get("co", co)
        me.loop_triangles.foreach_get("vertices", tri)
        M = np.array(o.matrix_world)
        p = (co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]) / u["m_per_px"]
        parts[o.name] = np.stack([p[:, 0], p[:, 1] + u["axis"], u["ground"] - p[:, 2]], 1)[tri.reshape(-1, 3)]
    cuts = []
    for v in a.at:
        seg = {}
        for name, t in parts.items():
            s = t[..., k] - v
            t, s = t[(s > 0).any(1) & (s <= 0).any(1)], s[(s > 0).any(1) & (s <= 0).any(1)]
            if not len(t):
                continue
            # 三角形の 3 辺のうち、面をまたぐ 2 辺との交点を結ぶ
            ends = []
            for i, j in ((0, 1), (1, 2), (2, 0)):
                w = np.where(
                    (s[:, i] > 0) != (s[:, j] > 0), s[:, i] / np.where(s[:, i] == s[:, j], 1, s[:, i] - s[:, j]), np.nan
                )
                ends.append(t[:, i] + (t[:, j] - t[:, i]) * w[:, None])
            e = np.stack(ends, 1)
            seg[name] = e[~np.isnan(e[..., 0])].reshape(-1, 2, 3)[..., list(show)].round(2).tolist()
        cuts.append({"at": v, "parts": seg})
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump({"axis": a.axis, "box": a.box, "cuts": cuts}, f)
    print("SECTION", a.out, {c["at"]: len(c["parts"]) for c in cuts})


def draw(src, out, zoom=9, cols=4):
    import cv2

    with open(src, encoding="utf-8") as f:
        d = json.load(f)
    pts = [np.array(s).reshape(-1, 2) for c in d["cuts"] for s in c["parts"].values()]
    if not pts:
        sys.exit("切った所に部品が無い。値と --only を確かめる")
    lo, hi = np.vstack(pts).min(0) - 3, np.vstack(pts).max(0) + 3
    x0, x1, y0, y1 = d["box"] or (lo[0], hi[0], lo[1], hi[1])
    zoom = min(zoom, 900 / max(x1 - x0, y1 - y0))
    names = sorted({n for c in d["cuts"] for n in c["parts"]})
    hue = np.array([[[i * 180 // max(len(names), 1), 230, 190] for i in range(len(names))]], np.uint8)
    color = {n: tuple(map(int, c)) for n, c in zip(names, cv2.cvtColor(hue, cv2.COLOR_HSV2BGR)[0], strict=True)}
    at = lambda q: tuple(np.round((np.array(q) - [x0, y0]) * zoom * 16).astype(int).tolist())
    w, h, tiles = int((x1 - x0) * zoom), int((y1 - y0) * zoom), []
    for c in d["cuts"]:
        im = np.full((h + 28, w, 3), 255, np.uint8)
        for g in np.arange(np.ceil(x0 / 5) * 5, x1, 5):
            cv2.line(im, at((g, y0)), at((g, y1)), (225, 225, 225), 1, cv2.LINE_AA, 4)
            cv2.putText(im, f"{g:.0f}", (at((g, y0))[0] // 16 + 2, h - 4), 0, 0.36, (120, 120, 120), 1, cv2.LINE_AA)
        for g in np.arange(np.ceil(y0 / 5) * 5, y1, 5):
            cv2.line(im, at((x0, g)), at((x1, g)), (225, 225, 225), 1, cv2.LINE_AA, 4)
            cv2.putText(im, f"{g:.0f}", (2, at((x0, g))[1] // 16 - 2), 0, 0.36, (120, 120, 120), 1, cv2.LINE_AA)
        seen = 0
        for n, s in c["parts"].items():
            q = np.array(s)
            if not ((q >= [x0, y0]) & (q <= [x1, y1])).all(-1).any():
                continue
            for a, b in s:
                cv2.line(im, at(a), at(b), color[n], 2, cv2.LINE_AA, 4)
            seen += 1
            cv2.putText(im, n, (w - 9 * len(n) - 6, 16 * seen), 0, 0.45, color[n], 1, cv2.LINE_AA)
        im[h:] = 255
        cv2.putText(im, f"{d['axis']} = {c['at']:g}", (6, h + 20), 0, 0.6, (0, 0, 0), 1, cv2.LINE_AA)
        tiles.append(cv2.copyMakeBorder(im, 0, 4, 0, 4, cv2.BORDER_CONSTANT, value=(90, 90, 90)))
    cols = min(cols, len(tiles))
    tiles += [np.full_like(tiles[0], 255)] * (-len(tiles) % cols)
    cv2.imwrite(out, np.vstack([np.hstack(tiles[i : i + cols]) for i in range(0, len(tiles), cols)]))
    print("SECTION", out)


if bpy:
    cut(sys.argv[sys.argv.index("--") + 1 :])
else:
    draw(*sys.argv[1:3])
