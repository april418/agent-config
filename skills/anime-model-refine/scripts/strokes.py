"""線の通り道のずれを両方向から測る。曲線の曲がる向きが途中で逆になっていないかも調べる。

    uv run python strokes.py match 設定画.png 描画.png [--box x0 y0 x1 y1] [--limit 1.5] [--out 図.png]
    uv run python strokes.py bend curves.json [--step 2] [--least 3]

match は 2 枚の同じ大きさの画像から細い暗い線を取り出し、設定画の線からモデルの線までと、その逆の距離を測る。
片方だけを測ると、余計な線か、足りない線のどちらかを見落とす。設定画からの距離が大きければ線が足りず、モデルからの距離が大きければ線が余っている。
線の名前は区別しない。並んだ隣の線へ当たると短く出るので、束を取り違えていないかは絵で見る。1 本だけを名指しで測るときは fair.py の --paths を使う。
--limit は、両方向それぞれの 90% の値（px）の上限。超えると終了コード 1。

bend の curves.json は {"横髪の外縁": [[x, y], ...]}。点を等しい間隔に取り直し、曲がる向きの変わる所を出す。
毛束の縁は、S 字に描かれていなければ、向きが 1 度も変わらない。ベジェ曲線を 2 本つなぐと、つなぎ目の後でへこむことがある。
--least 度より小さい曲がりは揺れとみなして数えない。S 字の縁は {"pts": [...], "turns": 1} のように、変わってよい回数を書く。超えると終了コード 1。
"""

import argparse
import json
import sys

import cv2
import numpy as np


def lines(img, thick, dark):
    """太さ thick px までの、まわりより dark 以上暗い線。芯だけに細らせる。"""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * thick + 1,) * 2)
    m = (cv2.morphologyEx(g, cv2.MORPH_BLACKHAT, k) > dark).astype(np.uint8)
    _, lab, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    keep = np.flatnonzero(np.maximum(st[:, 2], st[:, 3]) >= 3 * thick)
    m = np.isin(lab, keep[keep > 0]).astype(np.uint8)
    out, cross = np.zeros_like(m), cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    while m.any():
        out |= m & ~cv2.dilate(cv2.erode(m, cross), cross)
        m = cv2.erode(m, cross)
    return out > 0


def far(a, b):
    """a の線の画素から、b のいちばん近い線までの距離。"""
    if not b.any():
        return np.full(int(a.sum()), np.inf)
    return cv2.distanceTransform((~b).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)[a]


def match(a):
    ref, now = cv2.imread(a.ref), cv2.imread(a.now)
    if ref is None or now is None or ref.shape != now.shape:
        sys.exit("画像を読めないか、大きさが違う")
    if a.box:
        x0, y0, x1, y1 = a.box
        ref, now = ref[y0:y1, x0:x1], now[y0:y1, x0:x1]
    p, q = lines(ref, a.thick, a.dark), lines(now, a.thick, a.dark)
    if not p.any():
        sys.exit("設定画に線が見つからない。--thick か --dark を変える")
    bad = not q.any()
    for name, d in (("足りない線（設定画→モデル）", far(p, q)), ("余計な線（モデル→設定画）", far(q, p))):
        if not len(d):
            print(f"{name}: モデルに線が無い")
            continue
        v = np.percentile(d, 90, method="nearest")
        bad |= bool(v > a.limit)
        print(f"{name}: 中央 {np.median(d):.2f}px  90% {v:.2f}px  {a.limit}px 超 {100 * np.mean(d > a.limit):.1f}%")
    if a.out:
        pic = np.full((*p.shape, 3), 255, np.uint8)
        pic[p] = (200, 80, 0)  # 青 = 設定画
        pic[q] = (0, 0, 220)  # 赤 = モデル
        pic[p & q] = (0, 0, 0)
        cv2.imwrite(a.out, cv2.resize(pic, None, fx=4, fy=4, interpolation=cv2.INTER_NEAREST))
    return bad


def turns(pts, step, least):
    p = np.asarray(pts, float)
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    t = np.linspace(0, s[-1], max(int(s[-1] / step), 4) + 1)
    q = np.stack([np.interp(t, s, p[:, i]) for i in (0, 1)], 1)
    d = np.diff(q, axis=0)
    a = np.degrees((np.diff(np.arctan2(d[:, 1], d[:, 0])) + np.pi) % (2 * np.pi) - np.pi)
    out, sign, run, at = [], 0, 0.0, 0
    for i, v in enumerate(a):  # 同じ向きの曲がりを足し、least 度を超えたら 1 つの曲がりとみなす
        if run * v < 0:
            run, at = 0.0, i
        run += v
        if abs(run) >= least:
            if sign and np.sign(run) != sign:
                out.append(q[at + 1])
            sign = np.sign(run)
    return out


def bend(a):
    with open(a.curves, encoding="utf-8") as f:
        spec = json.load(f)
    bad = False
    for name, c in spec.items():
        pts, ok = (c["pts"], c.get("turns", 0)) if isinstance(c, dict) else (c, 0)
        t = turns(pts, a.step, a.least)
        bad |= len(t) > ok
        print(
            f"{'合格' if len(t) <= ok else '不合格'} {name}: 向きが {len(t)} 回変わる "
            + " ".join(f"({x:.1f}, {y:.1f})" for x, y in t)
        )
    return bad


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    m = sub.add_parser("match")
    m.add_argument("ref")
    m.add_argument("now")
    m.add_argument("--box", type=int, nargs=4)
    m.add_argument("--thick", type=int, default=4)
    m.add_argument("--dark", type=int, default=18)
    m.add_argument("--limit", type=float, default=1.5)
    m.add_argument("--out")
    b = sub.add_parser("bend")
    b.add_argument("curves")
    b.add_argument("--step", type=float, default=2)
    b.add_argument("--least", type=float, default=3)
    a = ap.parse_args()
    sys.exit(bool(match(a) if a.mode == "match" else bend(a)))


if __name__ == "__main__":
    main()
