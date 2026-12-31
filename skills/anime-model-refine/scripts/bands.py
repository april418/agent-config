"""全身を横の帯に分け、上に設定画、下にモデルを同じ倍率で並べる。

    uv run python bands.py views.json --y 10 985 --half 190 --render "blender -b out/_draft.blend --python-exit-code 1 -P scripts/render.py --" --out out/_bands

部位を選ぶ closeup.py と違い、端から端まで 1 回ずつ見る。合計点が動かなくなった後の見直しに使う。
1 本のはずの線が 2 本ある、縁の線が途中で消える、ある図にだけある線がほかの図にも出る、といった差は、点数にも色の塊の一覧にも出ない。
出力は <図の名前>_<帯の上端の y>.png。前の回の帯が残らないよう、描く前に赤い仮の画像に替える。
"""

import argparse
import json
import shlex
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np
from compare import load, origin
from oblique import matrix
from pending import mark


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("views")
    ap.add_argument("--y", nargs=2, type=int, required=True, help="見る範囲の上端と下端")
    ap.add_argument("--half", type=int, required=True, help="中心から左右の端までの幅")
    ap.add_argument("--render", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--step", type=int, default=120, help="帯の高さ")
    ap.add_argument("--zoom", type=int, default=4)
    a = ap.parse_args()
    s, w = a.zoom, a.half
    ys = list(range(*a.y, a.step))
    if len(ys) > 1 and a.y[1] - ys[-1] < a.step / 2:  # 短い余りは、前の帯にまとめる
        ys.pop()
    bands = [
        (v, y0, y1) for v in json.loads(Path(a.views).read_text())["views"] for y0, y1 in zip(ys, [*ys[1:], a.y[1]])
    ]
    names = [Path(a.out) / f"{v['name']}_{y:03d}.png" for v, y, _ in bands]
    if any("az" not in v or "zero" not in v for v, *_ in bands):
        raise SystemExit("views.json の view に、方位角 az と、モデルの座標 (0, 0) が来る位置 zero を書く")
    mark(names)
    tmp, args = Path(tempfile.mkdtemp()), []
    for i, (v, y0, y1) in enumerate(bands):
        args += [str(tmp / f"{i}.png"), *map(str, (v["az"], -w, w, y0, y1, s)), "neutral"]
    r = subprocess.run(shlex.split(a.render) + args, capture_output=True, text=True, check=False)
    if r.returncode:
        raise SystemExit(r.stdout[-1500:] + r.stderr[-1500:])
    for i, (v, y0, y1) in enumerate(bands):
        size = (2 * w * s, (y1 - y0) * s)
        m = matrix((1, *origin(v)), s, -w, y0)
        art = cv2.warpAffine(
            load(v["ref"])[0], m, size, flags=cv2.INTER_CUBIC | cv2.WARP_INVERSE_MAP, borderValue=(255, 255, 255)
        )
        model = cv2.resize(load(tmp / f"{i}.png")[0], size, interpolation=cv2.INTER_AREA)
        cv2.imwrite(str(names[i]), np.vstack([art, np.full((6, size[0], 3), (0, 0, 255), np.uint8), model]))
    print("RESULT", len(names), "枚", a.out)


if __name__ == "__main__":
    main()
