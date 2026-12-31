# /// script
# requires-python = ">=3.12"
# dependencies = ["opencv-python-headless", "numpy"]
# ///
"""色の合わない所と、片方にしか無い線を、大きいものから順に、設定画とモデルを並べた絵にする。

    uv run blobs.py views.json --out 出力先 [--min 14] [--top 60]

views.json は compare.py と同じもの。輪郭のずれに接する所と、線がずれただけの幅の細い所は除く。どちらも bound.py と線の一致で見る。
min は並べる塊の最小の面積（設定画の画素）、top は絵に並べる数。
線は、体の内側で、相手の線から 3 画素より離れたものだけを拾う。lines_missing.png は設定画にだけある線、lines_extra.png はモデルにだけある線で、
print にも長い順に出す。
あわせて、モデルで 1 色に塗った所ごとに設定画の同じ画素の色の中央値を取り、色差が 1.5 を超える塗りを出す。
"""

import argparse
import json
from pathlib import Path

import compare
import cv2
import numpy as np

p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument("views")
p.add_argument("--out", required=True)
p.add_argument("--min", type=float, default=14)
p.add_argument("--top", type=int, default=60)
a = p.parse_args()
cfg = json.loads(Path(a.views).read_text())
s, out = int(cfg.get("scale", 3)), Path(a.out)
out.mkdir(parents=True, exist_ok=True)
grow = lambda m: cv2.dilate(m.astype(np.uint8), np.ones((2 * s + 1,) * 2, np.uint8)) > 0
to_lab = lambda c: cv2.cvtColor(np.float32(c).reshape(1, 1, 3) / 255, cv2.COLOR_BGR2LAB)[0, 0]
found, pictures, tones, strokes = [], {}, {}, {"missing": [], "extra": []}
for v in cfg["views"]:
    name, box = v["name"], v["box"]
    ref = compare.crop(compare.load(v["ref"])[0], box, s)
    model, alpha = compare.load(v["render"])
    if alpha is None:
        raise SystemExit(f"{v['render']}: 透明な背景の PNG ではない")
    model, alpha = [cv2.resize(i, ref.shape[1::-1], interpolation=cv2.INTER_AREA) for i in (model, alpha)]
    keep = np.ones(ref.shape[:2], bool)
    for x0, y0, x1, y1 in v.get("ignore", ()):
        keep[
            round((y0 - box[1]) * s) : round((y1 - box[1]) * s), round((x0 - box[0]) * s) : round((x1 - box[0]) * s)
        ] = False
    sr = compare.silhouette(ref, box, s, v.get("guides", ())) > 0
    sm = compare.fill_like(alpha > 127, sr)
    ref[~keep] = model[~keep] = 255
    sr, sm = sr & keep, sm & keep
    pictures[name] = ref, model, box
    d = compare.differ(ref, model, (grow(sr) | grow(sm)) & keep, s) & ~grow(sr != sm)
    d = cv2.morphologyEx(
        d.astype(np.uint8), cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (round(2.7 * s),) * 2)
    )
    n, _, st, _ = cv2.connectedComponentsWithStats(d)
    found += [
        (st[i][4] / s**2, name, box[0] + st[i][0] / s, box[1] + st[i][1] / s, st[i][2] / s, st[i][3] / s)
        for i in range(1, n)
        if st[i][4] >= a.min * s * s
    ]
    inside = cv2.erode((sr & sm).astype(np.uint8), np.ones((4 * s + 1,) * 2, np.uint8)) > 0
    er, em = [compare.edges(i) & keep & inside for i in (ref, model)]
    for kind, mine, other in (("missing", er, compare.edges(model) & keep), ("extra", em, compare.edges(ref) & keep)):
        lone = mine & (compare.dist(other) > 3.2 * s)
        n, label, st, _ = cv2.connectedComponentsWithStats(
            cv2.dilate(lone.astype(np.uint8), np.ones((2 * s + 1,) * 2, np.uint8))
        )
        length = np.bincount(label[lone], minlength=n) / s
        strokes[kind] += [
            (length[i], name, box[0] + st[i][0] / s, box[1] + st[i][1] / s, st[i][2] / s, st[i][3] / s)
            for i in range(1, n)
            if length[i] > 9
        ]
        print(
            f"{name} 内側の線 {mine.sum() / s:.0f}px のうち、{'モデル' if kind == 'missing' else '設定画'}に無い線 {lone.sum() / s:.0f}px"
        )
    # 1 色に塗った所だけで比べる。位置のずれで隣の部品の色を拾った画素は、色が大きく違うので除く
    q = (model // 4).astype(int) @ [4096, 64, 1]
    even = (cv2.erode((sr & sm).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0) & np.all(
        [q == np.roll(q, t, (0, 1)) for t in ((0, 4), (4, 0), (0, -4), (-4, 0))], 0
    )
    for key, count in zip(*np.unique(q[even], return_counts=True)):
        if count >= 120 * s * s:
            w = even & (q == key)
            mine, theirs = np.median(model[w], 0), ref[w]
            near = np.linalg.norm(theirs.astype(int) - mine, axis=1) < 70
            if near.mean() > 0.5:
                other = np.median(theirs[near], 0)
                tones.setdefault(tuple(int(c) for c in mine[::-1]), []).append(
                    (name, tuple(int(c) for c in other[::-1]), float(np.linalg.norm(to_lab(mine) - to_lab(other))))
                )


def sheet(rows, unit, path):
    """大きい順に、番号・図・位置・大きさを出し、上に設定画、下にモデルを並べた絵を書く。"""
    tiles = []
    for i, (size, name, x, y, w, h) in enumerate(sorted(rows, reverse=True)):
        print(f"{i:3} {size:5.0f}{unit}  {name} x={x:.0f} y={y:.0f}  {w:.0f}×{h:.0f}")
        if i >= a.top:
            continue
        ref, model, box = pictures[name]
        r = max(w, h) / 2 + 9
        m = round(2 * r * s)
        cut = [round((c - r - o) * s) + m for c, o in ((x + w / 2, box[0]), (y + h / 2, box[1]))]
        pair = [
            cv2.resize(
                cv2.copyMakeBorder(im, m, m, m, m, cv2.BORDER_CONSTANT, value=(255,) * 3)[
                    cut[1] : cut[1] + m, cut[0] : cut[0] + m
                ],
                (200, 200),
                interpolation=cv2.INTER_CUBIC,
            )
            for im in (ref, model)
        ]
        head = np.full((22, 200, 3), 255, np.uint8)
        cv2.putText(head, f"{i} {name} {x:.0f},{y:.0f} {size:.0f}", (2, 16), 0, 0.48, (0, 0, 0), 1)
        tiles.append(cv2.copyMakeBorder(np.vstack([head, *pair]), 0, 4, 0, 4, cv2.BORDER_CONSTANT, value=(180,) * 3))
    if tiles:
        tiles += [np.full_like(tiles[0], 255)] * (-len(tiles) % 12)
        cv2.imwrite(str(path), np.vstack([np.hstack(tiles[i : i + 12]) for i in range(0, len(tiles), 12)]))


print(f"色の塊 {len(found)} 個  合計 {sum(q[0] for q in found):.0f}px²")
sheet(found, "px²", out / "blobs.png")
print("設定画にだけある線")
sheet(strokes["missing"], "px", out / "lines_missing.png")
print("モデルにだけある線")
sheet(strokes["extra"], "px", out / "lines_extra.png")
for mine, rows in sorted(tones.items(), key=lambda t: -max(r[2] for r in t[1])):
    if max(r[2] for r in rows) > 1.5:
        print("色 #" + bytes(mine).hex(), " / ".join(f"{n} → #{bytes(c).hex()} 色差 {e:.1f}" for n, c, e in rows))
