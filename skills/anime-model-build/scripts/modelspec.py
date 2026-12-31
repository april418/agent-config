"""書き出した GLB / VRM の仕様（面数・材質の枠・骨・画像）を数え、穴と黒くなる面を探す。販売ページや受け渡しの説明に写す。

    uv run python modelspec.py モデル.glb [--json spec.json] [--allow-open 名前 ...]

- 三角形、部品（骨や表情で動くもの／動かないもの）、材質の枠、骨、画像の大きさを数える。材質の枠は、部品ごとの材質の数の合計である
- 三角形・部品・材質の枠・骨だけで見た、VRChat の性能ランクの目安を出す。揺れ骨や画像のメモリは GLB から決まらないので見ない。
  上限は 2026-12-31 に公式の表から写した。使う前に最新の値を確かめる
  https://creators.vrchat.com/avatars/avatar-performance-ranking-system/
- 開いた縁: 1 つの面にしか使われていない辺。同じ位置の頂点は 1 つにまとめてから数える。袖口や髪の板では正しいので、部品ごとの数だけを出す。
  閉じているはずの部品に出たら穴である
- 向きの食い違い: 隣り合う面が同じ辺を同じ向きに使っている所。片方の面が裏返っている
- 黒くなる面: 頂点の法線が 0 か数でない所。エンジンで黒い破片に見える

向きの食い違いか黒くなる面があれば終了コード 1。
"""

import argparse
import json
import struct
import sys
from collections import Counter

import numpy as np

KIND = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
RANK = ("Excellent", "Good", "Medium", "Poor")
LIMIT = {
    "PC": {
        "三角形": (32000, 70000, 70000, 70000),
        "動く部品": (1, 2, 8, 16),
        "動かない部品": (4, 8, 16, 24),
        "材質の枠": (4, 8, 16, 32),
        "骨": (75, 150, 256, 400),
    },
    "モバイル": {
        "三角形": (7500, 10000, 15000, 20000),
        "動く部品": (1, 1, 2, 2),
        "動かない部品": (1, 1, 2, 2),
        "材質の枠": (1, 1, 2, 4),
        "骨": (75, 90, 150, 150),
    },
}


def load(path):
    with open(path, "rb") as f:
        b = f.read()
    if b[:4] != b"glTF":
        sys.exit("GLB / VRM ではない")
    n = struct.unpack("<I", b[12:16])[0]
    return json.loads(b[20 : 20 + n]), b[28 + n :]


def read(g, b, i):
    a = g["accessors"][i]
    if "bufferView" not in a or "sparse" in a:
        sys.exit("メッシュの持ち方に対応していない（圧縮か sparse）")
    v, t, w = g["bufferViews"][a["bufferView"]], np.dtype(KIND[a["componentType"]]), WIDTH[a["type"]]
    size = t.itemsize * w
    start, step = v.get("byteOffset", 0) + a.get("byteOffset", 0), v.get("byteStride", size)
    raw = np.frombuffer(b, "u1", step * (a["count"] - 1) + size, start)
    return np.lib.stride_tricks.as_strided(raw, (a["count"], size), (step, 1)).copy().view(t).reshape(a["count"], w)


def faces(g, b, prim):
    count = g["accessors"][prim["attributes"]["POSITION"]]["count"]
    i = read(g, b, prim["indices"])[:, 0].astype(np.int64) if "indices" in prim else np.arange(count)
    mode = prim.get("mode", 4)
    if mode == 4:
        return i[: len(i) // 3 * 3].reshape(-1, 3)
    if mode in (5, 6):
        n = np.arange(max(0, len(i) - 2))
        a = (
            np.stack([i[n + n % 2], i[n + 1 - n % 2], i[n + 2]], 1)
            if mode == 5
            else np.stack([i[n * 0], i[n + 1], i[n + 2]], 1)
        )
        return a
    return np.zeros((0, 3), np.int64)


def picture(g, b, m):
    """PNG か JPEG の縦横。読めなければ None。"""
    if "bufferView" not in m:
        return None
    v = g["bufferViews"][m["bufferView"]]
    d = b[v.get("byteOffset", 0) :][: v["byteLength"]]
    if d[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", d[16:24])
    k = 2
    while d[:2] == b"\xff\xd8" and k + 9 < len(d) and d[k] == 0xFF:
        if 0xC0 <= d[k + 1] <= 0xCF and d[k + 1] not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack(">HH", d[k + 5 : k + 9])
            return w, h
        k += 2 + struct.unpack(">H", d[k + 2 : k + 4])[0]
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model")
    ap.add_argument("--json")
    ap.add_argument("--allow-open", nargs="*", default=[], help="開いた縁があって正しい部品。一覧に出さない")
    a = ap.parse_args()
    g, b = load(a.model)
    spec = dict.fromkeys(LIMIT["PC"], 0)
    spec["骨"] = len({j for s in g.get("skins", []) for j in s["joints"]})
    bad, parts = 0, []
    for node in g.get("nodes", []):
        if "mesh" not in node:
            continue
        mesh = g["meshes"][node["mesh"]]
        prims = [p for p in mesh["primitives"] if p.get("mode", 4) >= 4]
        if not prims:
            continue
        name = node.get("name") or mesh.get("name", "?")
        spec["動く部品" if "skin" in node or any(p.get("targets") for p in prims) else "動かない部品"] += 1
        spec["材質の枠"] += len(prims)
        points, tris, dark, at = [], [], 0, 0
        for p in prims:
            v, f = read(g, b, p["attributes"]["POSITION"]), faces(g, b, p)
            if "NORMAL" in p["attributes"]:
                n = np.linalg.norm(read(g, b, p["attributes"]["NORMAL"]).astype(float), axis=1)
                dark += int((~(n[f] > 0.1)).any(1).sum())
            points.append(v)
            tris.append(f + at)
            at += len(v)
        v, f = np.concatenate(points), np.concatenate(tris)
        spec["三角形"] += len(f)
        size = float(np.ptp(v, axis=0).max()) or 1.0
        same = np.unique(np.round(v / size * 1e6).astype(np.int64), axis=0, return_inverse=True)[1].reshape(-1)[f]
        same = same[(same[:, 0] != same[:, 1]) & (same[:, 1] != same[:, 2]) & (same[:, 2] != same[:, 0])]
        # 同じ 3 点の面が表と裏で重なる板は、辺が 4 回使われる。向きの判定から外れるだけで、誤って数えない。
        way = Counter(map(tuple, np.concatenate([same[:, [0, 1]], same[:, [1, 2]], same[:, [2, 0]]]).tolist()))
        both = {}
        for (p, q), c in way.items():
            both.setdefault((min(p, q), max(p, q)), []).append(c)
        hole = sum(c == [1] for c in both.values())
        flip = sum(c == [2] for c in both.values())
        bad += flip + dark
        parts.append(
            {
                "名前": name,
                "三角形": len(f),
                "材質": len(prims),
                "開いた縁": hole,
                "向きの食い違い": flip,
                "黒くなる面": dark,
            }
        )
    if not parts:
        sys.exit("メッシュが無い")
    images = [picture(g, b, m) for m in g.get("images", [])]
    print("  ".join(f"{k} {v:,}" for k, v in spec.items()))
    print(f"画像 {len(images)} 枚: " + "、".join(f"{x[0]}×{x[1]}" if x else "大きさ不明" for x in images))
    ranks = {}
    for where, table in LIMIT.items():
        worst = {k: next((i for i, m in enumerate(t) if spec[k] <= m), 4) for k, t in table.items()}
        top = max(worst.values())
        ranks[where] = "Very Poor" if top == 4 else RANK[top]
        print(f"{where} の目安 {ranks[where]}（決めているもの: {'、'.join(k for k, i in worst.items() if i == top)}）")
    for p in parts:
        hole = p["開いた縁"] if p["名前"] not in a.allow_open else 0
        note = [
            f"{k} {n}"
            for k, n in (("開いた縁", hole), ("向きの食い違い", p["向きの食い違い"]), ("黒くなる面", p["黒くなる面"]))
            if n
        ]
        print(f"  {p['名前']}: 三角形 {p['三角形']:,}  材質 {p['材質']}" + ("  " + "  ".join(note) if note else ""))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({**spec, "画像": images, "目安": ranks, "部品": parts}, f, ensure_ascii=False, indent=1)
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
