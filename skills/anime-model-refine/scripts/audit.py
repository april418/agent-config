"""全身を部位に区切り、すべての部位を closeup.py で並べて作る。前の出力があれば、画素の変わった部位と場所を出す。

    uv run python audit.py views.json parts.json --pose 出力先/oblique.json \
        --render "blender -b out/model.blend --python-exit-code 1 -P scripts/render.py --" --out out/_audit [--prev 前の出力] [部位名 ...]

parts.json は、部位の名前ごとに closeup.py の引数を書いたもの。

    {"hand": {"part": "body", "at": [145, 590], "y": [478, 585], "width": 70}}

部位名を渡すと、その部位だけを作る。--prev を渡すと、下の段（モデル）を前の出力と比べ、
変わった画素の数を多い順に印字し、変わった所を枠で囲んだ画像を <out>/changed/ に置く。
"""

import argparse
import concurrent.futures as cf
import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
from pending import mark


def lower(path):
    """並べた画像のうち、赤い仕切りより下（モデルの段）の開始行と画像を返す。"""
    img = cv2.imread(str(path))
    red = np.where((np.abs(img.astype(int) - (0, 0, 255)).sum(2) < 60).mean(1) > 0.6)[0]
    return img, int(red[-1]) + 1


def changed(now, prev, out):
    img, y = lower(now)
    old = cv2.imread(str(prev))
    if old is None or old.shape != img.shape:
        return None
    mask = (np.abs(img[y:].astype(int) - old[y:].astype(int)).max(2) > 40).astype(np.uint8)
    count = int(mask.sum())
    if count:
        for c in cv2.findContours(cv2.dilate(mask, np.ones((9, 9))), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            x, top, w, h = cv2.boundingRect(c)
            cv2.rectangle(img, (x, y + top), (x + w, y + top + h), (255, 0, 255), 3)
        cv2.imwrite(str(out), img)
    return count


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("views")
    ap.add_argument("parts")
    ap.add_argument("names", nargs="*")
    ap.add_argument("--pose", required=True)
    ap.add_argument("--render", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--prev")
    ap.add_argument("--jobs", type=int, default=4, help="同時に描く部位の数")
    a = ap.parse_args()
    parts = json.loads(Path(a.parts).read_text())
    names = a.names or list(parts)
    out = Path(a.out)
    if a.prev and Path(a.prev).resolve() == out.resolve():
        raise SystemExit("--prev には、--out と別のフォルダを渡す。同じだと、前の絵を上書きしてから比べることになる")
    mark(out / f"{n}.png" for n in names)

    def run(name):
        p = parts[name]
        cmd = [
            sys.executable,
            str(Path(__file__).with_name("closeup.py")),
            a.views,
            "--pose",
            a.pose,
            "--part",
            p["part"],
            "--at",
            ",".join(map(str, p["at"])),
            "--y",
            *map(str, p["y"]),
            "--width",
            str(p["width"]),
            "--render",
            a.render,
            "--out",
            str(out / f"{name}.png"),
            *(x for k in ("color", "zoom") if k in p for x in (f"--{k}", str(p[k]))),
        ]
        r = subprocess.run(cmd, capture_output=True, text=True, check=False)
        return name, r.returncode, r.stderr[-300:]

    failed = []
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        for name, code, err in ex.map(run, names):
            if code:
                failed.append(name)
                print(name, "失敗", err)
    print(f"{len(names) - len(failed)} 部位を {out} に作った")
    if a.prev:
        (out / "changed").mkdir(exist_ok=True)
        rows = [
            (changed(out / f"{n}.png", Path(a.prev) / f"{n}.png", out / "changed" / f"{n}.png"), n)
            for n in names
            if n not in failed
        ]
        for count, name in sorted(rows, key=lambda r: -1 if r[0] is None else -r[0]):
            if count is None:
                print(f"{name}: 前の出力が無いか、大きさが違う")
            elif count:
                print(f"{name}: {count} 画素が変わった")
        print(f"変わらない部位: {sum(c == 0 for c, _ in rows)}")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
