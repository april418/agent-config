"""設定画の左右の中心と、描画が設定画からそろってずれている量を測る。

    uv run python center.py views.json gate.json            … 中心と、描画のずれ
    uv run python center.py views.json gate.json --sheet    … 中心だけ。描画がまだ無いときに使う

gate.json の "center" に、測る所と許す差を書く。超えると終了コードが 1 になる。座標は設定画の画素で、端で数える（compare.py と同じ）。

    {"center": {"axis": 0.4, "rest": [0.25, 0.4], "parts": [
      {"name": "腰", "view": "front", "y": [490, 545], "left": [156, 166], "right": [314, 326]},
      {"name": "ヘルメット", "view": "front", "y": [80, 200], "left": [110, 135], "right": [345, 365], "shift": -1}]}}

- 中心: 高さ y の範囲を 0.5px おきにたどり、left と right の範囲でいちばん濃い線の芯を読んで、その中点を部位ごとの中央値にする。
  left と right には、左右で対になる線を 1 本だけ含める。行ごとの中点が 2px より散る部位は、線を取り違えているか、左右対称に描かれていないので、不合格にする。
  shift の無い部位の中央値を図の中心とし、views.json の axis との差が "axis" を超えると不合格にする。
  shift は、体の中心から外れて描かれた部位の、外れている量（右が正）。引いた値が axis から "axis" の 2 倍より離れていれば、量の書き間違いとみなして不合格にする
- 描画のずれ: 設定画の線の芯と描画の線の芯の差を、縦と横の走査線ごとに全部の組で数え、±20px の中でいちばん多く集まる量を探す。そのまわりで近い線どうしを組にし、差の中央値を出す（設定画が右か下にあれば正）。
  "rest"（横と縦。1 つの数なら両方）を超えると不合格にする。図の高さを 3 つに分けた値も出すので、上・中・下がそろって同じ向きにずれていれば、views.json の zero をその量だけ動かして描き直す。1 か所だけなら、そこの部品がずれている。「測れない」は、その高さに組になった線がほとんど無いときに出る。設定画に線があるのに組にならなければ、描画が欠けているので不合格にする。
  片方の向きに 5px 以上ずれていると、もう片方の値は当てにならない。大きいほうから直す。
  組になった線が設定画の線の 25% に届かなければ、図か範囲を取り違えているので、これも不合格にする
- 切り出しの検算: 位置の分かっている四角を compare.py の crop で切り出し、同じ位置に出るかを確かめる。切り出しがずれると、どの比較も同じだけずれるが、描画のずれに紛れて気づきにくい
"""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from compare import crop, load
from marks import known

UP = 8  # 線の芯を読む細かさ
LEAST = 50  # 図の上・中・下のずれを出すのに要る、組になった線の点の数


def cores(im, y, x0, x1):
    """高さ y の並びの横一列で、x0 から x1 までのいちばん濃い線の芯。線が無い行は NaN。"""
    x = np.arange(x0 - 4, x1 + 4, 1 / UP) + 0.5 / UP
    v = cv2.remap(im.min(2).astype(np.float32), *(np.float32(q - 0.5) for q in np.meshgrid(x, y)), cv2.INTER_CUBIC)
    b = cv2.morphologyEx(v, cv2.MORPH_BLACKHAT, np.ones((1, 7 * UP + 1), np.uint8))
    b[:, (x < x0) | (x > x1)] = 0
    top = b.max(1, keepdims=True)
    near = np.abs(np.arange(len(x)) - b.argmax(1)[:, None]) < 2.5 * UP  # 範囲に入った隣の線を混ぜない
    w = np.where(near, np.clip(b - 0.5 * top, 0, None), 0)
    return np.where(top[:, 0] > 40, (w * x).sum(1) / np.maximum(w.sum(1), 1e-9), np.nan)


def lines(g, s):
    """行ごとの、細くて暗い線の芯（設定画の画素）。"""
    b = cv2.morphologyEx(g, cv2.MORPH_BLACKHAT, np.ones((1, 7 * s + 1), np.uint8))
    out = []
    for r in b:
        ends = np.flatnonzero(np.diff(np.r_[0, r > 45, 0].astype(int))).reshape(-1, 2)
        out.append(
            np.array([(r[a:c] * (np.arange(a, c) + 0.5)).sum() / r[a:c].sum() / s for a, c in ends if c - a < 3 * s])
        )
    return out


def rest(v, s):
    """描画のずれの組を、横と縦の順に返す。組は、差の並び、その点の y（0 が図の上の端、1 が下の端）、設定画の線の点すべての y。"""
    box = v["box"]
    ref, model = crop(load(v["ref"])[0], box, s), load(v["render"])[0]
    model = cv2.GaussianBlur(
        cv2.resize(model, ref.shape[1::-1], interpolation=cv2.INTER_AREA), (0, 0), 0.43 * s
    )  # 設定画の線のにじみにそろえる
    keep = np.ones(ref.shape[:2], bool)
    for q in [*v.get("ignore", ()), *((box[0], y - 3, box[2], y + 4) for y in v.get("guides", ()))]:
        x0, y0, x1, y1 = [max(0, round((c - o) * s)) for c, o in zip(q, box[:2] * 2)]
        keep[y0:y1, x0:x1] = False
    out = []
    for down in (False, True):
        a, b, k = [
            i.T.copy() if down else i for i in (ref.min(2).astype(np.float32), model.min(2).astype(np.float32), keep)
        ]
        rows = [
            (i, p[on[np.minimum((p * s).astype(int), len(on) - 1)]], q)
            for i, (p, q, on) in enumerate(zip(lines(a, s), lines(b, s), k, strict=True))
        ]
        want = np.concatenate([p * s if down else np.full(len(p), i) for i, p, _ in rows]) / ref.shape[0]
        rows = [r for r in rows if len(r[1]) and len(r[2])]
        far = np.concatenate([(p[:, None] - q).ravel() for _, p, q in rows] or [np.zeros(0)])
        many, at = np.histogram(far, np.arange(-20.125, 20.25, 0.25))
        shift = at[np.convolve(many, np.exp(-0.5 * (np.arange(-6, 7) / 2) ** 2), "same").argmax()] + 0.125
        d, high = [], []
        for i, p, q in rows:
            e = p - q[np.abs(p[:, None] - q - shift).argmin(1)]
            ok = np.abs(e - shift) < 2.2
            d.append(e[ok])
            high.append(p[ok] * s if down else np.full(ok.sum(), i))
        out.append(
            (
                np.concatenate(d or [np.zeros(0)]),
                np.concatenate(high or [np.zeros(0)]) / ref.shape[0],
                want,
            )
        )
    return out


def ruler(s):
    """切り出しの横と縦のずれ（設定画の画素）。"""
    im = np.full((40, 40, 3), 255, np.uint8)
    im[10:12, 20:22] = 0
    w = 255.0 - crop(im, (5, 3, 35, 33), s).min(2)
    y, x = np.mgrid[: w.shape[0], : w.shape[1]] + 0.5
    return (w * x).sum() / w.sum() / s + 5 - 21, (w * y).sum() / w.sum() / s + 3 - 11


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("views")
    ap.add_argument("gate")
    ap.add_argument("--sheet", action="store_true", help="設定画だけを測る")
    a = ap.parse_args()
    cfg, gate = json.loads(Path(a.views).read_text()), json.loads(Path(a.gate).read_text())
    s, conf, bad = int(cfg.get("scale", 3)), gate.get("center", {}), False
    if not conf.get("parts"):
        raise SystemExit("測る所が無い。gate.json の center を確かめる")
    if odd := set(conf) - {"axis", "rest", "parts"}:  # 許す差の名前を書き間違えると、比べずに合格になる
        raise SystemExit(f"gate.json の center に、知らない項目がある: {'、'.join(sorted(odd))}")
    if "axis" not in conf or "rest" not in conf and not a.sheet:
        raise SystemExit("gate.json の center に、許す差 axis と rest を書く")
    limit = np.broadcast_to(conf.get("rest", 0), 2)
    known(conf, "parts", "name", "view", "y", "left", "right", "shift")
    slip = ruler(s)
    bad |= max(map(abs, slip)) > 0.02
    print(
        f"CROP 切り出しのずれ 横 {slip[0]:+.2f}px 縦 {slip[1]:+.2f}px"
        + (" 不合格 compare.py の crop を直す" if bad else "")
    )
    views = {v["name"]: v for v in cfg["views"]}
    if odd := {p["view"] for p in conf["parts"]} - set(views):
        raise SystemExit(f"views.json に無い図: {'、'.join(sorted(odd))}")
    for n, v in views.items():
        mids = []
        for p in [p for p in conf["parts"] if p["view"] == n]:
            im, y = load(v["ref"])[0], np.arange(*p["y"], 0.5)
            mid = (cores(im, y, *p["left"]) + cores(im, y, *p["right"])) / 2
            mid = mid[~np.isnan(mid)] - p.get("shift", 0)
            lo, hi = np.percentile(mid, (10, 90)) if len(mid) else (np.nan, np.nan)
            ng = len(mid) < 0.6 * len(y) or not hi - lo <= 2
            off = not ng and "axis" in v and "shift" in p and abs(np.median(mid) - v["axis"]) > 2 * conf["axis"]
            bad |= ng or off
            print(
                f"CENTER {n} {p['name']}: {np.median(mid) if len(mid) else np.nan:.2f}（行ごと {lo:.2f}〜{hi:.2f}、{len(mid)}/{len(y)} 行）"
                + (f" 外れている量 {p['shift']} を引いた値" if p.get("shift") else "")
                + (" 不合格 線が拾えないか、左右で対になっていない" if ng else "")
                + (f" 不合格 図の中心 {v['axis']} から離れている。shift を確かめる" if off else "")
            )
            if not ng and not p.get("shift"):
                mids.append(np.median(mid))
        if mids:
            c = float(np.median(mids))
            far = abs(c - v["axis"]) if "axis" in v else None
            ng = not a.sheet if far is None else far > conf["axis"]
            bad |= ng
            print(
                f"CENTER {n} 図の中心 {c:.2f}"
                + (
                    "。views.json の axis に書く"
                    if far is None
                    else f"（axis {v['axis']} との差 {far:.2f}、許す差 {conf['axis']}）"
                )
                + (" 不合格" if ng else "")
            )
        elif "axis" in v or any(p["view"] == n for p in conf["parts"]):
            bad = True
            print(f"CENTER {n}: 不合格 測る部位が無いか、どれも読めない")
        if not a.sheet:
            for way, most, (d, high, want) in zip("横縦", limit, rest(v, s), strict=True):
                share, part, lost = len(d) / max(len(want), 1), [], []
                if share < 0.25:
                    bad = True
                    print(f"REST {n} {way}: 不合格 組になった線が {share:.0%} しかない。描画の範囲か、図を確かめる")
                    continue
                for name, y0 in zip("上中下", (0, 1 / 3, 2 / 3), strict=True):
                    on = (high >= y0) & (high < y0 + 1 / 3)
                    part.append(f"{name} {np.median(d[on]):+.2f}" if on.sum() > LEAST else f"{name} 測れない")
                    if on.sum() <= LEAST and ((want >= y0) & (want < y0 + 1 / 3)).sum() > 10 * LEAST:
                        lost.append(name)
                ng = abs(np.median(d)) > most or bool(lost)
                bad |= ng
                print(
                    f"REST {n} {way}: 描画のずれ {np.median(d):+.2f}px（{'・'.join(part)}、組になった線 {share:.0%}、許す差 {most:g}）"
                    + (" 不合格" if ng else "")
                    + (f"。{'・'.join(lost)}は、設定画に線があるのに描画に無い" if lost else "")
                )
    if bad:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
