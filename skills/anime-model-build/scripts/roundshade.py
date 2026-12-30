"""面の端が暗くなる「丸み陰」を、設定画の明るさの比から決め、matcap の画像を書く。

    uv run python roundshade.py --ref 0.80 [--now 0.97] [--start 0.42] --out matcap.png

--ref は設定画の「端の明るさ ÷ 中央の明るさ」、--now は今の描画の同じ値（anime-model-refine の marks.py の tone と同じ測り方）。
筒の幅を 9 等分し、両端の平均を中央で割った値が --ref になる強さ a を逆算する。--start は陰が始まる半径（0〜1）。

    r = √(nx² + (0.55·ny)²)   t = clamp((r − s0) / (1 − s0))   e = t²(3 − 2t)   F = 1 − a·e

F は画面の明るさ（sRGB の値）に掛ける倍率。MToon の matcap は足し算なので、L = F^2.2、m = L の最小値として、
基本色に m を掛け、matcap に L − m を入れる。matcap の色の係数を基本色と同じにすると、単色の材質では「基本色 × L」と等しくなる。
模様のある材質では等しくならないので、模様の明るい所と暗い所の両方を見て確かめる。
"""

import argparse
import sys

import cv2
import numpy as np


def ramp(r, s0):
    t = np.clip((r - s0) / (1 - s0), 0, 1)
    return t * t * (3 - 2 * t)


def edge_mean(s0, a=1.0):
    """筒を正面から見て 9 等分したときの、端の区画と中央の区画の F の平均。"""
    x = (np.arange(9000) + 0.5) / 4500 - 1
    f = (1 - a * ramp(np.abs(x), s0)).reshape(9, -1).mean(axis=1)
    return (f[0] + f[-1]) / 2, f[4]


def solve(ref, now, s0):
    end, mid = edge_mean(s0)  # a = 1 のとき。F は a について 1 次式なので、比の式をそのまま解ける
    e, c, q = 1 - end, 1 - mid, ref / now
    return (1 - q) / (e - q * c)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ref", type=float, required=True)
    ap.add_argument("--now", type=float, default=1.0)
    ap.add_argument("--start", type=float, default=0.42)
    ap.add_argument("--size", type=int, default=512)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    k = solve(a.ref, a.now, a.start)
    if not 0 <= k <= 1:
        sys.exit(f"a = {k:.3f} は 0〜1 に入らない。端が今より明るくなる向きか、--start が大きすぎる")
    y, x = (np.mgrid[0 : a.size, 0 : a.size] + 0.5) / a.size * 2 - 1
    full = np.hypot(x, 0.55 * y)
    scale = np.maximum(np.hypot(x, y), 1)  # 円の外は縁の値で埋める。にじみで黒が入らないようにする
    f = 1 - k * ramp(np.minimum(full / scale, 1), a.start)
    lin = f**2.2
    m = float(lin.min())
    img = np.clip(lin - m, 0, 1)
    srgb = np.where(img <= 0.0031308, img * 12.92, 1.055 * img ** (1 / 2.4) - 0.055)
    if not cv2.imwrite(a.out, np.repeat((srgb * 255).round().astype(np.uint8)[..., None], 3, axis=2)):
        sys.exit(f"{a.out} に書けない")
    end, mid = edge_mean(a.start, k)
    print(f"a {k:.4f}  s0 {a.start}  端/中央 {end / mid * a.now:.4f}  基本色に掛ける m {m:.4f}（線形）")


if __name__ == "__main__":
    main()
