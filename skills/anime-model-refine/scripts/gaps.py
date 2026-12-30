# /// script
# requires-python = ">=3.12"
# dependencies = ["opencv-python-headless", "numpy"]
# ///
"""輪郭線の途切れを探す。透明な背景で描いた画像の輪郭を一周し、縁のすぐ内側に線の色が無い所を長い順に並べる。

    uv run gaps.py 描画.png ... [--scale 4] [--dark 95] [--limit 45]
scale は設定画の 1 画素あたりの描画の画素数。dark はこれより暗い画素を線とみなす明るさ（0〜255）。
位置は、画像の左上から数えた設定画の画素で出す。いろいろな向きの描画をまとめて渡すと、斜めでだけ途切れる所も見つかる。
--limit を渡すと、途切れの合計がその値（px）を超えたときに終了コードを 1 にする。
"""

import argparse

import cv2
import numpy as np

p = argparse.ArgumentParser()
p.add_argument("images", nargs="+")
p.add_argument("--scale", type=float, default=4)
p.add_argument("--dark", type=int, default=95)
p.add_argument("--limit", type=float)
a = p.parse_args()
found = []
for path in a.images:
    im = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if im is None or im.shape[2] != 4:
        raise SystemExit(f"{path}: 透明な背景の PNG ではない")
    body = (im[..., 3] > 127).astype(np.uint8)
    if not body.any():
        raise SystemExit(f"{path}: 何も写っていない")
    ink = ((cv2.cvtColor(im[..., :3], cv2.COLOR_BGR2GRAY) < a.dark) & (body > 0)).astype(np.uint8)
    r = 2 * round(a.scale) + 1
    edge = body - cv2.erode(body, np.ones((3, 3), np.uint8))
    bare = ((edge > 0) & (cv2.dilate(ink, np.ones((r, r), np.uint8)) == 0)).astype(np.uint8)
    n, lab, box, _ = cv2.connectedComponentsWithStats(cv2.dilate(bare, np.ones((5, 5), np.uint8)))
    for i in range(1, n):
        size = int(((lab == i) & (bare > 0)).sum()) / a.scale
        if size >= 2.5:
            found.append((size, path, *(round(v / a.scale) for v in box[i][:4])))
found.sort(reverse=True)
print(f"途切れの合計 {sum(f[0] for f in found):.0f}px、{len(found)} か所")
for size, path, x, y, w, h in found:
    print(f"{size:5.0f}px  {path}  x {x} y {y}  {w}x{h}")
if a.limit is not None and sum(f[0] for f in found) > a.limit:
    print(f"不合格: 許す長さは {a.limit:.0f}px")
    raise SystemExit(1)
