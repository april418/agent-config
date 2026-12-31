"""書き出した GLB / VRM の動きを、つなぎ目・1 コマの急な回転・手首のねじれ・関節の範囲の 4 つで調べる。標準ライブラリだけで動く。

    python3 clipcheck.py モデル.glb [--loop 名前 ...] [--home 名前] [--travel] [--hands 名前 ...]
                         [--fps 30] [--join 0.5] [--jump 25] [--wrist 0.6] [--limits limits.json]

- つなぎ目: --loop の動きは最初と最後の姿が同じか。--home を渡すと、ほかの動きの始まりと終わりが、その動きの最初の姿と同じかも見る。
  回転は度、位置は骨格の高さに対する % で、どちらも --join を超えると不合格。前へ進む動きは --travel で位置を見ない。
  --loop を渡さなければ、名前に idle・loop・walk・run・talk を含む動きをつながるものとみなす
- 急な回転: 1 つの骨が 1 コマで --jump 度を超えて回る所。角度が 180 度から -180 度へ移るときの裏返りは、ここに出る
- 手首: 手が前腕に対して長さの軸で何度ねじれたかを測り、残る太さの目安 |cos(角度 / 2)| が --wrist を下回る所。
  2 本の骨が半分ずつ効く所の、線形の重みでの計算値である。90 度で約 0.71、180 度で 0 になる。ねじりを分ける補助の骨や、
  頂点ごとの実際の重みは見ないので、低く出た所は絵で確かめる
- 関節の範囲: --limits に {"骨の名前": {"bend": 度, "twist": 度}} を書いた JSON を渡すと、初期姿勢からの曲げとねじれの
  大きさが上限を超えた所。ねじれは、骨の先（最初の子の骨、無ければ親から来る向き）を軸に測る。曲げた向きは区別しない

手は VRM の設定か、LeftHand・hand.L・J_Bip_L_Hand のような名前で探す。見つからなければ --hands で渡す。
初期姿勢はノードに書かれた姿勢とみなす。1 つでも不合格なら終了コード 1、調べる動きが無ければ 2。
"""

import argparse
import bisect
import json
import math
import re
import struct
import sys

KIND = {5120: ("b", 127), 5121: ("B", 255), 5122: ("h", 32767), 5123: ("H", 65535), 5126: ("f", 0)}
WIDTH = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}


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
        sys.exit("動きのデータの持ち方に対応していない（sparse）")
    v, (code, full), w = g["bufferViews"][a["bufferView"]], KIND[a["componentType"]], WIDTH[a["type"]]
    size = struct.calcsize(code) * w
    start, step = v.get("byteOffset", 0) + a.get("byteOffset", 0), v.get("byteStride", size)
    rows = [struct.unpack_from(f"<{w}{code}", b, start + step * k) for k in range(a["count"])]
    return [tuple(max(x / full, -1.0) for x in r) for r in rows] if full else rows


def mul(p, q):
    a, b, c, d = p
    e, f, g, h = q
    return (d * e + a * h + b * g - c * f, d * f - a * g + b * h + c * e, d * g + a * f - b * e + c * h) + (
        d * h - a * e - b * f - c * g,
    )


def inv(q):
    return (-q[0], -q[1], -q[2], q[3])


def norm(v):
    n = math.sqrt(sum(x * x for x in v))
    return tuple(x / n for x in v) if n else v


def turn(q, v):
    return mul(mul(q, (*v, 0.0)), inv(q))[:3]


def between(p, q):
    """2 つの向きの差（度）。"""
    d = mul(inv(p), q)
    return math.degrees(2 * math.atan2(math.sqrt(sum(x * x for x in d[:3])), abs(d[3])))


def matrix(m):
    """拡大とせん断の無い行列から、位置と向きを取り出す。"""
    s = [norm(m[4 * c : 4 * c + 3]) for c in range(3)]
    r = [[s[c][k] for c in range(3)] for k in range(3)]
    w = [
        1 + r[0][0] + r[1][1] + r[2][2],
        1 + r[0][0] - r[1][1] - r[2][2],
        1 - r[0][0] + r[1][1] - r[2][2],
        1 - r[0][0] - r[1][1] + r[2][2],
    ]
    k = w.index(max(w))
    q = [
        (r[2][1] - r[1][2], r[0][2] - r[2][0], r[1][0] - r[0][1], w[0]),
        (w[1], r[0][1] + r[1][0], r[0][2] + r[2][0], r[2][1] - r[1][2]),
        (r[0][1] + r[1][0], w[2], r[1][2] + r[2][1], r[0][2] - r[2][0]),
        (r[0][2] + r[2][0], r[1][2] + r[2][1], w[3], r[1][0] - r[0][1]),
    ][k]
    return tuple(m[12:15]), norm(q)


def rest(n):
    if "matrix" in n:
        return matrix(n["matrix"])
    return tuple(n.get("translation", (0, 0, 0))), norm(tuple(n.get("rotation", (0, 0, 0, 1))))


def sampler(times, values, mode, spin):
    """時刻 → 値。線形は向きなら球面で補間する。"""
    t = [x[0] for x in times]
    cubic = mode == "CUBICSPLINE"

    def at(x):
        i = min(max(bisect.bisect_right(t, x) - 1, 0), len(t) - 1)
        key = (lambda k: values[3 * k + 1]) if cubic else (lambda k: values[k])
        if mode == "STEP" or i == len(t) - 1 or x <= t[0]:
            v = key(i)
            return norm(v) if spin else v
        h = t[i + 1] - t[i]
        f, p, q = (x - t[i]) / h, key(i), key(i + 1)
        if cubic:
            f2, f3 = f * f, f * f * f
            c = (2 * f3 - 3 * f2 + 1, (f3 - 2 * f2 + f) * h, 3 * f2 - 2 * f3, (f3 - f2) * h)
            v = tuple(sum(k * y for k, y in zip(c, z)) for z in zip(p, values[3 * i + 2], q, values[3 * i + 3]))
        elif spin:
            d = sum(y * z for y, z in zip(p, q))
            q, d = (tuple(-y for y in q), -d) if d < 0 else (q, d)
            w = math.acos(min(1.0, d))
            m, n = (1 - f, f) if w < 1e-4 else (math.sin((1 - f) * w) / math.sin(w), math.sin(f * w) / math.sin(w))
            v = tuple(m * y + n * z for y, z in zip(p, q))
        else:
            v = tuple(y + (z - y) * f for y, z in zip(p, q))
        return norm(v) if spin else v

    return at


def frames(g, b, clip, base, fps):
    """動く骨ごとの、コマごとの (位置, 向き)。動かない骨は base のまま使う。"""
    tracks, end = {}, 0.0
    for c in clip["channels"]:
        path, node = c["target"]["path"], c["target"].get("node")
        if path not in ("translation", "rotation") or node is None:
            continue
        s = clip["samplers"][c["sampler"]]
        times = read(g, b, s["input"])
        end = max(end, times[-1][0])
        mode = s.get("interpolation", "LINEAR")
        tracks.setdefault(node, {})[path] = sampler(times, read(g, b, s["output"]), mode, path == "rotation")
    n = max(1, math.ceil(end * fps - 1e-6))
    ts = [min(k / fps, end) for k in range(n + 1)]
    out = {}
    for node, p in tracks.items():
        t0, q0 = base[node]
        out[node] = [
            (p["translation"](t) if "translation" in p else t0, p["rotation"](t) if "rotation" in p else q0) for t in ts
        ]
    return ts, out


def hands(g, names):
    nodes = g["nodes"]
    if names:
        found = [i for i, n in enumerate(nodes) if n.get("name") in names]
        lost = set(names) - {nodes[i]["name"] for i in found}
        if lost:
            sys.exit(f"手の骨が無い: {' '.join(sorted(lost))}")
        return found
    ext = g.get("extensions", {})
    if "VRMC_vrm" in ext:
        h = ext["VRMC_vrm"].get("humanoid", {}).get("humanBones", {})
        return [h[k]["node"] for k in ("leftHand", "rightHand") if k in h]
    if "VRM" in ext:
        h = ext["VRM"].get("humanoid", {}).get("humanBones", [])
        return [x["node"] for x in h if x.get("bone") in ("leftHand", "rightHand")]
    side = re.compile(r"(^|[^a-z])(left_?hand|right_?hand|hand[._][lr]|[lr]_hand)$", re.IGNORECASE)
    return [i for i, n in enumerate(nodes) if side.search(n.get("name", ""))]


def bent(q, axis):
    """初期姿勢からの回転を、軸の折れ（曲げ）と軸まわりのねじれに分ける。度の大きさで返す。"""
    s = sum(x * y for x, y in zip(q, axis))
    size = math.hypot(s, q[3])
    twist = math.degrees(2 * math.atan2(abs(s), abs(q[3]))) if size > 0.2 else None  # 大きく折れると決まらない
    return math.degrees(2 * math.acos(min(1.0, size))), twist


def limits(path, name):
    with open(path, encoding="utf-8") as f:
        table = json.load(f)
    out = {}
    for bone, lim in table.items():
        ids = [i for i, n in enumerate(name) if n == bone]
        if len(ids) != 1:
            sys.exit(f"--limits の骨が{'無い' if not ids else '2 つ以上ある'}: {bone}")
        if not isinstance(lim, dict) or not lim or lim.keys() - {"bend", "twist"}:
            sys.exit(f"--limits は bend と twist だけを書く: {bone}")
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 180 for v in lim.values()):
            sys.exit(f"--limits の値は 0〜180 の度で書く: {bone}")
        out[ids[0]] = lim
    if not out:
        sys.exit("--limits に骨が 1 つも無い")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model")
    ap.add_argument("--loop", nargs="*")
    ap.add_argument("--home")
    ap.add_argument("--travel", action="store_true")
    ap.add_argument("--hands", nargs="*", default=[])
    ap.add_argument("--fps", type=float, default=30)
    ap.add_argument("--join", type=float, default=0.5)
    ap.add_argument("--jump", type=float, default=25)
    ap.add_argument("--wrist", type=float, default=0.6)
    ap.add_argument("--limits")
    a = ap.parse_args()
    if a.fps <= 0:
        ap.error("fps は 0 より大きくする")
    g, b = load(a.model)
    nodes = g.get("nodes", [])
    clips = {c.get("name", f"#{i}"): c for i, c in enumerate(g.get("animations", []))}
    if not clips:
        print("判定できない: 動きが入っていない")
        sys.exit(2)
    lost = ({*(a.loop or []), a.home} - {None}) - clips.keys()
    if lost:
        sys.exit(f"動きが無い: {' '.join(sorted(lost))}（あるもの: {' '.join(clips)}）")
    base = [rest(n) for n in nodes]
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    name = [n.get("name", f"#{i}") for i, n in enumerate(nodes)]

    def place(i):
        t, q = base[i]
        while i in parent:
            i = parent[i]
            t, q = tuple(x + y for x, y in zip(base[i][0], turn(base[i][1], t))), mul(base[i][1], q)
        return t

    bounds = limits(a.limits, name) if a.limits else {}

    def along(i):
        ends = [base[c][0] for c in nodes[i].get("children", []) if any(base[c][0])]
        return norm(ends[0] if ends else turn(inv(base[i][1]), base[i][0]))

    joints = {j for s in g.get("skins", []) for j in s["joints"]} or set(range(len(nodes)))
    ys = [place(i)[1] for i in joints]
    height = max(ys) - min(ys) or 1.0
    wrists = [i for i in hands(g, a.hands) if i in parent and any(base[i][0])]
    if not wrists:
        print("手の骨が見つからないので、手首は調べない（--hands で渡す）")
    data = {n: frames(g, b, c, base, a.fps) for n, c in clips.items()}
    bad = 0

    def pose(n, k):
        return {i: r[k] for i, r in data[n][1].items()}

    def differ(p, q):
        """2 つの姿の、いちばん大きな (向きの差, 骨) と (位置の差, 骨)。"""
        ids = p.keys() | q.keys()
        pq = [(p.get(i, base[i]), q.get(i, base[i]), i) for i in ids]
        far = [(math.dist(x[0], y[0]) / height * 100, i) for x, y, i in pq]
        return max((between(x[1], y[1]), i) for x, y, i in pq), max(far)

    for n, (ts, tracks) in data.items():
        print(f"{n}  {ts[-1]:.2f} 秒")
        if not tracks:
            print("  骨の動きが無い")
            continue
        loops = n in a.loop if a.loop is not None else bool(re.search("idle|loop|walk|run|talk", n, re.IGNORECASE))
        pairs = [("最初と最後", pose(n, 0), pose(n, -1))] if loops else []
        if a.home and n != a.home and not loops:
            h = pose(a.home, 0)
            pairs = [(f"始まりと {a.home}", h, pose(n, 0)), (f"終わりと {a.home}", h, pose(n, -1))]
        for label, p, q in pairs:
            (deg, i), (far, k) = differ(p, q)
            ng = deg > a.join or (far > a.join and not a.travel)
            bad += ng
            print(f"  {'×' if ng else '○'} つなぎ目 {label}: {deg:.2f} 度（{name[i]}） {far:.2f}%（{name[k]}）")
        if not pairs:
            print("  － つなぎ目は調べていない")
        steps = [(between(r[k][1], r[k + 1][1]), i, k) for i, r in tracks.items() for k in range(len(r) - 1)]
        top = {}
        for d, i, k in steps:
            top[i] = max(top.get(i, (0, 0)), (d, k))
        over = sorted(((d, i, k) for i, (d, k) in top.items() if d > a.jump), reverse=True)
        bad += len(over)
        for d, i, k in over:
            print(f"  × 急な回転 {name[i]}: 1 コマで {d:.0f} 度（{ts[k]:.2f} 秒）")
        if not over:
            d, i, k = max(steps)
            print(f"  ○ 急な回転なし。最大 {d:.1f} 度（{name[i]}、{ts[k]:.2f} 秒）")
        for i in wrists:
            axis, r = norm(base[i][0]), tracks.get(i)
            if not r:
                continue
            thin = []
            for k, (_, q) in enumerate(r):
                d = mul(q, inv(base[i][1]))
                s = sum(x * y for x, y in zip(d, axis))
                size = math.hypot(s, d[3])
                if size > 0.2:  # 手が大きく折れた姿では、ねじれの角度が決まらない
                    thin.append((abs(d[3]) / size, k))
            if not thin:
                print(f"  － 手首 {name[i]}: 折れが大きく、ねじれを測れない")
                continue
            left, k = min(thin)
            ng = left < a.wrist
            bad += ng
            print(
                f"  {'×' if ng else '○'} 手首 {name[i]}: 残る太さ {left:.2f}（ねじれ {math.degrees(2 * math.acos(min(1, left))):.0f} 度、{ts[k]:.2f} 秒）"
            )
        for i, lim in bounds.items():
            if i not in tracks:
                print(f"  － 範囲 {name[i]}: この動きでは動かない")
                continue
            got = [bent(mul(inv(base[i][1]), q), along(i)) for _, q in tracks[i]]
            for part, label, top_of in (("bend", "曲げ", 0), ("twist", "ねじれ", 1)):
                if part not in lim:
                    continue
                seen = [(v[top_of], k) for k, v in enumerate(got) if v[top_of] is not None]
                if not seen:
                    bad += 1
                    print(f"  × 範囲 {name[i]}: 折れが大きく、{label}を測れない")
                    continue
                v, k = max(seen)
                ng = v > lim[part] + 0.01
                bad += ng
                print(
                    f"  {'×' if ng else '○'} 範囲 {name[i]}: {label} {v:.0f} 度（上限 {lim[part]:g}、{ts[k]:.2f} 秒）"
                )
    print(f"不合格 {bad}")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
