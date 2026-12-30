"""待っている間の動き（まばたき・呼吸・揺れ・視線・頭）を、同じ種から同じ値になる表で書く。標準ライブラリだけで動く。

    python3 idle.py --seconds 24 --fps 60 --seed 1 --out idle.csv [--loop] [--blink 4] [--breath 4] [--lag 0.25]

- blink: 間隔を指数分布でばらつかせる（平均 --blink 秒、短くても --gap 秒あける）。閉じる・閉じたまま・開くの順で 0〜1
- breath: 正弦波（周期 --breath 秒）で -1〜1。胸と肩に、小さな角度か高さを掛けて使う
- sway_x, sway_z: なめらかな乱数で -1〜1。立ち姿の重心の揺れに掛ける
- gaze_x, gaze_y: 視線の目標で -1〜1。目はすぐに動かす
- head_x, head_y: 視線を一次遅れ（時定数 --lag 秒）で追う。頭に掛け、目には gaze − head に比例した量を掛ける

--loop を付けると、終わりから先頭へ途切れずにつながる。呼吸の周期は、全体が整数回になるように少し変わる。
平均や時定数の既定値は仮の値で、測った人の値ではない。動きを見て決める。
"""

import argparse
import csv
import math
import random


def noise(rng, length, step, loop):
    """格子の乱数を滑らかにつないだ、-1〜1 の揺れ。"""
    n = max(2, round(length / step))
    v = [rng.uniform(-1, 1) for _ in range(n + 1)]
    if loop:
        v[n] = v[0]

    def at(t):
        x = t / length * n
        i = min(int(x), n - 1)
        f = x - i
        f = f * f * f * (f * (f * 6 - 15) + 10)
        return v[i] + (v[i + 1] - v[i]) * f

    return at


def blinks(rng, a, end):
    """まばたきの始まりの時刻。途中で切れるものは作らない。"""
    size, out, t = sum(a.shape), [], 0.0
    while True:
        t += a.gap + rng.expovariate(1 / (a.blink - a.gap))
        if t + size > end:
            return out
        out.append(t)
        t += size


def lid(t, starts, shape):
    down, hold, up = shape
    for s in starts:
        x = t - s
        if 0 <= x < down + hold + up:
            y = x / down if x < down else 1 if x < down + hold else 1 - (x - down - hold) / up
            return y * y * (3 - 2 * y)
    return 0.0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seconds", type=float, default=24)
    ap.add_argument("--fps", type=float, default=60)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--blink", type=float, default=4)
    ap.add_argument("--gap", type=float, default=0.3)
    ap.add_argument("--shape", type=float, nargs=3, default=(0.07, 0.04, 0.14), help="閉じる・閉じたまま・開くの秒数")
    ap.add_argument("--breath", type=float, default=4)
    ap.add_argument("--lag", type=float, default=0.25)
    ap.add_argument("--look", type=float, default=2.5, help="視線を移す平均の間隔（秒）")
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if min(a.seconds, a.fps, a.breath, a.lag, a.look, *a.shape) <= 0 or not 0 <= a.gap < a.blink:
        ap.error("秒数と fps は 0 より大きく、gap は blink より小さくする")
    rng = random.Random(a.seed)
    n = round(a.seconds * a.fps)
    end = n / a.fps
    starts = blinks(rng, a, end)
    breath = end / max(1, round(end / a.breath)) if a.loop else a.breath
    sx, sz = noise(rng, end, 3.0, a.loop), noise(rng, end, 3.7, a.loop)
    looks, t = [(0.0, 0.0, 0.0)], 0.0
    while True:
        t += 0.4 + rng.expovariate(1 / a.look)
        if t >= end:
            break
        looks.append(
            (t, *((0.0, 0.0) if rng.random() < 0.5 else (rng.uniform(-1, 1), rng.uniform(-0.5, 0.5))))
        )  # 半分は正面へ戻す
    if a.loop and len(looks) > 1:
        looks[-1] = (looks[-1][0], 0.0, 0.0)
    k = 1 - math.exp(-1 / (a.fps * a.lag))
    hx = hy = 0.0
    rows = []
    for _lap in range(2 if a.loop else 1):  # つなぐときは 1 周を捨て、頭の遅れが定まってから書く
        rows, j = [], 0
        for i in range(n):
            t = i / a.fps
            while j + 1 < len(looks) and looks[j + 1][0] <= t:
                j += 1
            _, gx, gy = looks[j]
            hx, hy = hx + (gx - hx) * k, hy + (gy - hy) * k
            rows.append([i, lid(t, starts, a.shape), math.sin(2 * math.pi * t / breath), sx(t), sz(t), gx, gy, hx, hy])
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["frame", "blink", "breath", "sway_x", "sway_z", "gaze_x", "gaze_y", "head_x", "head_y"])
        w.writerows([r[0], *(f"{v:.5f}" for v in r[1:])] for r in rows)
    print(
        f"{n} コマ  まばたき {len(starts)} 回（平均 {end / max(len(starts), 1):.1f} 秒おき）  視線の移動 {len(looks) - 1} 回  呼吸 {breath:.3f} 秒"
    )


if __name__ == "__main__":
    main()
