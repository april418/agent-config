"""揺れ骨が重力で垂れた後に、作った形へ落ち着くような、初期の向きを逆算する。

    uv run python swayrest.py chains.json [--out 出力.json]

硬さと重力のある揺れ骨は、初期姿勢のままでは止まらず、重力の分だけ垂れた所で止まる。作った形を初期姿勢にすると、動かした途端に髪が下がる。
止まる所の釣り合いは  λ·d = s·e + g·G （d 落ち着く向き、e 硬さが戻そうとする向き、G 重力の向き、s 硬さ、g 重力の強さ）なので、

    k = g(G·d)   λ = k + √(k² − g² + s²)   e = (λ·d − g·G) / s

根元から順に解き、親の骨が曲がった分を戻してから次の骨へ進む。√ の中が負か λ ≤ 0 なら、その形を保てる硬さが無い（終了コード 1）。
体の当たり判定に触れて止まる骨には使えない。触れる骨は、当たり判定を外して解いた後に動かして確かめる。

chains.json（座標の向きは自由。点は骨の関節の、作った形での位置）:
    {"gravity": [0, -1, 0],
     "chains": {"前髪1": {"points": [[0, 1.6, 0.1], [0, 1.55, 0.12], [0, 1.5, 0.12]], "stiffness": 1.2, "power": 0.3}}}

stiffness と power は、骨ごとの配列でもよい。出力の points を初期姿勢の関節の位置にする。メッシュも同じ回転で初期姿勢へ動かしてから書き出す。
"""

import argparse
import json
import sys

import numpy as np


def turn(a, b):
    """単位ベクトル a を b へ重ねる最小の回転。"""
    v, c = np.cross(a, b), float(a @ b)
    if c < -1 + 1e-9:
        raise ValueError("向きが正反対")
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k / (1 + c)


def solve(points, s, g, down):
    p = np.asarray(points, float)
    seg = np.diff(p, axis=0)
    size = np.linalg.norm(seg, axis=1)
    if (size < 1e-9).any():
        raise ValueError("長さ 0 の骨がある")
    d = seg / size[:, None]
    s, g = np.broadcast_to(s, len(d)).astype(float), np.broadcast_to(g, len(d)).astype(float)
    rest, moved = [p[0]], np.eye(3)
    for i in range(len(d)):
        if s[i] <= 0:
            raise ValueError(f"{i} 番目の骨の硬さが 0 以下")
        k = g[i] * float(down @ d[i])
        q = k * k - g[i] ** 2 + s[i] ** 2
        if q < 0 or k + np.sqrt(q) <= 0:
            need = g[i] * np.sqrt(max(1 - float(down @ d[i]) ** 2, 0))
            raise ValueError(
                f"{i} 番目の骨の硬さが足りない（硬さ {s[i]:g}、横を向いた分だけで {need:.3g} を超える値が要る）"
            )
        e = ((k + np.sqrt(q)) * d[i] - g[i] * down) / s[i]
        rest.append(rest[-1] + moved.T @ e * size[i])
        moved = turn(e, d[i]) @ moved
    return np.array(rest)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("chains")
    ap.add_argument("--out")
    a = ap.parse_args()
    with open(a.chains, encoding="utf-8") as f:
        spec = json.load(f)
    down = np.asarray(spec.get("gravity", [0, -1, 0]), float)
    down /= np.linalg.norm(down)
    out, bad = {}, False
    for name, c in spec["chains"].items():
        try:
            r = solve(c["points"], c["stiffness"], c["power"], down)
        except ValueError as e:
            print(f"不合格 {name}: {e}")
            bad = True
            continue
        out[name] = {"points": r.round(6).tolist()}
        print(f"{name}: 先端を初期姿勢で {np.linalg.norm(r[-1] - np.asarray(c['points'][-1])):.4g} だけ動かす")
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
    sys.exit(bad)


if __name__ == "__main__":
    main()
