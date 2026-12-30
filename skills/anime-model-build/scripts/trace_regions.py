"""線画から色の範囲ごとに領域を切り出し、輪郭を設定画の画素座標で書き出す。

    uv run python trace_regions.py 設定画.png --box X0 Y0 X1 Y1 --hsv H0 H1 S0 S1 V0 V1 --out 出力先

髪の房や装甲の板のように、線で囲まれた形の座標を手で読む代わりに使う。H は OpenCV の 0..179 で、
H0 が H1 より大きければ 0 をまたぐ。--balls は当てる球の半径（拡大後の画素）で、大きいほど線の
切れ目から漏れにくく、小さいほど細い先端まで拾う。

出力: regions.json（id、面積、重心、輪郭、中心線の両端の目安）、preview.png（左が元の絵、右が番号付きの領域）。
"""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np


def segment(im, hsv_range, balls, line_level, min_area):
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV).astype(int)
    h0, h1, s0, s1, v0, v1 = hsv_range
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    hue = (h >= h0) & (h <= h1) if h0 <= h1 else (h >= h0) | (h <= h1)
    g = cv2.GaussianBlur(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), (0, 0), 1)
    # 周りより暗い細い所だけを線とみなす。明るさのしきい値だけだと、濃い塗りまで線になる
    line = cv2.morphologyEx(g, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (17, 17))) > line_level
    free = hue & (s >= s0) & (s <= s1) & (v >= v0) & (v <= v1) & ~line
    lab, n = np.zeros(free.shape, np.int32), 0
    for r in sorted(balls, reverse=True):
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
        c, core = cv2.connectedComponents(cv2.erode((free & (lab == 0)).astype(np.uint8), k))
        for j in range(1, c):
            m = (cv2.dilate((core == j).astype(np.uint8), k) > 0) & free & (lab == 0)
            if m.sum() >= min_area:
                n += 1
                lab[m] = n
    # 残った細い先端を、隣の領域へ少しずつ広げて取り込む
    for _ in range(3 * max(balls)):
        grown = cv2.dilate(lab.astype(np.float32), np.ones((3, 3), np.uint8)).astype(np.int32)
        take = free & (lab == 0) & (grown > 0)
        if not take.any():
            break
        lab[take] = grown[take]
    return lab, n


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image")
    ap.add_argument("--box", type=int, nargs=4, required=True)
    ap.add_argument("--hsv", type=int, nargs=6, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--scale", type=int, default=3)
    ap.add_argument("--balls", type=int, nargs="+", default=[9, 6, 4, 2])
    ap.add_argument("--line-level", type=int, default=22)
    ap.add_argument("--min-area", type=float, default=50, help="設定画の画素での最小の面積")
    ap.add_argument("--smooth", type=float, default=0.4, help="輪郭を間引く許容誤差（設定画の画素）")
    a = ap.parse_args()
    src = cv2.imread(a.image)
    if src is None:
        raise SystemExit(f"画像を読めない: {a.image}")
    x0, y0, x1, y1 = a.box
    s = a.scale
    im = cv2.resize(src[y0:y1, x0:x1], None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    lab, n = segment(im, a.hsv, a.balls, a.line_level, a.min_area * s * s)
    rng = np.random.default_rng(3)
    pal = np.vstack([[255, 255, 255], rng.integers(70, 235, (n, 3))]).astype(np.uint8)
    view, regions = pal[lab], []
    for j in range(1, n + 1):
        cs, _ = cv2.findContours((lab == j).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        c = max(cs, key=cv2.contourArea)
        p = cv2.approxPolyDP(c, a.smooth * s, True)[:, 0] / s + [x0, y0]
        q = c[:, 0].astype(float)
        # 中心から最も遠い点と、そこから最も遠い点を、房の先端と付け根の目安にする
        e0 = q[np.argmax(np.linalg.norm(q - q.mean(0), axis=1))]
        e1 = q[np.argmax(np.linalg.norm(q - e0, axis=1))]
        ends = [(np.round(e / s + [x0, y0], 1)).tolist() for e in (e0, e1)]
        ctr = q.mean(0)
        regions.append(
            {
                "id": j,
                "area": round(float((lab == j).sum() / s / s), 1),
                "center": np.round(ctr / s + [x0, y0], 1).tolist(),
                "ends": ends,
                "contour": np.round(p, 1).tolist(),
            }
        )
        cv2.putText(view, str(j), (int(ctr[0]) - 8, int(ctr[1]) + 6), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 2)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    regions.sort(key=lambda r: -r["area"])
    (out / "regions.json").write_text(
        json.dumps({"image": a.image, "box": a.box, "regions": regions}, ensure_ascii=False)
    )
    cv2.imwrite(str(out / "preview.png"), np.hstack([im, view]))
    print(f"{n} 個の領域。大きい順の面積: {[r['area'] for r in regions[:12]]}")


if __name__ == "__main__":
    main()
