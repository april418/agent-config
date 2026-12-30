"""描画を設定画と同じ細かさとぼけにしてから並べ、内側の線の濃さと位置を比べる。

    uv run python fair.py views.json 出力.png front:248,178,286,212 [left:500,160,560,250 ...] [--zoom 16]
    uv run python fair.py views.json --paths paths.json

描画は設定画より鮮明なので、拡大して並べても、まつげや眉のような線が細い、薄いことに気づきにくい。同じ細かさにそろえると差が見える。
1 つ目は、範囲ごとに設定画・描画・明るさの差を横に並べた画像を書く。差は、青いほど描画が明るく（線が足りない）、赤いほど描画が暗い。
2 つ目は、線の通り道を設定画の画素で書いた JSON を読み、道のりに沿って線の濃さと位置を測る:

    {"front": {"横の髪の太い筋": [[210, 140], [203, 152], [195, 180]]}}

濃さは、線を横切って地の色からの落ち込みを足し、地の色で割った値（px）。緑と赤を分けて出す。髪の赤いモデルでは、髪に重なる赤い線は緑だけが落ち、
肌との境目の暗い線は両方が落ちるので、2 つの比から線の色も決まる。ずれは、線の向きの右側を正とした描画の位置（px）。
"""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from compare import load

SOFT = 0.45  # 設定画の線のにじみ（画素）


def pair(cfg, name):
    """設定画と、同じ細かさにした描画。描画の左上の角が設定画のどこにあるかも返す。"""
    v = next(v for v in cfg["views"] if v["name"] == name)
    m = load(v["render"])[0]
    size = (m.shape[1] // cfg.get("scale", 3), m.shape[0] // cfg.get("scale", 3))
    return (
        load(v["ref"])[0],
        cv2.GaussianBlur(cv2.resize(m, size, interpolation=cv2.INTER_AREA), (0, 0), SOFT),
        v["box"][:2],
    )


def panel(cfg, spec, zoom):
    name, box = spec.split(":")
    x0, y0, x1, y1 = map(int, box.split(","))
    ref, model, (ox, oy) = pair(cfg, name)
    a, b = ref[y0:y1, x0:x1], model[y0 - oy : y1 - oy, x0 - ox : x1 - ox]
    if a.shape != b.shape:
        raise SystemExit(f"{spec}: 描画の範囲の外にかかっている")
    d = (b.astype(float).mean(-1) - a.astype(float).mean(-1)) / 90
    k = 255 * (1 - np.clip(np.abs(d), 0, 1))
    diff = np.stack([np.where(d > 0, 255, k), k, np.where(d < 0, 255, k)], -1).astype(np.uint8)
    print(f"{spec}: 描画が明るい {d.clip(0).sum() * 90:.0f}、暗い {-d.clip(max=0).sum() * 90:.0f}")
    out = [
        cv2.resize(im, None, fx=zoom, fy=zoom, interpolation=i)
        for im, i in ((a, cv2.INTER_CUBIC), (b, cv2.INTER_CUBIC), (diff, cv2.INTER_NEAREST))
    ]
    for im in out:
        for x in range(x0 + 5 - x0 % 5, x1, 5):
            cv2.putText(im, str(x), ((x - x0) * zoom, 10), 0, 0.35, (0, 0, 0), 1)
        for y in range(y0 + 5 - y0 % 5, y1, 5):
            cv2.putText(im, str(y), (0, (y - y0) * zoom + 10), 0, 0.35, (0, 0, 0), 1)
    return np.hstack(out)


def profile(im, origin, p, n):
    """点 p ごとに、法線 n に沿った 6px の断面から、線の濃さ（青・緑・赤）と、線の中心までの距離を出す。"""
    t = np.arange(-3, 3.01, 0.2)
    q = (p[:, None] + n[:, None] * t[None, :, None] - 0.5 - origin).astype(np.float32)
    c = cv2.remap(im.astype(np.float32), q[..., 0], q[..., 1], cv2.INTER_LINEAR)
    a, b = c[:, :4].mean(1), c[:, -4:].mean(1)
    ground = a[:, None] + (b - a)[:, None] * np.linspace(0, 1, len(t))[None, :, None]
    d = np.clip(ground - c, 0, None)
    w = d.sum(-1)
    return d.sum(1) * 0.2 / np.maximum(ground.mean(1), 1), (w * t).sum(1) / np.maximum(w.sum(1), 1e-3)


def along(cfg, paths):
    for name, lines in paths.items():
        ref, model, origin = pair(cfg, name)
        for title, p in lines.items():
            p = np.asarray(p, float)
            s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
            u = np.linspace(0, s[-1], max(4, int(s[-1] / 6) + 1))
            q = np.stack([np.interp(u, s, v) for v in p.T], 1)
            g = np.gradient(q, axis=0)
            n = np.stack([-g[:, 1], g[:, 0]], 1) / np.linalg.norm(g, axis=1)[:, None]
            (a, x), (b, y) = profile(ref, 0, q, n), profile(model, origin, q, n)
            row = lambda head, v, f: print(f"  {head:<10}" + " ".join(format(i, f) for i in v))
            print(
                f"{name} {title}: 濃さの比 緑 {b[:, 1].sum() / max(a[:, 1].sum(), 1e-3):.2f}、赤 {b[:, 2].sum() / max(a[:, 2].sum(), 1e-3):.2f}"
            )
            row("y", q[:, 1], "6.0f")
            for c, k in (("緑", 1), ("赤", 2)):
                row(f"設定画 {c}", a[:, k], "6.2f")
                row(f"描画 {c}", b[:, k], "6.2f")
            row("ずれ", y - x, "6.1f")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("views")
    ap.add_argument("out", nargs="?")
    ap.add_argument("boxes", nargs="*", help="図:x0,y0,x1,y1")
    ap.add_argument("--zoom", type=int, default=16)
    ap.add_argument("--paths")
    a = ap.parse_args()
    cfg = json.loads(Path(a.views).read_text())
    if a.paths:
        along(cfg, json.loads(Path(a.paths).read_text()))
    if a.out:
        im = [panel(cfg, s, a.zoom) for s in a.boxes]
        w = max(i.shape[1] for i in im)
        cv2.imwrite(a.out, np.vstack([cv2.copyMakeBorder(i, 0, 6, 0, w - i.shape[1], cv2.BORDER_CONSTANT) for i in im]))


if __name__ == "__main__":
    main()
