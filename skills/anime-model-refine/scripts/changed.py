# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "opencv-python-headless"]
# ///
"""直す前と後の描画を比べ、画素の変わった場所を大きい順に並べる。

    uv run changed.py 前のフォルダ 後のフォルダ [--scale 2] [--origin -270 5] [--same]

2 つのフォルダに、同じ名前の描画（方位ごとの全身など）を入れておく。片方にしか無い名前は、終了コード 2 で知らせる。
scale は 1px を何画素で描いたか、origin は画像の左上の座標で、場所を設定画の座標で出すのに使う。
色が over（0〜255。省くと 40、--same のときは 0）より大きく変わった画素を数え、4 画素以内の塊をまとめて、least px² 以上のものだけを出す。
--same を付けると、変わった画素があれば終了コードが 1 になる。形を変えない書き直しを確かめるときに使う。
"""

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np


def load(path):
    im = cv2.imread(str(path), cv2.IMREAD_UNCHANGED).astype(float)
    if im.shape[2] == 4:  # 透明な背景は白とみなす
        im = im[..., :3] * (im[..., 3:] / 255) + 255 - im[..., 3:]
    return im


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("before", type=Path)
    ap.add_argument("after", type=Path)
    ap.add_argument("--scale", type=float, default=1)
    ap.add_argument("--origin", type=float, nargs=2, default=(0, 0))
    ap.add_argument("--over", type=float, help="省くと 40。--same のときは 0")
    ap.add_argument("--least", type=float, default=3)
    ap.add_argument("--top", type=int, default=7)
    ap.add_argument("--same", action="store_true")
    a = ap.parse_args()
    over = a.over if a.over is not None else 0 if a.same else 40
    names = [{p.name for p in d.glob("*.png")} for d in (a.before, a.after)]
    if names[0] != names[1] or not names[0]:
        print("そろっていない画像:", " ".join(sorted(names[0] ^ names[1])) or "画像が無い")
        sys.exit(2)
    total = 0
    for n in sorted(names[0], key=lambda n: (len(n), n)):
        p, q = load(a.before / n), load(a.after / n)
        if p.shape != q.shape:
            print(f"大きさが違う画像: {n} {p.shape[:2]} {q.shape[:2]}")
            sys.exit(2)
        d = np.abs(p - q).max(2) > over
        total += int(d.sum())
        count, label, box, _ = cv2.connectedComponentsWithStats(
            cv2.dilate(d.astype(np.uint8), np.ones((9, 9), np.uint8))
        )
        area = np.bincount(label[d], minlength=count) / a.scale**2
        at = [
            f"{area[i]:.0f}px² x{x / a.scale + a.origin[0]:.0f}〜{(x + w) / a.scale + a.origin[0]:.0f} y{y / a.scale + a.origin[1]:.0f}〜{(y + h) / a.scale + a.origin[1]:.0f}"
            for i in np.argsort(-area)
            if area[i] >= a.least
            for x, y, w, h, _ in [box[i]]
        ]
        print(
            f"{n}: 計 {d.sum() / a.scale**2:.0f}px²  "
            + " | ".join(at[: a.top])
            + (f" | ほか {len(at) - a.top} か所" if len(at) > a.top else "")
        )
    sys.exit(int(a.same and total > 0))


if __name__ == "__main__":
    main()
