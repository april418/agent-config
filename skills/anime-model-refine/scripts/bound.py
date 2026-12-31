# /// script
# requires-python = ">=3.12"
# dependencies = ["opencv-python-headless", "numpy"]
# ///
"""輪郭の食い違いのうち、どれだけが設定画どうしの差なのかを部位ごとに出す。

    uv run bound.py views.json --front front --back back [--side left] [--band 頭:0:205 ...] [--out map.png]

views.json は compare.py と同じもの。front と back は図の名前。左右に裏返す軸は、設定画では体の中心（views.json の axis）、描画ではモデルの原点（zero）に置く。front:239.5 のように書けば、設定画の軸にその数を使う。描画は透明な背景で作っておく。
真後ろの輪郭は真正面を裏返した形になる。そこで正面図・背面図と、それぞれを裏返した 4 枚を重ね、画素ごとに少数側の枚数を数える。
この和が、左右対称の 1 つの形で届く食い違いの下限になる。左右対称でない部品（垂れたホースなど）のある所では、目安にとどまる。
side に真横の図を渡すと、輪郭の食い違いを大きい順に出す。前後の位置は正面と背面の輪郭に影響しないので、ここに残る差は動かして試せる。
"""

import argparse
import json
from pathlib import Path

import compare
import cv2
import numpy as np

p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument("views")
p.add_argument("--front", required=True)
p.add_argument("--back", required=True)
p.add_argument("--side")
p.add_argument("--band", action="append", default=[], help="名前:y の上端:y の下端")
p.add_argument("--out")
a = p.parse_args()
cfg = json.loads(Path(a.views).read_text())
s = int(cfg.get("scale", 3))
U = 2 * s  # 輪郭を重ねる細かさ（設定画の 1 画素あたり）


def masks(name):
    """設定画とモデルの輪郭の中身と、写した範囲。"""
    v = next(q for q in cfg["views"] if q["name"] == name)
    ref = compare.crop(compare.load(v["ref"])[0], v["box"], s)
    sr = compare.silhouette(ref, v["box"], s, v.get("guides", ())) > 0
    alpha = compare.load(v["render"])[1]
    if alpha is None:
        raise SystemExit(f"{v['render']}: 透明な背景の PNG ではない")
    sm = compare.fill_like(cv2.resize(alpha, ref.shape[1::-1], interpolation=cv2.INTER_AREA) > 127, sr)
    return sr, sm, v


def centered(arg):
    """設定画とモデルの輪郭を、それぞれの軸が中央に来るように置き直す。軸が画素の途中にあってもずれないよう、倍の細かさにする。"""
    name, _, cx = arg.partition(":")
    sr, sm, v = masks(name)
    cx = cx or v.get("axis")
    if cx is None:
        raise SystemExit(f"{name}: 体の中心が無い。views.json の axis に書くか、{name}:239.5 のように渡す")
    x0, y0, x1, _ = v["box"]
    mid = [float(cx), compare.origin(v)[0] if "zero" in v else float(cx)]
    w, out = round(max(max(c - x0, x1 - c) for c in mid) * U), []
    for m, c in zip((sr, sm), mid, strict=True):
        k = round((c - x0) * U)
        out.append(
            cv2.copyMakeBorder(np.repeat(np.repeat(m.astype(np.uint8), 2, 0), 2, 1), 0, 0, w, w, cv2.BORDER_CONSTANT)[
                :, k : k + 2 * w
            ]
        )
    return out, y0


(f, mf), y0 = centered(a.front)
(b, mb), y1 = centered(a.back)
if y0 != y1:
    raise SystemExit("正面と背面の box は、上端の y をそろえる")
h, w = max(f.shape[0], b.shape[0]), max(f.shape[1], b.shape[1])
f, mf, b, mb = [
    cv2.copyMakeBorder(m, 0, h - m.shape[0], (w - m.shape[1]) // 2, (w - m.shape[1]) // 2, cv2.BORDER_CONSTANT)
    for m in (f, mf, b, mb)
]
ref, model = [[m, m[:, ::-1], n[:, ::-1], n] for m, n in ((f, b), (mf, mb))]
count = np.sum(ref, 0, dtype=int)
same = (mf & mb[:, ::-1]).sum() / (
    mf | mb[:, ::-1]
).sum()  # 真後ろの輪郭は真正面を裏返した形なので、中心が合っていれば 1 に近い
print(
    f"モデルの正面と裏返した背面の重なり {same:.3f}"
    + (
        "。0.98 に届かない。描いた範囲が zero と合っていない。compare.py --shots の範囲で描き直す（zero の無い図では、--front か --back の数を直す）"
        if same < 0.98
        else ""
    )
)
low = np.minimum(count, 4 - count)
got = np.sum([r != m for r, m in zip(ref, model)], 0, dtype=int)
edge = np.sum([cv2.Canny(r * 255, 50, 150) > 0 for r in ref], 0, dtype=int)
y = np.arange(h) / U + y0
print("部位 | 1 枚あたりの食い違い px² | 下限 px² | 差 px² | 差を縁の長さで割った幅 px")
for name, top, bottom in [*(q.split(":") for q in a.band), ("全体", y[0], y[-1] + 1)]:
    r = (y >= float(top)) & (y < float(bottom))
    g, n, e = got[r].sum() / 4 / U**2, low[r].sum() / 4 / U**2, edge[r].sum() / 4 / U
    print(f"{name} | {g:.0f} | {n:.0f} | {g - n:.0f} | {(g - n) / max(e, 1):.2f}")
if a.out:  # 灰は設定画どうしが食い違う所、赤はモデルを直せば縮む所
    im = np.full((h, w, 3), 255, np.uint8)
    im[count == 4], im[low > 0], im[got > low] = (222, 222, 222), (180, 180, 180), (0, 0, 255)
    cv2.imwrite(a.out, im)
if a.side:
    sr, sm, v = masks(a.side)
    x0, y0, *_ = v["box"]
    for q in v.get("ignore", ()):
        k = [round((c - o) * s) for c, o in zip(q, (x0, y0, x0, y0))]
        sr[k[1] : k[3], k[0] : k[2]] = sm[k[1] : k[3], k[0] : k[2]] = False
    found = []
    for label, m in (("設定画だけ", sr & ~sm), ("モデルだけ", sm & ~sr)):
        n, _, st, _ = cv2.connectedComponentsWithStats(
            cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_OPEN, np.ones((s + 1, s + 1), np.uint8))
        )
        found += [(st[i][4] / s**2, label, *(st[i][:4] / s)) for i in range(1, n)]
    for area, label, x, t, bw, bh in sorted(found, reverse=True)[:12]:
        print(f"{a.side} {label} {area:.0f}px²  x={x0 + x:.0f} y={y0 + t:.0f}  {bw:.0f}×{bh:.0f}")
