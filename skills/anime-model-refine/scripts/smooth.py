"""部品を外した下の面に、段・折れ目・浮いた板が残っていないかを測る。

    blender -b 下書き.blend --python-exit-code 1 -P smooth.py -- gate.json [出力.png]

髪や服をかぶせたまま見ていると、下の体の面が上の部品の位置に合わせて段になっていても気づかない。部品を外した状態で、向きごとに
見える面の奥行きと法線を光線で読み、まわりとならした面との差を面積の割合で出す。

gate.json の "smooth" に書く。座標は設定画の画素で、x は左右の中心から、d は左側面図の横の位置、y は下向きの高さ。

    {"unit": {"m_per_px": 0.00175, "ground": 983, "axis": 565},
     "smooth": [{"name": "素体の頭", "show": ["Head", "Face", "Ear.*"], "at": [0, 565], "y": [118, 250], "width": 130,
                 "dirs": [0, 35, -35, 65, 90, 135, 180, "0:35"], "skip": [{"x": [-9, 9], "d": [490, 545], "y": [203, 226]}],
                 "limit": {"angle": 0.05, "step": 0.1}}]}

- show は測る部品の名前（* が使える）。下の面だけでなく、その上に貼った表情の絵なども入れる。浮いた板の縁が段として出る。
  手前と奥に重なって見える部品（腕と胴、あごと首など）は、境目も段に数える。別の項目に分けて測るか、境目を skip に入れる
- "expr": "joy" のように書くと、その名前のシェイプキーを 1 にして測る。口を開けた表情は、絵の板と下の面が別々に動いて縁が浮くことがある
- dirs は向き。正面が 0、キャラクターの左の真横が 90 で、見上げるときは "0:35"、見下ろすときは "0:-35" と書く。あごの裏は水平からは見えない
- skip は、鼻や耳のように形がもともと急に曲がる所。箱の中の面は数えない
- angle は、面の向きが半径 2.5px でならした向きから 3 度を超えて外れる面積の割合。折れ目と、細かい波で増える。
  陰影用に法線を書き換えた部品は、書き換えた法線で測る。その部品の波は step にだけ出る
- step は、奥行きが半径 1.5px でならした面から 0.05px を超えて外れる面積の割合。段と、浮いた板の縁で増える
- limit を超えるか、数えた面が無い向きがあると、終了コードが 1 になる。どこまでなめらかなら足りるかは形によるので、直した後の値の 1.5〜2 倍に置く。
  直す前の値が無い、初めて作る面では、angle 0.05・step 0.1 から始め、通ったら同じように締める
裏面を消した材質の面は、カメラを向いたものだけを見えるものとして扱う。

出力の画像は、上から、面の陰影、向きの外れ（赤が 8 度以上）、奥行きの外れ（赤が 0.3px 以上）。
白い所は数えていない。面の無い所のほか、skip の箱の中、輪郭と箱の縁から 4px、カメラから見て約 70 度より寝た面も白くなる。縁の近くの段は、別の向きで測る。
"""

import argparse
import fnmatch
import json
import os
import sys

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.interpolate import poly_3d_calc

K = 2  # 1px あたりの光線の数
TURN, RISE = (2.5, 3.0), (1.5, 0.05)  # ならす半径（px）と、外れたとみなす差（度、px）
EDGE = 4  # 輪郭からこの距離（px）までは、ならす相手が片側にしか無いので数えない
FACING = 0.35  # カメラから見て寝ている面（約 70 度より斜め）は、わずかな丸みでも奥行きが大きく変わるので数えない
HEAT = (
    np.array(
        [
            (48, 18, 59),
            (70, 107, 227),
            (40, 187, 236),
            (49, 242, 153),
            (163, 253, 60),
            (237, 208, 58),
            (251, 128, 34),
            (210, 49, 5),
            (122, 4, 2),
        ]
    )
    / 255
)


def check(rows):
    """書き間違えた項目があれば止める。そのままだと、測らないか、比べずに合格になる。"""
    if not rows:
        raise SystemExit("測る所が無い。gate.json の smooth を確かめる")
    for c in rows:
        odd = set(c) - {"name", "expr", "show", "at", "y", "width", "dirs", "skip", "limit"}
        odd |= {k for box in c.get("skip", []) for k in box} - {"x", "d", "y"}
        odd |= set(c.get("limit", {})) - {"angle", "step"}
        if odd:
            raise SystemExit(f"gate.json の smooth に、知らない項目がある: {'、'.join(sorted(odd))}")
        if not c["dirs"]:
            raise SystemExit(f"{c['name']} の dirs が空")


def mesh(patterns, expr):
    """部品をまとめた頂点・面・角ごとの法線・面の法線と、裏面を消した面の印。"""
    names = [o.name for o in bpy.data.objects if o.type == "MESH"]
    if odd := [p for p in patterns if not any(fnmatch.fnmatchcase(n, p) for n in names)]:
        raise SystemExit(f"部品が見つからない: {'、'.join(odd)}")
    verts, faces, corner, normal, cull = [], [], [], [], []
    keys = [k for o in bpy.data.objects if o.type == "MESH" and o.data.shape_keys for k in o.data.shape_keys.key_blocks]
    if expr and expr not in {k.name for k in keys}:
        raise SystemExit(f"表情が見つからない: {expr}")
    for k in keys:
        k.value = float(k.name == expr)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    for o in bpy.data.objects:
        if o.type != "MESH" or not any(fnmatch.fnmatchcase(o.name, p) for p in patterns):
            continue
        me, n = o.evaluated_get(dg).to_mesh(), len(verts)
        turn = o.matrix_world.to_3x3().inverted_safe().transposed()
        verts += [o.matrix_world @ v.co for v in me.vertices]
        one = [bool(m and m.use_backface_culling) for m in me.materials] or [False]
        ways = [(turn @ c.vector).normalized() for c in me.corner_normals]
        for p in me.polygons:
            faces.append([n + i for i in p.vertices])
            corner.append(ways[p.loop_start : p.loop_start + p.loop_total])
            normal.append((turn @ p.normal).normalized())
            cull.append(one[min(p.material_index, len(one) - 1)])
    if not faces:
        raise SystemExit(f"部品に面が無い: {'、'.join(patterns)}")
    return verts, faces, corner, np.array(normal), np.array(cull)


def axes(view):
    """向きの書き方（方位角、または "方位角:見上げる角"）から、画面の右・上・奥の向き。"""
    a, e = np.radians([float(v) for v in (*str(view).split(":"), 0)][:2])
    right, away = [np.cos(a), np.sin(a), 0], [-np.sin(a) * np.cos(e), np.cos(a) * np.cos(e), np.sin(e)]
    return np.array(right), np.cross(right, away), np.array(away)


def look(parts, c, view, unit):
    """1 つの向きから見た面の、奥行き・法線・位置（x, d, y）。面の無い所の奥行きは nan。"""
    verts, faces, corner, normal, cull = parts
    s, (right, up, away) = unit["m_per_px"], axes(view)
    keep = np.flatnonzero(~(cull & (normal @ away > 0)))
    tree = BVHTree.FromPolygons(verts, [faces[i] for i in keep])
    h = np.arange(-c["width"] / 2, c["width"] / 2, 1 / K) + 0.5 / K
    y = np.arange(c["y"][0], c["y"][1], 1 / K) + 0.5 / K
    z, n, at = (np.full((len(y), len(h), *m), np.nan) for m in ((), (3,), (3,)))
    mid = sum(c["y"]) / 2
    start = np.array([c["at"][0], c["at"][1] - unit["axis"], unit["ground"] - mid]) * s - away * 2
    way = Vector(away)
    for i, v in enumerate(y):
        row = start + up * (mid - v) * s
        for j, u in enumerate(h):
            p, _, f, far = tree.ray_cast(Vector(row + right * u * s), way)
            if p is None:
                continue
            f = keep[f]
            w = poly_3d_calc([verts[k] for k in faces[f]], p)
            z[i, j], n[i, j] = far / s, sum((q * k for q, k in zip(corner[f], w, strict=True)), Vector())
            at[i, j] = p.x / s, p.y / s + unit["axis"], unit["ground"] - p.z / s
    return z, n / np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-9), at


def blur(q, w, radius):
    """重み w のある所だけを使って、半径 radius px のガウス関数でならす。"""
    t = np.arange(-int(3 * radius * K), int(3 * radius * K) + 1)
    k = np.exp(-0.5 * (t / (radius * K)) ** 2)

    def pull(v):
        for ax in (0, 1):
            v = np.apply_along_axis(lambda line: np.convolve(np.pad(line, len(t) // 2), k, "valid"), ax, v)
        return v

    total = np.maximum(pull(w), 1e-9)
    if q.ndim == 2:
        return pull(q * w) / total
    return np.stack([pull(q[..., i] * w) / total for i in range(q.shape[-1])], -1)


def inside(mask, r):
    """印の縁から r px より内側。"""
    m = np.pad(mask, r * K)
    for ax in (0, 1):
        m = np.lib.stride_tricks.sliding_window_view(m, 2 * r * K + 1, ax).all(-1)
    return m


def heat(v, top, use):
    t = np.clip(v / top, 0, 1) * (len(HEAT) - 1)
    i = np.minimum(t.astype(int), len(HEAT) - 2)
    c = HEAT[i] + (HEAT[i + 1] - HEAT[i]) * (t - i)[..., None]
    return np.where(use[..., None], c, 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("gate")
    ap.add_argument("out", nargs="?")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    with open(a.gate, encoding="utf-8") as f:
        cfg = json.load(f)
    check(cfg.get("smooth"))
    bad, sheets = False, []
    for c in cfg["smooth"]:
        parts, area, off, cells = mesh(c["show"], c.get("expr")), 0, np.zeros(2), []
        for view in c["dirs"]:
            z, n, at = look(parts, c, view, cfg["unit"])
            seen = np.isfinite(z)
            good = seen.copy()
            for box in c.get("skip", []):
                hit = np.ones_like(seen)
                for key, i in (("x", 0), ("d", 1), ("y", 2)):
                    lo, hi = box.get(key, (-np.inf, np.inf))
                    hit &= (np.nan_to_num(at[..., i], nan=1e9) >= lo) & (np.nan_to_num(at[..., i], nan=1e9) <= hi)
                good &= ~hit
            z, n, (right, _, away) = np.nan_to_num(z), np.nan_to_num(n), axes(view)
            use, w = inside(good, EDGE) & (n @ -away > FACING), good.astype(float)
            flat = blur(n, w, TURN[0])
            flat /= np.maximum(np.linalg.norm(flat, axis=-1, keepdims=True), 1e-9)
            turn = np.degrees(np.arccos(np.clip((flat * n).sum(-1), -1, 1)))
            low = z - blur(z, w, RISE[0])
            rise = np.abs(low - blur(low, w, RISE[0]))  # 2 回引くと、面の曲がりは消えて、細かい凹凸だけが残る
            hit = np.array([(turn > TURN[1])[use].sum(), (rise > RISE[1])[use].sum()])
            area, off, blank = area + use.sum(), off + hit, not use.any()
            bad |= blank
            print(
                f"  {c['name']} {view!s:>6} 度  向き {hit[0] / max(use.sum(), 1):.3f}  段 {hit[1] / max(use.sum(), 1):.3f}  数えた面積 {use.sum() / K**2:.0f}px²"
                + (
                    "  不合格 数えた面が無い。at・y・width・skip と、面の表裏を確かめる。見える幅が 9px に満たない向きは、測れないので dirs から外す"
                    if blank
                    else ""
                )
            )
            light = right * np.sin(0.5) - away * np.cos(0.5) + [0, 0, 0.9]
            light /= np.linalg.norm(light)
            clay = np.where(seen, 0.25 + 0.65 * np.clip(n @ light, 0, 1), 1)
            cells.append(np.vstack([np.repeat(clay[..., None], 3, -1), heat(turn, 8, use), heat(rise, 0.3, use)]))
        share = off / max(area, 1)
        for k, v in zip(("angle", "step"), share, strict=True):
            top = c.get("limit", {}).get(k)
            over = top is not None and v > top
            bad |= over
            print(
                f"SMOOTH {c['name']} {k} {v:.3f}（{'上限なし' if top is None else f'上限 {top}'}）{' 不合格' if over else ''}"
            )
        sheets.append(np.hstack(cells))
    if a.out:
        wide = max(s.shape[1] for s in sheets)
        px = np.vstack([np.pad(s, ((0, 4), (0, wide - s.shape[1]), (0, 0)), constant_values=1) for s in sheets])
        im = bpy.data.images.new("smooth", px.shape[1], px.shape[0])
        im.pixels.foreach_set(np.dstack([px, np.ones(px.shape[:2])])[::-1].astype(np.float32).ravel())
        im.filepath_raw, im.file_format = os.path.abspath(a.out), "PNG"
        im.save()
        print("SHEET", a.out)
    sys.exit(int(bad))


main()
