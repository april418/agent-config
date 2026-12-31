"""設定画とモデルの描画を同じ縮尺で重ね、差を数値と画像で出す。

    uv run python compare.py views.json --out 出力先
    uv run python compare.py views.json --shots front left      … 比べずに、その図を描く範囲だけを書く

views.json の形（座標はすべて設定画の画素。部品の box は view の box の中に取る）:
{
  "scale": 3,
  "views": [{"name": "front", "az": 0, "zero": [238.33, 0.33], "ref": "reference/main.png", "box": [8, 10, 468, 995],
             "render": "renders/front.png", "guides": [283, 706, 983], "ignore": [[190, 300, 290, 370]]}],
  "colors": {"teal": [[70, 96], [90, 255], [110, 255]], "hair": [[168, 3], [85, 255], [150, 255]]},
  "parts": [{"name": "arm ring", "view": "front", "color": "teal", "box": [138, 335, 188, 380]},
            {"name": "twintail", "view": "left", "color": "hair", "box": [595, 250, 745, 700], "rows": 40}],
  "zoom": {"face": ["front", 176, 176, 301, 260]}
}
座標は画素の端で数える。画素 i は i から i+1 までを占め、その中心は i+0.5 になる。
az はカメラの方位角。zero は、モデルの座標 (0, 0) が来る設定画の位置で、box と合わせて描く範囲が決まる。--shots が「画像 方位角 左 右 上 下 倍率 neutral」を書くので、描画のコマンドへそのまま渡す。
範囲を手で書くと、zero を直したときに描画だけがずれる。zero は center.py で測って決める。
render は box と同じ範囲を写した画像で、背景を透明にしておくと輪郭が正確になる。colors は OpenCV の HSV（H は 0..179）の範囲で、
H の下限が上限より大きければ 0 をまたぐ。guides は設定画に引かれた水平の補助線の y。rows を付けた部品は、
その間隔の y ごとに左端・右端・幅も測る。
view に axis（左右の中心の x）を書くと、設定画を裏返して重ねた一致も出す。左右対称に作るモデルが、
その設定画にどこまで近づけるかの目安になる。
zoom に名前と [view, x0, y0, x1, y1] を書くと、その部位を拡大して並べる。
ignore は比べない範囲で、設定画と意図して変えた所だけを書く。設定画どうしが矛盾する所は外さず、値に含める。体のうち何割を外したかは、合計点と一緒に印字する。

最後の行に合計点を出す。図ごとに、色の IoU の平均、色が合う面積の割合、輪郭の IoU、線の割合の半分を足した値の平均で、満点は 3.5。
形を変える前後の比較にだけ使う。似ているかどうかの判断には使えない。

出力: report.json、<view>_side.png（左が設定画、右が描画）、<view>_outline.png（灰=一致、赤=設定画だけ、
青=描画だけ）、<view>_lines.png（線の対応。色は同じ）、<view>_color.png（色の領域。設定画、描画の順）、
<view>_diff.png（位置を 2px まで許しても色が合わない所。赤）、
<名前>_zoom.png（左が設定画、右が描画）。
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

RED, BLUE, GREY = (60, 60, 230), (230, 120, 40), (190, 190, 190)


def load(path):
    im = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if im is None:
        raise SystemExit(f"画像を読めない: {path}")
    if im.ndim == 2:
        im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
    if im.shape[2] == 4:  # 透明な背景は白とみなす
        a = im[..., 3:].astype(float) / 255
        return (im[..., :3] * a + 255 * (1 - a)).astype(np.uint8), im[..., 3]
    return im, None


def origin(v):
    """モデルの座標 (0, 0) が来る、設定画の位置。zero に横の数だけを書いた図では、縦を 0 とする。"""
    z = v["zero"]
    return tuple(z) if isinstance(z, list) else (z, 0)


def shots(cfg, names):
    """図を描く範囲。描画のコマンドに渡す並びで返す。"""
    views = {v["name"]: v for v in cfg["views"]}
    if odd := [n for n in names if n not in views]:
        raise SystemExit(f"views.json に無い図: {'、'.join(odd)}")
    out = []
    for v in map(views.get, names):
        (x, y), (x0, y0, x1, y1) = origin(v), v["box"]
        out += [
            v["render"],
            *(
                f"{k:g}"
                for k in (
                    v["az"],
                    round(x0 - x, 3),
                    round(x1 - x, 3),
                    round(y0 - y, 3),
                    round(y1 - y, 3),
                    cfg.get("scale", 3),
                )
            ),
            "neutral",
        ]
    return out


def crop(im, box, s):
    """box の範囲を s 倍で切り出す。座標は画素の端で数える（画素 i は i から i+1 までを占める）。描画の画素も同じ数え方なので、そろえないと (s-1)/2s 画素ずれて重なる。"""
    x0, y0, x1, y1 = box
    m = np.float32([[s, 0, (s - 1) / 2 - x0 * s], [0, s, (s - 1) / 2 - y0 * s]])
    return cv2.warpAffine(
        im, m, (round((x1 - x0) * s), round((y1 - y0) * s)), flags=cv2.INTER_CUBIC, borderValue=(255, 255, 255)
    )


def silhouette(im, box, s, guides=()):
    """背景を外側から塗り、線で閉じた白い服を内側に残す。"""
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    sat = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)[..., 1]
    ink = ((g < 215) | (sat > 40)).astype(np.uint8)
    for gy in guides:
        y = round((gy - box[1]) * s)
        k = slice(max(0, y - 2 * s), y + 2 * s + 1)
        ink[k][(sat[k] < 30) & (g[k] > 110)] = 0
    f = cv2.copyMakeBorder(1 - ink, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=1)
    cv2.floodFill(f, None, (0, 0), 2)
    return cv2.morphologyEx((f[1:-1, 1:-1] != 2).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))


def fill_like(mask, ref):
    """描画の囲まれたすき間のうち、設定画で中身に入った所を埋める。

    設定画の輪郭は外から塗って取るので、囲まれたすき間と白い服を見分けられず、どちらも中身になる。
    """
    n, lab_, st, _ = cv2.connectedComponentsWithStats((~mask).astype(np.uint8), connectivity=4)
    h, w = mask.shape
    out = mask.copy()
    for i in range(1, n):
        x, y, bw, bh = st[i][:4]
        if x > 0 and y > 0 and x + bw < w and y + bh < h and ref[lab_ == i].mean() > 0.5:
            out[lab_ == i] = True
    return out


def edges(im):
    return cv2.Canny(cv2.GaussianBlur(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), (0, 0), 1.2), 40, 110) > 0


def fat(mask):
    return cv2.dilate(mask.astype(np.uint8), np.ones((2, 2), np.uint8)) > 0


def dist(mask):
    return cv2.distanceTransform((~mask).astype(np.uint8), cv2.DIST_L2, 5)


def color_mask(im, rng):
    hsv = cv2.cvtColor(cv2.bilateralFilter(im, 7, 30, 5), cv2.COLOR_BGR2HSV).astype(int)
    (h0, h1), (s0, s1), (v0, v1) = rng
    h, sat, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    hue = (h >= h0) & (h <= h1) if h0 <= h1 else (h >= h0) | (h <= h1)
    m = hue & (sat >= s0) & (sat <= s1) & (v >= v0) & (v <= v1)
    return cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0


def iou(a, b):
    u = (a | b).sum()
    return round(float((a & b).sum() / u), 3) if u else None


def rows(mask, box, part, step, s):
    """y ごとの左端・右端・幅。何も無い行は None。右端は、最後の画素の右の縁。"""
    x0, y0, x1, y1 = part
    out = {}
    for y in range(int(y0) + step // 2, int(y1), step):
        line = np.flatnonzero(mask[round((y - box[1]) * s), round((x0 - box[0]) * s) : round((x1 - box[0]) * s)])
        out[y] = (
            [
                round(float(line[0] / s + x0), 1),
                round(float((line[-1] + 1) / s + x0), 1),
                round(float((line[-1] + 1 - line[0]) / s), 1),
            ]
            if len(line)
            else None
        )
    return out


def region_count(im, s, min_px=30):
    """線で区切られた領域の数。線が途切れると隣とつながって減る。"""
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    line = (
        cv2.morphologyEx(
            cv2.GaussianBlur(g, (0, 0), 1), cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (13, 13))
        )
        > 18
    )
    st = cv2.connectedComponentsWithStats((~line).astype(np.uint8), connectivity=4)[2]
    return int((st[1:, 4] > min_px * s * s).sum())


def paint(shape, *layers):
    out = np.full((*shape, 3), 255, np.uint8)
    for m, c in layers:
        out[m] = c
    return out


def lab(im, mask):
    if mask.sum() < 20:
        return None
    c = np.median(im[mask], 0).astype(np.float32) / 255
    return cv2.cvtColor(c.reshape(1, 1, 3), cv2.COLOR_BGR2LAB)[0, 0]


def blob(mask, box, part, s):
    x0, y0, x1, y1 = part
    q = mask[
        round((y0 - box[1]) * s) : round((y1 - box[1]) * s), round((x0 - box[0]) * s) : round((x1 - box[0]) * s)
    ].astype(np.uint8)
    cs, _ = cv2.findContours(q, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    cs = [c for c in cs if len(c) >= 5]
    if not cs:
        return None
    c = max(cs, key=cv2.contourArea)
    (cx, cy), wh, _ = cv2.minAreaRect(c)
    m = cv2.moments(c)
    # 慣性主軸の角度。長短の差が小さい形では向きが定まらないので None にする
    ang = np.degrees(0.5 * np.arctan2(2 * m["mu11"], m["mu20"] - m["mu02"]))
    return {
        "center": [round((cx + 0.5) / s + x0, 1), round((cy + 0.5) / s + y0, 1)],
        "size": [round((max(wh) + 1) / s, 1), round((min(wh) + 1) / s, 1)],
        "angle": round(float(ang), 1) if max(wh) > 1.25 * min(wh) else None,
        "touches_box": bool(q[0].any() or q[-1].any() or q[:, 0].any() or q[:, -1].any()),
    }


def differ(r, m, near, s, tol=2.0, limit=16):
    """tol 画素までの位置のずれを許しても、色が合わない所。線の太さや細かな位置の違いで埋まらず、直す所だけが残る。"""
    k = 1.5 / s  # 全部の向きへずらして比べるので、縮めてから計算する
    size = (round(r.shape[1] * k), round(r.shape[0] * k))
    a, b = [
        cv2.GaussianBlur(
            cv2.cvtColor(cv2.resize(i, size, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2LAB).astype(np.float32),
            (0, 0),
            0.8,
        )
        for i in (r, m)
    ]
    n = round(tol * 1.5)

    def best(p, q):
        o = np.full(p.shape[:2], 1e9, np.float32)
        for dy in range(-n, n + 1):
            for dx in range(-n, n + 1):
                if dx * dx + dy * dy <= n * n:
                    o = np.minimum(
                        o,
                        np.linalg.norm(
                            p
                            - cv2.warpAffine(
                                q, np.float32([[1, 0, dx], [0, 1, dy]]), size, borderMode=cv2.BORDER_REPLICATE
                            ),
                            axis=2,
                        ),
                    )
        return o

    d = ((best(a, b) > limit) | (best(b, a) > limit)).astype(np.uint8)
    return (cv2.resize(d, r.shape[1::-1], interpolation=cv2.INTER_NEAREST) > 0) & near


def measure(r, m, alpha, v, cfg):
    """図 v の設定画 r と描画 m（同じ大きさ、BGR）の差を測る。alpha は描画の不透明度で、無ければ None。値の表と、画像を描くための範囲を返す。"""
    box, s = v["box"], int(cfg.get("scale", 3))
    r, m = r.copy(), m.copy()
    keep = np.ones(r.shape[:2], bool)
    for x0, y0, x1, y1 in v.get("ignore", ()):
        keep[
            round((y0 - box[1]) * s) : round((y1 - box[1]) * s), round((x0 - box[0]) * s) : round((x1 - box[0]) * s)
        ] = False
    sr = silhouette(r, box, s, v.get("guides", ())) > 0
    # 透明な背景で描画してあれば、輪郭はそこから取る。色から取ると、線の切れ目から白い服へ背景が入る
    sm = silhouette(m, box, s) > 0 if alpha is None else fill_like(alpha > 127, sr)
    ignored = round(float((sr & ~keep).sum() / max(1, sr.sum())), 3)
    cr, cm = [(cv2.Canny(x.astype(np.uint8) * 255, 50, 150) > 0) & keep for x in (sr, sm)]
    sr, sm = sr & keep, sm & keep
    d = np.r_[dist(cr)[cm], dist(cm)[cr]] / s
    out_px = dist(cr)[cm] * np.where(sr[cm], -1, 1) / s
    body = cv2.dilate(sr.astype(np.uint8), np.ones((2 * s + 1,) * 2, np.uint8)) > 0
    er, em = edges(r) & keep, edges(m) & keep
    for gy in v.get("guides", ()):  # 体の外に引かれた補助線は、描くべき線ではない
        y = round((gy - box[1]) * s)
        k = slice(max(0, y - 2 * s), y + 2 * s + 1)
        er[k] &= body[k]
    # 比べない範囲を白く塗るのは、輪郭と線を取った後にする。先に塗ると、開いた口から背景が入る
    r[~keep], m[~keep] = 255, 255
    nr, nm = dist(em) <= 2 * s, dist(er) <= 2 * s
    res = {
        "ignored": ignored,
        "silhouette_iou": iou(sr, sm),
        "outline_px": {
            "mean": round(float(d.mean()), 2),
            "p95": round(float(np.percentile(d, 95)), 2),
            "model_outside": round(float(np.median(out_px)), 2),
        },
        "regions": [region_count(r, s), region_count(m, s)],
        "lines": {
            "ref_found_in_model": round(float((er & nr).sum() / max(1, er.sum())), 3),
            "model_found_in_ref": round(float((em & nm).sum() / max(1, em.sum())), 3),
        },
        "colors": {},
    }
    flip = None
    if "axis" in v:
        shift = np.float32([[-1, 0, 2 * (v["axis"] - box[0]) * s - 1], [0, 1, 0]])
        flip = lambda k: cv2.warpAffine(k.astype(np.uint8), shift, k.shape[::-1]) > 0
        res["ref_mirror"] = {
            "silhouette_iou": iou(sr, flip(sr)),
            "lines": round(float((er & (dist(flip(er)) <= 2 * s)).sum() / max(1, er.sum())), 3),
            "colors": {},
        }
    masks = {}
    for c, rng in cfg.get("colors", {}).items():
        p, q = masks[c] = color_mask(r, rng), color_mask(m, rng)
        la, lb = lab(r, p), lab(m, q)
        res["colors"][c] = {
            "iou": iou(p, q),
            "area_ratio": round(float(q.sum() / max(1, p.sum())), 2),
            "delta_e": None if la is None or lb is None else round(float(np.linalg.norm(la - lb)), 1),
        }
        if flip:
            res["ref_mirror"]["colors"][c] = iou(p, flip(p))
    diff = differ(r, m, body | (cv2.dilate(sm.astype(np.uint8), np.ones((2 * s + 1,) * 2, np.uint8)) > 0), s)
    res["diff_area"] = round(float(diff.sum() / max(1, sr.sum())), 3)
    res["total"] = round(total(res), 4)
    return res, {"m": m, "sr": sr, "sm": sm, "er": er, "em": em, "nr": nr, "nm": nm, "diff": diff, "masks": masks}


def total(res):
    """1 つの図の合計点。色の IoU の平均、色が合う面積の割合、輪郭の IoU、線の割合の半分を足す。満点は 3.5。形を変える前後の比較にだけ使う。"""
    c = [q["iou"] for q in res["colors"].values() if q["iou"] is not None]
    return float(
        (np.mean(c) if c else 0)
        + 1
        - res["diff_area"]
        + res["silhouette_iou"]
        + 0.5 * np.mean(list(res["lines"].values()))
    )


def look(job):
    """1 つの図を測り、比べた画像を書く。値と、設定画で拾えた色と、その図にある部品の値（並びの番号、値）を返す。"""
    v, cfg, out = job
    cv2.setNumThreads(2)  # 図ごとに並行で流すので、1 つが計算機を占めないようにする
    s, colors, box, n = int(cfg.get("scale", 3)), cfg.get("colors", {}), v["box"], v["name"]
    pal = {
        c: tuple(
            int(q)
            for q in cv2.cvtColor(np.uint8([[[i * 179 // max(1, len(colors)), 200, 220]]]), cv2.COLOR_HSV2BGR)[0, 0]
        )
        for i, c in enumerate(colors)
    }
    r = crop(load(v["ref"])[0], box, s)
    there = {
        c for c, rng in colors.items() if color_mask(r, rng).any()
    }  # ignore の中にだけある色もあるので、白く塗る前に見る
    m, alpha = [
        i if i is None else cv2.resize(i, r.shape[1::-1], interpolation=cv2.INTER_AREA) for i in load(v["render"])
    ]
    cv2.imwrite(str(out / f"{n}_side.png"), np.hstack([r, m]))
    for part, (view, x0, y0, x1, y1) in cfg.get("zoom", {}).items():
        if view == n:
            k = 700 / (y1 - y0)
            z = [
                cv2.resize(
                    i[
                        round((y0 - box[1]) * s) : round((y1 - box[1]) * s),
                        round((x0 - box[0]) * s) : round((x1 - box[0]) * s),
                    ],
                    (round((x1 - x0) * k), 700),
                    interpolation=cv2.INTER_CUBIC,
                )
                for i in (r, m)
            ]
            cv2.imwrite(str(out / f"{part}_zoom.png"), np.hstack([z[0], np.zeros((700, 6, 3), np.uint8), z[1]]))
    res, got = measure(r, m, alpha, v, cfg)
    cols = [np.full_like(r, 255), np.full_like(r, 255)]
    for c, (p, q) in got["masks"].items():
        cols[0][p], cols[1][q] = pal[c], pal[c]
    sr, sm, er, em, nr, nm = [got[k] for k in ("sr", "sm", "er", "em", "nr", "nm")]
    cv2.imwrite(
        str(out / f"{n}_diff.png"),
        np.where(got["diff"][..., None], np.uint8(RED), got["m"] // 2 + 127).astype(np.uint8),
    )
    cv2.imwrite(str(out / f"{n}_outline.png"), paint(sr.shape, (sr & sm, GREY), (sr & ~sm, RED), (sm & ~sr, BLUE)))
    cv2.imwrite(
        str(out / f"{n}_lines.png"), paint(sr.shape, (fat(er & nr), GREY), (fat(em & ~nm), BLUE), (fat(er & ~nr), RED))
    )
    cv2.imwrite(str(out / f"{n}_color.png"), np.hstack(cols))
    parts = []
    for i, p in enumerate(cfg.get("parts", [])):
        if p["view"] != n:
            continue
        a_, b_ = got["masks"][p["color"]]
        x, y = blob(a_, box, p["box"], s), blob(b_, box, p["box"], s)
        e = {"name": p["name"], "view": n, "ref": x, "model": y}
        if x and y:
            e["move"] = [round(x["center"][i] - y["center"][i], 1) for i in (0, 1)]
            e["scale"] = [round(x["size"][i] / max(0.1, y["size"][i]), 2) for i in (0, 1)]
            if x["angle"] is not None and y["angle"] is not None:
                e["turn"] = round((x["angle"] - y["angle"] + 90) % 180 - 90, 1)
        if p.get("rows"):
            e["rows"] = {"ref": rows(a_, box, p["box"], p["rows"], s), "model": rows(b_, box, p["box"], p["rows"], s)}
        parts.append((i, e))
    return res, there, parts


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("views")
    ap.add_argument("--out")
    ap.add_argument("--shots", nargs="+", metavar="図の名前")
    a = ap.parse_args()
    cfg = json.loads(Path(a.views).read_text())
    if a.shots:
        print(*shots(cfg, a.shots))
        return
    if not a.out:
        ap.error("--out か --shots が要る")
    out, views = Path(a.out), cfg["views"]
    out.mkdir(parents=True, exist_ok=True)
    if odd := {p["view"] for p in cfg.get("parts", [])} - {v["name"] for v in views}:
        raise SystemExit(f"parts に、views に無い図の名前がある: {'、'.join(sorted(odd))}")
    with ProcessPoolExecutor(min(3, len(views))) as pool:
        got = list(pool.map(look, [(v, cfg, out) for v in views]))
    for c in cfg.get("colors", {}):
        if not any(c in there for _, there, _ in got):
            raise SystemExit(f"色 {c} は、設定画のどの図でも拾えない。範囲を直す")
    report = {
        "views": {v["name"]: q[0] for v, q in zip(views, got)},
        "parts": [e for _, e in sorted((p for q in got for p in q[2]), key=lambda p: p[0])],
    }
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    for n, r in report["views"].items():
        print(
            f"[{n}] 輪郭 IoU {r['silhouette_iou']}  ずれ 平均 {r['outline_px']['mean']}px / 95% {r['outline_px']['p95']}px  "
            f"線 設定画→モデル {r['lines']['ref_found_in_model']} モデル→設定画 {r['lines']['model_found_in_ref']}  "
            f"外側へ {r['outline_px']['model_outside']}px  領域の数 設定画 {r['regions'][0]} モデル {r['regions'][1]}  色の合わない面積 {r['diff_area']}"
        )
        for c, q in r["colors"].items():
            print(f"    {c:10} IoU {q['iou']}  面積比 {q['area_ratio']}  色差 {q['delta_e']}")
        if "ref_mirror" in r:
            k = r["ref_mirror"]
            print(
                f"    設定画の左右どうし: 輪郭 IoU {k['silhouette_iou']}  線 {k['lines']}  "
                + "  ".join(f"{c} {q}" for c, q in k["colors"].items())
            )
    for e in report["parts"]:
        warn = " (枠に接している。box を広げる)" if any(q and q["touches_box"] for q in (e["ref"], e["model"])) else ""
        print(f"  {e['name']}@{e['view']}: 動かす {e.get('move')}  倍率 {e.get('scale')}  回す {e.get('turn')}{warn}")
        for y, a_ in e.get("rows", {}).get("ref", {}).items():
            print(f"      y={y}: 設定画 [左, 右, 幅] {a_}  モデル {e['rows']['model'][y]}")
    each = {n: q["total"] for n, q in report["views"].items()}
    off = "  ".join(f"{n} {q['ignored']:.1%}" for n, q in report["views"].items() if q["ignored"])
    print(
        f"合計点 {np.mean(list(each.values())):.4f}  "
        + "  ".join(f"{n} {t:.4f}" for n, t in each.items())
        + (f"  比べていない割合 {off}" if off else "")
    )


if __name__ == "__main__":
    main()
