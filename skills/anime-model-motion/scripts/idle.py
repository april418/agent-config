"""待っている間の動き（まばたきと、一緒に動く所・呼吸・揺れ・視線・頭）を、同じ種から同じ値になる表で書く。標準ライブラリだけで動く。

    python3 idle.py --seconds 24 --fps 60 --seed 1 --out idle.csv [--loop] [--blink 4] [--breath 4] [--lag 0.25]
        [--close 始まり 長さ 強さ ...]

- blink: 間隔を指数分布でばらつかせる（平均 --blink 秒、短くても --gap 秒あける）。閉じる・閉じたまま・開くの順で 0〜1
- breath: 正弦波（周期 --breath 秒）で -1〜1。胸と肩に、小さな角度か高さを掛けて使う
- sway_x, sway_z: なめらかな乱数で -1〜1。立ち姿の重心の揺れに掛ける
- gaze_x, gaze_y: 視線の目標で -1〜1。目はすぐに動かす。gaze_y は上が正
- head_x, head_y: 視線を一次遅れ（時定数 --lag 秒）で追う。頭に掛け、目には gaze − head に比例した量を掛ける
- lid: まぶたの閉じ具合。blink に、下を見た分（--follow）を足した 0〜1。まぶたにはこの列を使う
- squeeze: 目のまわりを縮める強さで 0〜1。眉を下げる量と、頬を上げる量に掛ける
- roll: 長く閉じている間に瞳が上へ寄る量で 0〜1。開けるときに、少し上から下りてくる
- shake_x, shake_y: 視線が止まった直後の瞳の小さな揺れ。gaze と同じ向きの単位なので、小さな割合を掛けて瞳の位置に足す
- lash_1〜3: まぶたに遅れて揺れるまつげ。毛束を 3 組に分け、別の列を掛ける

--close は長い閉じ目で、何回でも書ける。始まりと長さは秒、強さは 0〜1。例: --close 6 1.2 0.6。重なるまばたきは消す。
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


def closing(t, closes, down, up):
    """長い閉じ目の (閉じ具合, 強さ, 瞳を上へ寄せるか)。長さは、閉じ始めから開き始めまで。"""
    for s, length, power in closes:
        x = t - s
        if 0 <= x < length + up:
            y = min(1.0, x / down) if x < length else 1 - (x - length) / up
            return y * y * (3 - 2 * y), power, down + 0.2 <= x < length
    return 0.0, 0.0, False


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
    ap.add_argument("--close", type=float, nargs=3, action="append", default=[], metavar=("始まり", "長さ", "強さ"))
    ap.add_argument("--open", type=float, default=0.3, help="長い閉じ目を開く秒数")
    ap.add_argument("--power", type=float, default=0.2, help="ふつうのまばたきで目のまわりを縮める強さ")
    ap.add_argument("--follow", type=float, default=0.25, help="いちばん下を見たときに、まぶたが下がる割合")
    ap.add_argument("--shake", type=float, default=0.25, help="視線が止まった後に瞳が揺れる秒数。0 で無し")
    ap.add_argument("--lash", type=float, nargs=3, default=(5, 6.5, 8), help="まつげ 3 組の揺れの速さ（Hz）")
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if min(a.seconds, a.fps, a.breath, a.lag, a.look, *a.shape) <= 0 or not 0 <= a.gap < a.blink:
        ap.error("秒数と fps は 0 より大きく、gap は blink より小さくする")
    if a.open <= 0 or a.shake < 0 or min(a.lash) <= 0 or not (0 <= a.power <= 1 and 0 <= a.follow <= 1):
        ap.error("open と lash は 0 より大きく、shake は 0 以上、power と follow は 0〜1 にする")
    rng = random.Random(a.seed)
    n = round(a.seconds * a.fps)
    end = n / a.fps
    starts, closes, size = blinks(rng, a, end), sorted(a.close), sum(a.shape)
    for i, (s, length, power) in enumerate(closes):
        if s < 0 or length < a.shape[0] or not 0 <= power <= 1 or s + length + a.open > end:
            ap.error("--close は、開き終わりまで全体の秒数に収め、長さを閉じる秒数以上、強さを 0〜1 にする")
        if i and s < sum(closes[i - 1][:2]) + a.open:
            ap.error("--close どうしが重なっている")
    starts = [s for s in starts if all(s + size <= c[0] or s >= c[0] + c[1] + a.open for c in closes)]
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
    hx = hy = roll = 0.0
    kr = 1 - math.exp(-1 / (a.fps * 0.15))
    sub = max(1, math.ceil(480 / a.fps))
    lash = [[0.0, 0.0] for _ in a.lash]
    shifts = [(looks[i][0], looks[i][1] - looks[i - 1][1], looks[i][2] - looks[i - 1][2]) for i in range(1, len(looks))]
    before, rows = 0.0, []
    for _lap in range(2 if a.loop else 1):  # つなぐときは 1 周を捨て、頭の遅れが定まってから書く
        rows, j = [], 0
        for i in range(n):
            t = i / a.fps
            while j + 1 < len(looks) and looks[j + 1][0] <= t:
                j += 1
            _, gx, gy = looks[j]
            hx, hy = hx + (gx - hx) * k, hy + (gy - hy) * k
            short, (long, power, up) = lid(t, starts, a.shape), closing(t, closes, a.shape[0], a.open)
            blink = max(short, long)
            cover = blink + (1 - blink) * a.follow * max(0.0, -gy)
            roll += (up - roll) * kr if up or roll > 1e-6 else -roll
            wx = wy = 0.0
            if a.shake and shifts:
                at, dx, dy = shifts[j - 1] if j else (shifts[-1][0] - end, *shifts[-1][1:])
                x = t - at
                if 0 <= x < a.shake and (j or a.loop):
                    w = math.exp(-3 * x / a.shake) * math.sin(4 * math.pi * x / a.shake)
                    wx, wy = dx * w, dy * w
            for f, m in zip(a.lash, lash):  # 減衰のあるばね。1 コマを細かく分け、遅い fps でも発散させない
                w = 2 * math.pi * f
                for q in range(1, sub + 1):
                    goal = before + (cover - before) * q / sub
                    m[1] += ((goal - m[0]) * w * w - 0.4 * w * m[1]) / (a.fps * sub)
                    m[0] += m[1] / (a.fps * sub)
            before = cover
            rows.append(
                [i, blink, math.sin(2 * math.pi * t / breath), sx(t), sz(t), gx, gy, hx, hy]
                + [cover, max(short * a.power, long * power), roll, wx, wy, *(m[0] - cover for m in lash)]
            )
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(
            ["frame", "blink", "breath", "sway_x", "sway_z", "gaze_x", "gaze_y", "head_x", "head_y"]
            + ["lid", "squeeze", "roll", "shake_x", "shake_y", "lash_1", "lash_2", "lash_3"]
        )
        w.writerows([r[0], *(f"{v:.5f}" for v in r[1:])] for r in rows)
    print(
        f"{n} コマ  まばたき {len(starts)} 回（平均 {end / max(len(starts), 1):.1f} 秒おき）  長い閉じ目 {len(closes)} 回  視線の移動 {len(looks) - 1} 回  呼吸 {breath:.3f} 秒"
    )


if __name__ == "__main__":
    main()
