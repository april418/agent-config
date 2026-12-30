"""目印の位置のずれと、面の両端の明るさの比を、設定画と描画で比べる。

    uv run python marks.py views.json gate.json

gate.json の "marks" と "tone" に、測る所と許す差を書く。超えると終了コードが 1 になる。座標は設定画の画素。

    {"marks": [{"name": "瞳 左", "view": "front", "box": [255, 185, 275, 210], "find": "fit", "limit": 1},
               {"name": "あご先", "view": "front", "box": [237, 235, 241, 262], "find": "line_y", "limit": 1}],
     "tone": [{"name": "殻", "view": "front", "box": [140, 20, 340, 100], "color": [[0, 0, 200], [180, 60, 255]], "limit": 5}]}

- find は fit（box の絵がいちばん重なるずれ。瞳のように、塗り方が違っても配置が同じ絵に使う）、dark（box の中央にいちばん近い、暗いかたまりを囲む枠の中心）、
  mass（box の中の暗さの重心。細い線に使う）、line_y / line_x（box を縦・横にたどって最も暗い線の中心）、bottom / top / left / right（背景でない画素の端）
- tone は、高さごとに面の幅を 9 等分し、両端の明るさ ÷ 中央の明るさを求め、設定画との差をポイントで出す。
  布や殻が平らに見えるとき、差が大きくなる。color は測る面の色の範囲（HSV）で、線と模様を除くのに使う
"""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from compare import load


def known(gate, key, *names):
    """gate.json の key の行に、決めた名前のほかの項目があれば止める。limit を書き間違えると、差を比べずに合格になる。"""
    print(f"{key}: {len(gate.get(key, []))} か所")
    if odd := {k for row in gate.get(key, []) for k in row} - set(names):
        raise SystemExit(f"gate.json の {key} に、知らない項目がある: {'、'.join(sorted(odd))}")


def crop(im, view, box, scale, ref):
    """box の範囲を、設定画の 4 倍の細かさで切り出す。"""
    x0, y0, x1, y1 = box
    ox, oy, k = (0, 0, 1) if ref else (view["box"][0], view["box"][1], scale)
    w, h = round((x1 - x0) * 4), round((y1 - y0) * 4)
    m = np.float32([[k / 4, 0, (x0 - ox) * k + k / 8 - 0.5], [0, k / 4, (y0 - oy) * k + k / 8 - 0.5]])
    if not ref:  # 縮めると細い線が消えるので、先にぼかす
        im = cv2.GaussianBlur(im, (0, 0), max(k / 4 * 0.6, 0.01))
    return cv2.warpAffine(im, m, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderValue=(255, 255, 255))


def find(im, how):
    g = im.min(2).astype(float)
    solid = np.abs(im.astype(int) - 255).max(2) > 24
    if how not in ("dark", "mass", "line_y", "line_x", "bottom", "top", "left", "right"):
        raise SystemExit(f"find の書き方が違う: {how}")
    if how == "dark":
        if np.percentile(g, 95) - g.min() < 25:  # 明暗の差が無いと、box 全体がかたまりになり、中心がそのまま返る
            raise SystemExit("暗いかたまりが box に無い。描画が欠けているか、box が違う")
        # 瞳の中の光で重心が動くので、かたまりを囲む枠の中心を使う
        _, _, st, mid = cv2.connectedComponentsWithStats(
            (g <= g.min() + 0.3 * (np.median(g) - g.min())).astype(np.uint8)
        )
        st, mid = st[1:], mid[1:]
        big = st[:, 4] > 0.2 * st[:, 4].max()
        n = np.argmin(np.linalg.norm(mid - np.array(g.shape[::-1]) / 2, axis=1) + 1e6 * ~big)
        return (st[n, :2] + st[n, 2:4] / 2) / 4
    if how == "mass":
        w = np.clip(np.median(g) - 10 - g, 0, None)
        y, x = np.mgrid[: g.shape[0], : g.shape[1]]
        return np.array([(w * x).sum(), (w * y).sum()]) / max(w.sum(), 1e-9) / 4
    if how in ("line_y", "line_x"):
        p = g.mean(1 if how == "line_y" else 0)
        w = np.clip(p.min() + 0.35 * (np.median(p) - p.min()) - p, 0, None)
        return np.array([(w * np.arange(len(p))).sum() / max(w.sum(), 1e-9)]) / 4
    k = np.flatnonzero(solid.any(0 if how in ("left", "right") else 1))
    return np.array([k[-1] if how in ("bottom", "right") else k[0]]) / 4


def fit(view, box, scale, reach=3):
    """描画を上下左右へ reach px まで動かして、box の絵がいちばん重なるずれと、そのときの相関を返す。"""
    gray = lambda im: cv2.GaussianBlur(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), (0, 0), 2.4).astype(np.float32)
    ref = gray(crop(load(view["ref"])[0], view, box, scale, True))
    wide = gray(crop(load(view["render"])[0], view, np.array(box) + [-reach, -reach, reach, reach], scale, False))
    _, q, _, at = cv2.minMaxLoc(cv2.matchTemplate(wide, ref, cv2.TM_CCOEFF_NORMED))
    return np.array(at) / 4 - reach, q


def tone(im, rng):
    """高さごとの、両端 ÷ 中央の明るさ（%）の中央値。"""
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
    # 設定画は輪郭線がにじんで縁が暗いので、縁から 2px を除いて測る
    ok = (
        cv2.erode(
            cv2.inRange(hsv, np.array(rng[0]), np.array(rng[1])),
            cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (17, 17)),
            borderValue=0,
        )
        > 0
    )
    lum = cv2.cvtColor(im, cv2.COLOR_BGR2LAB)[..., 0].astype(float)
    out = []
    for r in range(0, im.shape[0] - 15, 16):
        m, v = ok[r : r + 16], lum[r : r + 16]
        x = np.flatnonzero(m.any(0))
        if len(x) < 36:
            continue
        e = np.linspace(x[0], x[-1] + 1, 10).astype(int)
        part = [v[:, e[i] : e[i + 1]][m[:, e[i] : e[i + 1]]] for i in range(9)]
        if min(len(part[i]) for i in (0, 4, 8)) < 12:
            continue
        mid = part[4].mean()
        out.append([part[0].mean() / mid * 100, part[8].mean() / mid * 100])
    return np.median(out, 0) if out else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("views")
    ap.add_argument("gate")
    a = ap.parse_args()
    cfg, gate = json.loads(Path(a.views).read_text()), json.loads(Path(a.gate).read_text())
    views = {v["name"]: v for v in cfg["views"]}
    bad = False
    if not gate.get("marks") and not gate.get("tone"):
        raise SystemExit("測る所が無い。gate.json の marks と tone を確かめる")
    known(gate, "marks", "name", "view", "box", "find", "limit")
    known(gate, "tone", "name", "view", "box", "color", "limit")
    pair = lambda v, box: [crop(load(v[k])[0], v, box, cfg.get("scale", 3), k == "ref") for k in ("ref", "render")]
    for m in gate.get("marks", []):
        if m["find"] == "fit":
            d, q = fit(views[m["view"]], m["box"], cfg.get("scale", 3))
        else:
            r, s = (find(im, m["find"]) for im in pair(views[m["view"]], m["box"]))
            d, q = s - r, 1
        far = float(np.linalg.norm(d))
        ng = far > m.get("limit", 1e9) or q < 0.8  # 相関が低いときのずれは、別の絵に当たった値である
        bad |= ng
        print(
            f"MARK {m['name']}: ずれ {far:.1f}px {np.round(d, 2).tolist()}（許す差 {m.get('limit')}）"
            + (f" 相関 {q:.2f}" if q < 1 else "")
            + (" 不合格" if ng else "")
        )
    for m in gate.get("tone", []):
        r, s = (tone(im, m["color"]) for im in pair(views[m["view"]], m["box"]))
        if r is None or s is None:
            bad = True
            print(f"TONE {m['name']}: 測れる面が無い。box か color を直す 不合格")
            continue
        far = float(np.abs(s - r).max())
        ng = far > m.get("limit", 1e9)
        bad |= ng
        print(
            f"TONE {m['name']}: 端÷中央 設定画 {np.round(r, 1).tolist()} 描画 {np.round(s, 1).tolist()} 差 {far:.1f}（許す差 {m.get('limit')}）"
            + (" 不合格" if ng else "")
        )
    if bad:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
