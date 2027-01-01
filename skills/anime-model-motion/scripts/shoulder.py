"""腕を上げた角度から、肩の骨へ足す回転を出し、同じ分を上腕の骨から引く。

    python3 shoulder.py table
    python3 shoulder.py fix 腕の回転.csv --side left --out 直した回転.csv

CSV の列は frame,sx,sy,sz,sw,ux,uy,uz,uw。s は肩の骨、u は上腕の骨の、親から見た回転（クォータニオン）である。
T ポーズでどの骨も回転 0、上が +Y になる、VRM の正規化した骨の回転を渡す。
VRM 1.0 は左腕が +X を向く。左腕が -X を向く骨格（VRM 0.x）では --flip を付ける。

- 角度は、真下を 0 度、真横を 90 度、真上を 180 度とし、胸から見た上腕の向きで測る
- 足すのは、左右へ上げる軸（前後の軸）の回転だけである。腕を前や後ろへ上げたときの肩の前後の動きは作らない
- 上腕が向く先とねじれは変わらない。肩先の位置は動くので、手の位置は IK で合わせ直す
- 肩の骨にもう回転が入っている動きへ掛けると、二重に上がる。--limit より大きく回っていたら止まる
"""

import argparse
import csv
import math
import sys

TABLE = [(90.0, 0.0), (99.0, 4.0), (139.0, 19.0), (160.0, 27.0), (175.0, 35.0)]
COLS = ["sx", "sy", "sz", "sw", "ux", "uy", "uz", "uw"]


def extra(arm):
    """腕の角度から、肩に足す角度。表の外は端の値のままにする。"""
    if arm <= TABLE[0][0]:
        return 0.0
    for (a, x), (b, y) in zip(TABLE, TABLE[1:]):
        if arm <= b:
            return x + (y - x) * (arm - a) / (b - a)
    return TABLE[-1][1]


def mul(p, q):
    a, b, c, d = p
    e, f, g, h = q
    return (
        d * e + a * h + b * g - c * f,
        d * f - a * g + b * h + c * e,
        d * g + a * f - b * e + c * h,
        d * h - a * e - b * f - c * g,
    )


def inv(q):
    return (-q[0], -q[1], -q[2], q[3])


def turn(q, v):
    return mul(mul(q, (*v, 0.0)), inv(q))[:3]


def elevation(shoulder, upper, x):
    """胸から見た上腕の角度（真下が 0 度）。x は T ポーズで腕が向く側（1 か -1）。"""
    y = turn(mul(shoulder, upper), (x, 0.0, 0.0))[1]
    return math.degrees(math.acos(max(-1.0, min(1.0, -y))))


def fix(shoulder, upper, x):
    """肩に足し、上腕から引いた 2 つの回転と、腕の角度、足した角度。"""
    arm = elevation(shoulder, upper, x)
    deg = extra(arm)
    half = math.radians(deg * x) / 2
    add = (0.0, 0.0, math.sin(half), math.cos(half))
    s = mul(add, shoulder)
    return s, mul(inv(s), mul(shoulder, upper)), arm, deg


def unit(row, keys, line):
    try:
        q = [float(row[k]) for k in keys]
    except (KeyError, TypeError, ValueError):
        sys.exit(f"{line} 行目: {','.join(keys)} を数として読めない")
    n = math.sqrt(sum(v * v for v in q))
    if not 0.99 < n < 1.01:
        sys.exit(f"{line} 行目: 回転の長さが 1 ではない（{n:.3f}）")
    return tuple(v / n for v in q)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("table")
    f = sub.add_parser("fix")
    f.add_argument("csv")
    f.add_argument("--side", choices=["left", "right"], required=True)
    f.add_argument("--flip", action="store_true", help="左腕が -X を向く骨格")
    f.add_argument("--limit", type=float, default=5.0, help="肩に元から入っていてよい回転（度）")
    f.add_argument("--out", required=True)
    a = ap.parse_args()
    if a.cmd == "table":
        print("腕の角度  肩に足す  上腕から引く")
        for arm in range(90, 181, 10):
            print(f"{arm:7d}  {extra(arm):8.1f}  {extra(arm):8.1f}")
        return
    x = (1 if a.side == "left" else -1) * (-1 if a.flip else 1)
    with open(a.csv, encoding="utf-8", newline="") as h:
        rows = list(csv.DictReader(h))
    if not rows:
        sys.exit("行が無い。判定できない")
    out, top = [], (0.0, 0.0, "")
    for i, r in enumerate(rows, 2):
        s, u = unit(r, COLS[:4], i), unit(r, COLS[4:], i)
        had = math.degrees(2 * math.atan2(math.sqrt(sum(v * v for v in s[:3])), abs(s[3])))
        if had > a.limit:
            sys.exit(f"{i} 行目: 肩がもう {had:.1f} 度回っている。二重に上げないよう、元の動きを確かめる")
        s2, u2, arm, deg = fix(s, u, x)
        top = max(top, (arm, deg, r.get("frame", "")))
        out.append([r.get("frame", ""), *(f"{v:.6f}" for v in (*s2, *u2))])
    with open(a.out, "w", encoding="utf-8", newline="") as h:
        w = csv.writer(h)
        w.writerow(["frame", *COLS])
        w.writerows(out)
    print(f"{len(out)} コマ。最も上がった腕 {top[0]:.1f} 度（コマ {top[2]}）で、肩に {top[1]:.1f} 度を足した")


if __name__ == "__main__":
    main()
