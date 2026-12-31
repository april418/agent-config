"""部位ごとに塗り分けた設定画とモデルを重ね、ずれを「足りない・余る・部位が違う」に分けて面積で出す。

    uv run python areas.py 設定画の塗り分け.png モデルの塗り分け.png colors.json --cm-per-px 0.12 --out ずれ.png

2 枚は同じ範囲・同じ大きさで、部位ごとに平らな色で塗る。モデルの側は idcolor.py で色を変えて描く。
colors.json は {"bang_l": [255, 128, 0], "side": [0, 200, 180]} のように部位名と色（RGB）。どれにも遠い色と透明は背景とみなす。
  足りない（青）: 設定画には部位があり、モデルは背景
  余る（赤）    : モデルには部位があり、設定画は背景
  違う（黄）    : 両方に部位があるが、別の部位
輪郭の一致だけを測ると、「違う」は見えない。束の境目のずれはここに出る。
--cm-per-px を付けないと画素数で出す。--limit を付けると、合計がそれを超えたときに終了コード 1 で終わる。
"""

import argparse
import json
import sys

import cv2
import numpy as np


def labels(path, palette, tol):
    im = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if im is None:
        sys.exit(f"読めない: {path}")
    if im.ndim == 2:
        im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
    d = np.linalg.norm(im[..., None, 2::-1].astype(np.float32) - palette, axis=-1)
    lab = np.where(d.min(-1) <= tol, d.argmin(-1), -1)
    if im.shape[2] == 4:
        lab[im[..., 3] < 128] = -1
    return lab


p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument("ref")
p.add_argument("model")
p.add_argument("colors")
p.add_argument("--out", help="ずれを塗った画像")
p.add_argument("--cm-per-px", type=float)
p.add_argument("--tol", type=float, default=60, help="同じ色とみなす RGB の距離")
p.add_argument("--limit", type=float, help="合計の上限（cm2 か画素）")
a = p.parse_args()

with open(a.colors, encoding="utf-8") as f:
    colors = json.load(f)
names, palette = list(colors), np.array(list(colors.values()), np.float32)
r, m = labels(a.ref, palette, a.tol), labels(a.model, palette, a.tol)
if r.shape != m.shape:
    sys.exit(f"大きさが違う: {r.shape[::-1]} と {m.shape[::-1]}")
if (r < 0).all() or (m < 0).all():
    print("判定できない: 片方の絵に、colors.json の色が無い")
    sys.exit(2)

short, extra, swap = (r >= 0) & (m < 0), (r < 0) & (m >= 0), (r >= 0) & (m >= 0) & (r != m)
unit, k = ("cm2", a.cm_per_px**2) if a.cm_per_px else ("px", 1)
print(f"部位  足りない  余る  違う（設定画ではこの部位）  [{unit}]")
for i, name in enumerate(names):
    print(
        f"{name}  {(short & (r == i)).sum() * k:.1f}  {(extra & (m == i)).sum() * k:.1f}  {(swap & (r == i)).sum() * k:.1f}"
    )
total = (short | extra | swap).sum() * k
print(f"合計 {total:.1f} {unit}  足りない {short.sum() * k:.1f}  余る {extra.sum() * k:.1f}  違う {swap.sum() * k:.1f}")
if a.out:
    base = np.where((r >= 0)[..., None], 215, 245).astype(np.uint8).repeat(3, -1)
    for mask, bgr in ((short, (235, 110, 30)), (extra, (60, 60, 230)), (swap, (30, 190, 245))):
        base[mask] = bgr
    cv2.imwrite(a.out, base)
if a.limit is not None and total > a.limit:
    sys.exit(1)
