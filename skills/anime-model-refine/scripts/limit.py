# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy"]
# ///
"""斜めの設定画に、1 つの立体であとどれだけ近づけられるかを、目印の位置から出す。

    uv run limit.py points.json

points.json の座標は設定画の画素で、次の形にする。
  "zero": [240, 565]                 正面図の中心の x と、側面図で奥行きの基準にする x
  "front": {"chin": [240, 250]}  正面図の目印。左右に分かれるものは、名前の末尾を R・L にする
  "side": {"chin": [530, 250]}     側面図の目印。末尾の R・L を外した名前でもよい
  "oblique": [{"name": "FL", "points": {"chin": [200, 240]}, "flip": null}]
                                     斜めの図。反対側から見た図は、flip に画像の左右を裏返す軸（x + x' の値）を書く
  "groups": {"顔": ["iris", "nose", "chin"]}
                                     目印の組。組ごとに、その目印だけで向きを合わせ直す。1 つの図で 4 点以上（左右に分かれるものは 2 点）要る
  "model": {"chin": [0, 530, 250]} あれば、モデルの同じ点（中心からの横、側面図の x、高さ）

正面図の横の位置と、側面図の前後の位置は動かさずに、向き・見上げ・傾き・縮尺・置き場所を最小二乗で合わせる。残ったずれは、
どんな立体を作っても 3 つの図を同時には満たせない量で、斜めの図に対する下限になる。モデルの点を渡すと、その点だけで合わせ直した下限とモデルのずれを並べる。

続けて、前後の位置だけを未知にして、斜めの図に合う奥行きを点ごとに逆算する。2 つの斜めの図が同じ向きに同じくらい違うと答える点は、
側面図ではなくモデルの作り方を疑う所で、答えが割れる点は、図どうしの食い違いである。ただし目と口は、2 つの図がそろっても
側面図から動かさない。口元を奥へ下げると、横顔であごがしゃくれて見える。
"""

import json
import sys
from pathlib import Path

import numpy as np

STEP = 1e-5


def look(v, P):
    """点（横、前後、高さ）を、方位・見上げ・傾き・縮尺・置き場所 v の画面へ写す。"""
    a, p, r, s, x, y = v
    h, d = P[:, 0] * np.cos(a) + P[:, 1] * np.sin(a), P[:, 1] * np.cos(a) - P[:, 0] * np.sin(a)
    z = P[:, 2] * np.cos(p) + d * np.sin(p)
    return s * np.stack([h * np.cos(r) - z * np.sin(r), h * np.sin(r) + z * np.cos(r)], 1) + [x, y]


def solve(P, Q):
    """ずれの二乗の和を最小にする v。刻みを抑えたガウス・ニュートン法で解く。"""
    best = None
    for a in np.radians([25, 45, 65]):
        v = np.array([a, 0, 0, 1, *(Q.mean(0) - look([a, 0, 0, 1, 0, 0], P).mean(0))])
        e, damp = (look(v, P) - Q).ravel(), 1e-3
        for _ in range(200):
            J = np.stack([((look(v + STEP * i, P) - Q).ravel() - e) / STEP for i in np.eye(6)], 1)
            H = J.T @ J
            w = v - np.linalg.solve(H + damp * np.diag(np.diag(H)), J.T @ e)
            f = (look(w, P) - Q).ravel()
            if f @ f < e @ e:
                done, v, e, damp = e @ e - f @ f < 1e-10, w, f, damp / 5
                if done:
                    break
            else:
                damp *= 4
        if best is None or e @ e < best[0]:
            best = e @ e, v
    return best[1]


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    c = json.loads(Path(sys.argv[1]).read_text())
    x0, d0 = c["zero"]
    stem = lambda k: k[:-1] if k[-1] in "RL" else k
    side = lambda k: c["side"].get(k) or c["side"].get(stem(k))
    names = [k for k in c["front"] if side(k)]
    base = {k: (c["front"][k][0] - x0, side(k)[0] - d0, (c["front"][k][1] + side(k)[1]) / 2) for k in names}
    model = {k: (q[0], q[1] - d0, q[2]) for k, q in c.get("model", {}).items()}
    groups = c.get("groups") or {"全部": names}
    size = lambda v, P, Q: np.linalg.norm(look(v, P) - Q, axis=1)
    tell = lambda n: f"平均 {n.mean():.2f}px 最大 {n.max():.2f}px"
    depth = {}
    for f in c["oblique"]:
        s = -1 if f.get("flip") is not None else 1
        spot = {k: (f["flip"] - q[0], q[1]) if s < 0 else q for k, q in f["points"].items() if k in base}
        for g, only in groups.items():
            use = [k for k in spot if k in only or stem(k) in only]
            if len(use) < 4:
                print(f"{f['name']} {g}: 目印が {len(use)} 点しか無い。4 点以上要る")
                continue
            P, Q = np.array([base[k] for k in use]) * [s, 1, 1], np.array([spot[k] for k in use], float)
            v = solve(P, Q)
            a, p, r = np.degrees(v[:3])
            print(
                f"{f['name']} {g}（{len(use)} 点）: 向き {a * s:.1f} 度  見下ろし {-p:.1f} 度  傾き {r * s:.1f} 度  縮尺 {v[3]:.3f}  下限 {tell(size(v, P, Q))}"
            )
            i = [n for n, k in enumerate(use) if k in model]
            if len(i) > 3:
                M = np.array([model[use[n]] for n in i]) * [s, 1, 1]
                print(
                    f"    同じ {len(i)} 点で  下限 {tell(size(solve(P[i], Q[i]), P[i], Q[i]))}  モデル {tell(size(solve(M, Q[i]), M, Q[i]))}"
                )
            # 画面の横のずれだけで奥行きを直す。縦のずれは、水平に近い向きでは奥行きでほとんど変わらない。向きを決めた組に入れていない点の分も出す
            P, Q = np.array([base[k] for k in spot]) * [s, 1, 1], np.array(list(spot.values()), float)
            way = look(v, P + [0, 1, 0]) - look(v, P)
            for k, e, w in zip(spot, Q - look(v, P), way, strict=True):
                depth.setdefault(g, {}).setdefault(k, {})[f["name"]] = e @ w / (w @ w)
    for g, table in depth.items():
        print(
            f"\n{g}: 斜めの図に合わせるのに要る前後の動き（px。負が前）。組に入れていない点は、向きがその点に合っているとは限らない"
        )
        for k, q in table.items():
            v = list(q.values())
            inside = k in groups[g] or stem(k) in groups[g]
            note = (
                "  （組の外）"
                if not inside
                else "  2 つの図がそろう"
                if len(v) > 1 and min(map(abs, v)) > 2.5 and min(v) * max(v) > 0
                else ""
            )
            print(f"  {k:<8}" + "  ".join(f"{n} {d:+.1f}" for n, d in q.items()) + note)


if __name__ == "__main__":
    main()
