"""歩き・走りの数値を決め、足の滑りと床への入りを数える。標準ライブラリだけで動く。

    python3 gait.py plan --speed 1.2 --cadence 115 --leg 0.80 [--contact 0.62] [--fps 60]
    python3 gait.py scale --speed 1.2 --leg 0.86 --to 0.60 [--cadence 96]
    python3 gait.py check feet.csv --speed 1.2 --fps 60 [--touch 0.001] [--slip 1.0] [--sink 1.0]

plan は 1 周期の秒数とコマ数、一歩の長さ、両脚支持か滞空の秒数を出す。speed は m/s、cadence は 1 分あたりの歩数（左右を別に数える）、
leg は股関節から足首までの長さ（m）、contact は片足が着いている時間の、1 周期に対する割合。0.5 より大きければ歩き、小さければ走り。
scale は、脚の長さが違うキャラクターへ、体の大きさに対して同じ速さになるよう移す（v/√(gL) をそろえる）。

check の CSV は 1 行目が見出し。frame と、足裏の点ごとに 名前_x, 名前_y, 名前_z（m、y が上、z が前）。
その場で足踏みする 1 周期分で、最後に先頭と同じコマを足さない。踵・前足部・つま先のように、足裏の同じ頂点を追った点を渡す。
隣り合う 2 コマで続けて床に着いている点だけの移動を滑りとして数え、最後のコマから先頭へ戻る所も調べる。
名前_on（0 か 1）の列があれば、着いているかはその値で決める。無ければ y ≤ touch で決める。slip は 1 コマの滑り、sink は床への入り、
float は着いているはずの点の浮きの上限（mm）。超えると終了コード 1。着いた組が 1 つも無ければ、合格ではなく判定できないとして 2。
"""

import argparse
import csv
import math
import sys

G = 9.80665


def plan(a):
    t, step = 120 / a.cadence, 60 * a.speed / a.cadence
    n = t * a.fps
    near = max(2, 2 * round(n / 2))
    print(f"1 周期 {t:.4f} 秒 = {n:.2f} コマ（{a.fps:g} fps）  一歩 {step:.4f} m  脚の長さの {step / a.leg:.2f} 倍")
    if abs(near - n) > 1e-6:
        print(
            f"偶数の {near} コマにすると、歩調 {7200 / near * a.fps / 60:.2f} 歩/分、同じ一歩なら速さ {2 * step * a.fps / near:.4f} m/s"
        )
    print(f"フルード数 {a.speed**2 / (G * a.leg):.3f}")
    gap = (0.5 - a.contact) * t
    if gap > 0:
        print(
            f"走り: 滞空 {gap * 1000:.0f} ms/歩。離地と着地の高さが同じなら、空中の上昇は {G * gap**2 / 8 * 1000:.1f} mm"
        )
        print(f"接地 {a.contact * t * 1000:.0f} ms、接地中の平均の床反力は体重の {0.5 / a.contact:.2f} 倍")
    else:
        print(f"歩き: 両脚支持 {-gap * 1000:.0f} ms/回、1 周期に 2 回")


def scale(a):
    r = math.sqrt(a.to / a.leg)
    print(f"速さ {a.speed * r:.3f} m/s（{a.speed:g} の {r:.3f} 倍）")
    if a.cadence:
        print(f"歩調 {a.cadence / r:.1f} 歩/分、一歩 {60 * a.speed / a.cadence * a.to / a.leg:.3f} m")


def check(a):
    with open(a.csv, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    names = [k[:-2] for k in rows[0] if k.endswith("_y")] if rows else []
    if len(rows) < 3 or not names:
        sys.exit("コマか、名前_y の列が足りない")
    ahead, bad, pairs = a.speed / a.fps, False, 0
    for n in names:
        p = [tuple(float(r[f"{n}_{c}"]) for c in "xyz") for r in rows]
        on = (
            [r[f"{n}_on"].strip() in ("1", "1.0") for r in rows]
            if f"{n}_on" in rows[0]
            else [q[1] <= a.touch for q in p]
        )
        slip = max(
            (
                (math.hypot(p[i][0] - p[i - 1][0], p[i][2] + ahead - p[i - 1][2]) * 1000, i)
                for i in range(len(p))
                if on[i] and on[i - 1]
            ),
            default=None,
        )
        sink = max(0.0, -min(q[1] for q in p)) * 1000
        up = max((q[1] * 1000 for q, o in zip(p, on) if o), default=0.0)
        pairs += slip is not None
        over = sink > a.sink or up > a.float or (slip is not None and slip[0] > a.slip)
        bad |= over
        s = "続けて着いた組なし" if slip is None else f"滑り 最大 {slip[0]:.2f} mm/コマ（行 {slip[1]}）"
        print(f"{'不合格' if over else '合格'} {n}: {s}  入り {sink:.2f} mm  浮き {max(up, 0):.2f} mm")
    if not pairs:
        print("判定できない: どの点も、続けて床に着いていない。y の原点と touch を確かめる")
        sys.exit(2)
    sys.exit(bad)


def positive(v):
    x = float(v)
    if not x > 0:
        raise argparse.ArgumentTypeError("0 より大きい値にする")
    return x


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    p = sub.add_parser("plan")
    s = sub.add_parser("scale")
    c = sub.add_parser("check")
    for x in (p, s):
        x.add_argument("--speed", type=positive, required=True)
        x.add_argument("--leg", type=positive, required=True)
    p.add_argument("--cadence", type=positive, required=True)
    p.add_argument("--contact", type=positive, default=0.62)
    p.add_argument("--fps", type=positive, default=60)
    s.add_argument("--to", type=positive, required=True)
    s.add_argument("--cadence", type=positive)
    c.add_argument("csv")
    c.add_argument("--speed", type=float, required=True)
    c.add_argument("--fps", type=positive, required=True)
    for k, v in (("touch", 0.001), ("slip", 1.0), ("sink", 1.0), ("float", 1.0)):
        c.add_argument(f"--{k}", type=float, default=v)
    a = ap.parse_args()
    {"plan": plan, "scale": scale, "check": check}[a.mode](a)


if __name__ == "__main__":
    main()
