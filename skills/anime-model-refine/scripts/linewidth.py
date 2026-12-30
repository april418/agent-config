"""輪郭線の太さを、設定画と描画のシルエットに沿って測り、部位ごとに比べる。

    uv run python linewidth.py views.json gate.json

gate.json の "lines" に、部位の範囲と許す差（割合）を書く。範囲の中のシルエットを 1 画素おきにたどり、外の白と内側の色の間にある
暗い線の太さ（設定画の画素）を測って中央値を出す。1 画素より細い線は幅ではなく薄さに出るので、暗さの合計を線の色の暗さで割って太さに直す。
描画は、設定画と同じ細かさまで縮めてから測る。

    {"lines": [{"name": "腕", "view": "front", "box": [296, 380, 372, 470], "limit": 0.25}]}

線の幅は、部品ごとに殻を膨らませる量で決まる。どの部品も同じ割合でずれていれば、まとめて倍にする。
"""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from compare import load
from marks import known

UP = 6


def widths(im, box, ink=None):
    """シルエットの各点での線の太さと、線の色の明るさ（渡さなければ、測った中で最も暗い側の値）。"""
    x0, y0, x1, y1 = box
    big = cv2.resize(cv2.GaussianBlur(im, (0, 0), 0.4)[y0:y1, x0:x1], None, fx=UP, fy=UP, interpolation=cv2.INTER_CUBIC)
    g = cv2.cvtColor(big, cv2.COLOR_BGR2GRAY).astype(np.float32)
    mask = (cv2.GaussianBlur(big, (0, 0), 2).min(2) < 200).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    out = []
    for c in cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)[0]:
        c = c[:, 0].astype(float)
        if len(c) < 20 * UP:
            continue
        k = np.ones(15) / 15
        s = np.stack([np.convolve(np.r_[c[-7:, i], c[:, i], c[:7, i]], k, "valid") for i in (0, 1)], 1)
        t = np.gradient(s, axis=0)
        n = np.stack([-t[:, 1], t[:, 0]], 1) / np.maximum(np.linalg.norm(t, axis=1), 1e-6)[:, None]
        for p, d in zip(s[::UP], n[::UP], strict=True):
            if min(p[0], p[1], big.shape[1] - p[0], big.shape[0] - p[1]) < 2 * UP:
                continue
            r = np.arange(-3 * UP, 7 * UP + 1)
            q = (p + r[:, None] * d).astype(np.float32)
            a = cv2.remap(g, q[None, :, 0], q[None, :, 1], cv2.INTER_LINEAR, borderValue=255)[0]
            if a[:4].mean() < a[-4:].mean() - 1:  # 外側が白い向きにそろえる
                q = (p - r[:, None] * d).astype(np.float32)
                a = cv2.remap(g, q[None, :, 0], q[None, :, 1], cv2.INTER_LINEAR, borderValue=255)[0]
            if a[:4].mean() < 225:
                continue
            i = int(np.argmin(a[: 6 * UP]))
            inner = np.median(a[min(i + int(2.2 * UP), len(a) - 6) : min(i + int(3.4 * UP), len(a))])
            if inner - a[i] < 25:  # 内側が線と同じくらい暗い面では、線の幅が決まらない
                continue
            out.append(
                (
                    np.clip(255 - a[max(i - 3 * UP, 0) : i], 0, None).sum(),
                    np.clip(inner - a[i : i + 3 * UP], 0, None).sum(),
                    inner,
                    a[i],
                )
            )
    if not out:
        return np.empty(0), ink
    o, n, inner, core = np.array(out).T
    ink = float(np.percentile(core, 5)) if ink is None else ink
    ok = inner > ink + 25
    return (o[ok] / (255 - ink) + n[ok] / (inner[ok] - ink)) / UP, ink


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("views")
    ap.add_argument("gate")
    a = ap.parse_args()
    cfg, gate = json.loads(Path(a.views).read_text()), json.loads(Path(a.gate).read_text())
    k, bad, img = cfg.get("scale", 3), False, {}
    for v in cfg["views"]:
        im = load(v["render"])[0]
        img[v["name"]] = (
            v["box"],
            load(v["ref"])[0],
            cv2.resize(im, (im.shape[1] // k, im.shape[0] // k), interpolation=cv2.INTER_AREA),
        )
    if not gate.get("lines"):
        raise SystemExit("測る所が無い。gate.json の lines を確かめる")
    known(gate, "lines", "name", "view", "box", "limit")
    for m in gate["lines"]:
        (ox, oy, *_), ref, mdl = img[m["view"]]
        x0, y0, x1, y1 = m["box"]
        r, ink = widths(ref, m["box"])
        s, _ = widths(mdl, (x0 - ox, y0 - oy, x1 - ox, y1 - oy), ink)
        if len(r) < 8 or len(s) < max(8, 0.6 * len(r)):  # 線の無い縁は測れずに抜けるので、点の数でも見る
            bad = True
            why = (
                "設定画に測れる線が無い。範囲を直す"
                if len(r) < 8
                else "描画の縁に線の無い所がある。gaps.py で場所を見る"
            )
            print(f"LINE {m['name']}: 測れた点が少ない（設定画 {len(r)}、描画 {len(s)}）。{why} 不合格")
            continue
        q = float(np.median(s) / np.median(r))
        ng = abs(q - 1) > m.get("limit", 1e9)
        bad |= ng
        print(
            f"LINE {m['name']}: 太さ 設定画 {np.median(r):.2f}px 描画 {np.median(s):.2f}px 比 {q:.2f}（{len(r)} 点と {len(s)} 点）"
            + (" 不合格" if ng else "")
        )
    if bad:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
