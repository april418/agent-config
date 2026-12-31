"""1 つの部位を、正面・側面・背面・斜めのすべての向きで拡大し、上に設定画、下にモデルを同じ倍率で並べる。

    uv run python closeup.py views.json --pose 出力先/oblique.json --part body --at 60,545 --y 395 490 --width 90 \
        --render "blender -b out/model.blend --python-exit-code 1 -P scripts/render.py --" --out hip.png [--color teal]

3 つの図の点数に出ない崩れ（折れた線、段、すき間、二重に描いた模様）を探すのに使う。
views.json の view には、カメラの方位角 az と、モデルの座標 (0, 0) が来る設定画の位置 zero を書いておく。
--at は部位の中心の (中心からの幅, 奥行き)。奥行きは、方位角 90 の図の x で書く。右を向いた図（方位角が負）では、反対側の同じ部位を写す。
--color に views.json の色の名前を渡すと、斜めの図の横のずれを、その色の重心でそろえる。脚のようにポーズが違う部位で使う。
"""

import argparse
import json
import math
import shlex
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np
from compare import color_mask, load, origin
from oblique import matrix
from pending import mark


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("views")
    ap.add_argument("--pose", required=True)
    ap.add_argument("--part", required=True)
    ap.add_argument("--at", required=True)
    ap.add_argument("--y", nargs=2, type=int, required=True)
    ap.add_argument("--width", type=int, required=True)
    ap.add_argument("--render", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--color")
    ap.add_argument("--zoom", type=int, default=10)
    a = ap.parse_args()
    mark([a.out])
    cfg, pose = json.loads(Path(a.views).read_text()), json.loads(Path(a.pose).read_text())[a.part]
    s, (y0, y1), half = a.zoom, a.y, a.width / 2
    wide, deep = map(float, a.at.split(","))
    side = next((v for v in cfg["views"] if v["az"] == 90), None)
    if not side:
        raise SystemExit("views.json に、方位角 az が 90 の図が無い。奥行きの基準に使う")
    # 斜めの図ごとの置き方は oblique.py が決めたもの。(縮尺, 横の 0 の位置, 縦の 0 の位置, 傾き)
    shots = [(v["name"], v["az"], v["ref"], (0, 0), (1, *origin(v))) for v in cfg["views"]]
    shots += [
        (f["name"], pose[f["name"]]["az"], f["ref"], f["crop"][:2], pose[f["name"]]["place"])
        for f in cfg["oblique"]["figures"]
    ]
    tmp = Path(tempfile.mkdtemp())
    args, mid = [], []
    for n, az, *_ in shots:
        t = math.radians(az)
        c = wide * (-1 if az < 0 else 1) * math.cos(t) + (deep - origin(side)[0]) * math.sin(t)
        mid.append(c)
        args += [str(tmp / f"{n}.png"), *map(str, (az, c - half * 2, c + half * 2, y0, y1, s)), "neutral"]
    r = subprocess.run(shlex.split(a.render) + args, capture_output=True, text=True, check=False)
    if r.returncode:
        raise SystemExit(r.stdout[-1500:] + r.stderr[-1500:])
    cols = []
    size = (round(half * 4 * s), (y1 - y0) * s)
    for (n, _, ref, (cx, cy), t), c in zip(shots, mid):
        model = load(tmp / f"{n}.png")[0]
        m = matrix(t, s, c - half * 2, y0) + np.float32([[0, 0, cx], [0, 0, cy]])
        art = cv2.warpAffine(
            load(ref)[0], m, size, flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderValue=(255, 255, 255)
        )
        model = cv2.resize(model, size, interpolation=cv2.INTER_AREA)
        move = 0
        if a.color and t[0] != 1:
            w = [color_mask(i, cfg["colors"][a.color]).sum(0) + 1e-6 for i in (art, model)]
            move = round(
                float(np.average(np.arange(size[0]), weights=w[0]) - np.average(np.arange(size[0]), weights=w[1]))
            )
            art = cv2.warpAffine(art, np.float32([[1, 0, -move], [0, 1, 0]]), size, borderValue=(255, 255, 255))
        k = slice(round(half * s), round(half * 3 * s))
        cols.append(
            cv2.copyMakeBorder(
                np.vstack([art[:, k], np.full((6, round(half * 2 * s), 3), (0, 0, 255), np.uint8), model[:, k]]),
                0,
                0,
                0,
                8,
                cv2.BORDER_CONSTANT,
                value=(180, 180, 180),
            )
        )
    im = np.hstack(cols)
    k = min(1, 2560 / im.shape[1])
    cv2.imwrite(a.out, cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA))
    print("左から", " ".join(q[0] for q in shots))


if __name__ == "__main__":
    main()
