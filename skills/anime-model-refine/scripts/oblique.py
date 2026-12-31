"""斜めの設定画とモデルを、部位ごとに向き・縮尺・位置を合わせてから比べる。

    uv run python oblique.py views.json --out 出力先 --render "blender -b out/model.blend --python-exit-code 1 -P scripts/render.py --" [--keep | --pose 向き.json]

正面・側面・背面だけに合わせた形は、その間の向きで崩れても数字に出ない。斜めの設定画は描かれた向きが分からず、
顔と胴で向きが違い、ポーズも立ち絵と違うことが多いので、全身ではなく部位ごとに合わせる。
views.json に次の項目を足しておく（座標は設定画の画素、at はモデルの座標）:
  "oblique": {
    "figures": [{"name": "FL", "ref": "reference/diagonal.png", "crop": [20, 0, 420, 1024], "az": [20, 56]}],
    "parts": {"head": {"at": [-150, 10, 150, 240]}, "face": {"at": [-62, 130, 78, 250], "colors": {"hair": [...], "iris": [...], "skin": [...]}},
              "body": {"at": [-120, 236, 120, 420], "drop": "hair"}},
    "height": 973, "top": 10
  }
crop は 1 体分の範囲、az は探す方位角の範囲、height は頭頂から靴底までのモデルの高さ、top は頭頂の Y（省くと 10）、drop は比べない色（手前に垂れて体を隠す髪など）、
部位に "roll": [-15, 15] のように書くと、首をかしげて描いた図に合わせて、画面の中の傾き（度）も探す。
部位の "limit" は、その部位の合計の平均の下限。下回ると終了コード 1 で終わる。向きを合わせ直すと値が動くので、--keep か --pose を付けたときだけ比べる。
部位の colors は、その部位で全体の colors の代わりに使う色。顔は、髪・瞳・肌の色だけで、頭とは別の部位にする。アニメの設定画では、顔だけが正面寄りに描かれていることがある。
--render のコマンドの後ろに「出力.png 方位角 x0 x1 y0 y1 倍率 表情」を続けて呼ぶ。環境変数 RENDER_ALPHA=1 で背景を透明にする。
--keep を付けると、出力先の oblique.json にある向きと縮尺を使い回す（新しく足した部位だけは探す）。形を直した前後を比べるときは、合わせ直すと差が隠れるので必ず付ける。
--pose は、別の場所に保存した oblique.json を使う。リポジトリに入れておけば、まっさらな複製でも同じ条件で採点できる。書き換えはしない。
「範囲の端」と出たら、本当の向きは範囲の外にある。az を広げて探し直す。

出力: oblique.json（向き・縮尺・点数）、oblique_<部位>.png（上から設定画、モデル、輪郭の差。灰=一致、赤=設定画だけ、青=描画だけ）、
oblique_<部位>_lines.png（線だけを重ねた絵。黒=一致、赤と青は同じ意味）。縞や縁の線が何画素ずれているかは、線の絵で読む。
"""

import argparse
import itertools
import json
import os
import shlex
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from compare import color_mask, differ, dist, edges, iou, load
from pending import mark

S = 3  # モデルの 1 単位あたりの画素


def figure(f):
    """1 体を切り出し、線で囲まれた体の範囲と一緒に返す。"""
    x0, y0, x1, y1 = f["crop"]
    im = load(f["ref"])[0][y0:y1, x0:x1]
    ink = ((cv2.cvtColor(im, cv2.COLOR_BGR2GRAY) < 150) | (cv2.cvtColor(im, cv2.COLOR_BGR2HSV)[..., 1] > 60)).astype(
        np.uint8
    )
    f0 = cv2.copyMakeBorder(1 - ink, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=1)
    cv2.floodFill(f0, None, (0, 0), 2)
    m = cv2.morphologyEx((f0[1:-1, 1:-1] != 2).astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    st = cv2.connectedComponentsWithStats(m)
    m = st[1] == 1 + st[2][1:, 4].argmax()
    return im, m, np.flatnonzero(m.any(1))[[0, -1]]


def matrix(t, s, x0, y0):
    """モデルの座標 (x0, y0) から 1 単位 s 画素で描いた絵の画素を、設定画の画素に移す行列。t は (縮尺, X=0 の位置, Y=0 の位置, 傾き) で、傾きは省ける。"""
    g, x, y = t[:3]
    r = np.radians(t[3]) if len(t) > 3 else 0
    c, q, u, v = g * np.cos(r), g * np.sin(r), x0 + 0.5 / s, y0 + 0.5 / s
    return np.float32([[c / s, -q / s, c * u - q * v + x - 0.5], [q / s, c / s, q * u + c * v + y - 0.5]])


def turn(t, g, r, at):
    """at を動かさずに、縮尺を g、傾きを r に変える。"""
    a, b = [k * np.exp(1j * np.radians(d)) * complex(*at) for k, d in ((t[0], t[3]), (g, r))]
    return [g, t[1] + (a - b).real, t[2] + (a - b).imag, r]


def place(im, mask, box, t):
    """設定画を、モデルの座標の枠に置き直す。t は matrix と同じ。"""
    x0, y0, x1, y1 = box
    m = matrix(t, S, x0, y0)
    size = (round((x1 - x0) * S), round((y1 - y0) * S))
    a = cv2.warpAffine(im, m, size, flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderValue=(255, 255, 255))
    b = cv2.warpAffine(mask.astype(np.uint8) * 255, m, size, flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP) > 127
    return a, b


def score(ref, sr, model, sm, colors, drop):
    if drop:
        # どちらかで隠れている所は、両方から外す。片方ずつ外すと、髪の位置の違いが体の形の違いに数えられる
        hide = np.any(
            [
                cv2.dilate(color_mask(i, colors[drop]).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
                for i in (ref, model)
            ],
            0,
        )
        sr, sm = sr & ~hide, sm & ~hide
        ref, model = [np.where(hide[..., None], 255, i).astype(np.uint8) for i in (ref, model)]
    near = cv2.dilate((sr | sm).astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    c = [iou(p, color_mask(model, r)) for n, r in colors.items() if n != drop and (p := color_mask(ref, r)).sum() > 200]
    er, em = edges(ref) & near, edges(model) & near
    v = {
        "silhouette": iou(sr, sm),
        "color": round(float(np.mean(c)), 3) if c else None,
        "diff_area": round(float(differ(ref, model, near, S).sum() / max(1, sr.sum())), 3),
        "lines": round(float((er & (dist(em) <= 2 * S)).sum() / max(1, er.sum())), 3),
    }
    v["total"] = round(v["silhouette"] + (v["color"] or 0) + 1 - v["diff_area"] + 0.5 * v["lines"], 4)
    return v, sr, sm


class Small:
    """位置合わせの途中で使う、3 分の 1 に縮めた面。輪郭と色の面だけを比べる。"""

    def __init__(self, im, mask, model, sm, box, colors, drop):
        self.box, self.size = box, (round(box[2] - box[0]), round(box[3] - box[1]))
        small = lambda m: cv2.resize(m.astype(np.float32), self.size, interpolation=cv2.INTER_AREA) > 0.5
        self.a, self.b = [mask], [small(sm)]
        for n, r in colors.items():
            p, q = color_mask(im, r) & mask, color_mask(model, r) & sm
            if n == drop:  # 比べない色は、輪郭からも外す
                self.a[0], self.b[0] = self.a[0] & ~p, self.b[0] & ~small(q)
            elif p.sum() > 40:
                self.a.append(p)
                self.b.append(small(q))
        self.a = np.dstack([m.astype(np.uint8) * 255 for m in self.a])

    def put(self, t, pad=0):
        m = matrix(t, 1, self.box[0] - pad, self.box[1] - pad)
        size = (self.size[0] + 2 * pad, self.size[1] + 2 * pad)
        return [
            cv2.warpAffine(self.a[..., i], m, size, flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP) > 127
            for i in range(self.a.shape[2])
        ]

    def value(self, t):
        v = [(p & q).sum() / max(1, (p | q).sum()) for p, q in zip(self.put(t), self.b)]
        return float(v[0] + (np.mean(v[1:]) if len(v) > 1 else 0))

    def fit(self, t0, roll):
        """縮尺と傾きごとに、輪郭と色の重なりが最大になる位置を総当たりで求め、良いもの 4 つを細かく詰める。"""
        pad, first, at = 24, [], ((self.box[0] + self.box[2]) / 2, (self.box[1] + self.box[3]) / 2)
        for e, r in itertools.product(
            np.arange(0.92, 1.081, 0.02 if not roll else 0.04), np.arange(roll[0], roll[1] + 1, 5) if roll else [0]
        ):
            t = turn([*t0, 0], t0[0] * e, r, (0, at[1]))
            v = 0
            for k, (q, b) in enumerate(zip(self.put(t, pad), self.b)):
                q, b = q.astype(np.float32), b.astype(np.float32)
                i, n = [cv2.matchTemplate(q, w, cv2.TM_CCORR) for w in (b, np.ones_like(b))]
                v = v + i / np.maximum(n + b.sum() - i, 1) / (max(1, len(self.b) - 1) if k else 1)
            y, x = np.unravel_index(v.argmax(), v.shape)
            far = t[0] * np.exp(1j * np.radians(r)) * complex(x - pad, y - pad)
            first.append((v.max(), (t[0], t[1] + far.real, t[2] + far.imag, r)))
        first.sort(key=lambda q: -q[0])
        return max((self.climb(t, t0[0], at, roll) for _, t in first[:4]), key=lambda q: q[0])

    def climb(self, t, g, at, roll):
        """縮尺は、全身の高さから決めた g の 8% 以内に留める。留めないと、向きが違っても拡大と縮小で点が上がる。"""
        t, v = list(t), self.value(t)
        for step in (3, 1, 0.4):
            moved = True
            while moved:
                moved = False
                for i, d in (
                    (1, step),
                    (1, -step),
                    (2, step),
                    (2, -step),
                    (0, 0.006 * step),
                    (0, -0.006 * step),
                    *(((3, step / 2), (3, -step / 2)) if roll else ()),
                ):
                    u = list(t)
                    u[i] += d
                    if i in (0, 3):
                        u = turn(t, u[0], u[3], at)
                    if (
                        abs(u[0] / g - 1) <= 0.08
                        and (not roll or roll[0] <= u[3] <= roll[1])
                        and (w := self.value(u)) > v
                    ):
                        v, t, moved = w, u, True
        return v, [float(q) for q in t]


def lines(ref, model):
    """設定画と描画の線を 1 枚に重ねる。"""
    a, b = [
        cv2.Canny(cv2.GaussianBlur(cv2.cvtColor(i, cv2.COLOR_BGR2GRAY), (0, 0), 1), 60, 140) > 0 for i in (ref, model)
    ]
    im = np.full((*a.shape, 3), 255, np.uint8)
    im[a & ~b], im[b & ~a], im[a & b] = (60, 60, 230), (230, 120, 40), (0, 0, 0)
    return im


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("views")
    ap.add_argument("--out", required=True)
    ap.add_argument("--render", required=True)
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--pose")
    a = ap.parse_args()
    cfg, out = json.loads(Path(a.views).read_text()), Path(a.out)
    ob, colors = cfg["oblique"], cfg["colors"]
    if odd := {k for q in ob["parts"].values() for k in q} - {"at", "roll", "drop", "colors", "limit"}:
        raise SystemExit(f"views.json の oblique の部位に、知らない項目がある: {'、'.join(sorted(odd))}")
    mark(out / f"oblique_{p}{k}.png" for p in ob["parts"] for k in ("", "_lines"))
    fixed = a.pose or (out / "oblique.json" if a.keep else None)
    pose, low = json.loads(Path(fixed).read_text()) if fixed else {}, []
    figs = {f["name"]: (f, *figure(f)) for f in ob["figures"]}
    if a.pose and (odd := [f"{p} の {n}" for p in ob["parts"] for n in figs if n not in pose.get(p, {})]):
        raise SystemExit(
            f"{a.pose} に向きが無い: {'、'.join(odd)}。このファイルを出力先の oblique.json に写し、--keep で流すと、足りない向きだけを探す。できた oblique.json を写し直す"
        )
    dropped = {part["drop"] for part in ob["parts"].values() if part.get("drop")}
    for c, r in colors.items():  # 背中だけの飾りのように、斜めの図に写らない色もある
        if not any((color_mask(im, r) & mask).any() for _, im, mask, _ in figs.values()):
            if c in dropped:
                raise SystemExit(f"比べない色 {c} は、斜めのどの図でも拾えない。範囲を直す")
            print(f"色 {c} は、斜めのどの図にも無い。写っているはずなら、範囲を直す")
    for p, part in ob["parts"].items():
        for c, r in part.get("colors", {}).items():
            if not any((color_mask(im, r) & mask).any() for _, im, mask, _ in figs.values()):
                raise SystemExit(f"{p} の色 {c} は、斜めのどの図でも拾えない。範囲を直す")
    keep = lambda p, n: n in pose.get(p, {})
    shots = {
        (p, n, z): None
        for p in ob["parts"]
        for n, q in figs.items()
        for z in ([pose[p][n]["az"]] if keep(p, n) else range(q[0]["az"][0], q[0]["az"][1] + 1, 4))
    }
    tmp, args = Path(tempfile.mkdtemp()), []
    for p, n, z in shots:
        x0, y0, x1, y1 = ob["parts"][p]["at"]
        args += [str(tmp / f"{p}_{n}_{z}.png"), *map(str, (z, x0, x1, y0, y1, S)), "neutral"]
    r = subprocess.run(
        shlex.split(a.render) + args,
        env={**os.environ, "RENDER_ALPHA": "1"},
        capture_output=True,
        text=True,
        check=False,
    )
    if r.returncode:
        raise SystemExit(r.stdout[-1500:] + r.stderr[-1500:])
    for p, part in ob["parts"].items():
        cols, thin, box, tints, drop, roll = (
            [],
            [],
            part["at"],
            part.get("colors", colors),
            part.get("drop"),
            part.get("roll"),
        )
        for n, (_, im, mask, (top, bottom)) in figs.items():
            g = (bottom - top) / ob["height"]
            high = top - ob.get("top", 10) * g  # 設定画で、モデルの Y=0 が来る位置
            x = np.flatnonzero(mask[top : top + (bottom - top) // 4].any(0)).mean()

            def fit(z, p=p, n=n, im=im, mask=mask, t0=(g, x, high), box=box, tints=tints, drop=drop, roll=roll):
                model, alpha = load(tmp / f"{p}_{n}_{z}.png")
                t = (
                    pose[p][n]["place"]
                    if keep(p, n)
                    else Small(im, mask, model, alpha > 127, box, tints, drop).fit(t0, roll)[1]
                )
                return score(*place(im, mask, box, t), model, alpha > 127, tints, drop), t, model

            zs = [q[2] for q in shots if q[:2] == (p, n)]
            with ThreadPoolExecutor(6) as pool:
                tried = dict(zip(zs, pool.map(fit, zs)))
            z = max(zs, key=lambda q: tried[q][0][0]["total"])
            (v, sr, sm), t, model = tried[z]
            end = "（範囲の端）" if len(zs) > 1 and z in (zs[0], zs[-1]) else ""
            pose.setdefault(p, {})[n] = {"az": z, "place": t, **v}
            tilt = f"  傾き {t[3]:.1f} 度" if roll and len(t) > 3 else ""
            print(
                f"{p} {n}: 向き {z} 度{end}{tilt}  輪郭 {v['silhouette']}  色 {v['color']}  色の合わない面積 {v['diff_area']}  線 {v['lines']}  合計 {v['total']}"
            )
            over = np.full((*sr.shape, 3), 255, np.uint8)
            over[sr & sm], over[sr & ~sm], over[sm & ~sr] = (195, 195, 195), (60, 60, 230), (230, 120, 40)
            ref = place(im, mask, box, t)[0]
            cols.append(np.vstack([ref, model, over]))
            thin.append(lines(ref, model))
        cv2.imwrite(str(out / f"oblique_{p}.png"), np.hstack(cols))
        cv2.imwrite(str(out / f"oblique_{p}_lines.png"), np.hstack(thin))
        mean, least = np.mean([pose[p][n]["total"] for n in figs]), part.get("limit")
        ng = fixed is not None and least is not None and not mean >= least
        low += [p] * ng
        print(f"{p} の平均 {mean:.4f}" + (f"（下限 {least}）" if least else "") + (" 不合格" if ng else ""))
    (out / "oblique.json").write_text(json.dumps(pose, ensure_ascii=False, indent=1))
    if low:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
