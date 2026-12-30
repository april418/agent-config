# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "opencv-python-headless"]
# ///
"""部位を設定画の画素に置き換えると、合計点がいくつ上がるかを大きい順に出す。直す順番を決めるときと、手を付けていない伸びしろを探すときに使う。

    uv run ceiling.py views.json [--parts parts.json] [--grid 60] [--jobs 6] [--out ceiling.json]

views.json と描画は compare.py と同じものを使う。parts.json は {"部位名": {"図の名前": [[x0, y0, x1, y1], …]}} の形で、座標は設定画の画素。
範囲が重なる所は、先に書いた部位に入る。どの部位にも入らない所は「ほか」にまとめる。parts.json を渡さなければ、図を grid px のます目に区切る。

置き換えるのは、範囲の中の色と輪郭の両方である。上がり幅は、その部位が設定画と 1 画素も違わなくなったときの値で、立体で届く値とは限らない。
図どうしが食い違う部位は、1 つの図で上げるとほかの図で下がる。上がり幅の大きい部位は、直せる差が残っているか、食い違いだと示せているかを確かめる。
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from compare import crop, load, measure, silhouette, total


def cells(v, grid):
    x0, y0, x1, y1 = v["box"]
    return {
        f"{v['name']} x{x}〜{min(x + grid, x1)} y{y}〜{min(y + grid, y1)}": {
            v["name"]: [[x, y, min(x + grid, x1), min(y + grid, y1)]]
        }
        for y in range(y0, y1, grid)
        for x in range(x0, x1, grid)
    }


def regions(v, parts, shape, s):
    """画素ごとの部位の番号。0 はどの部位でもない所。"""
    label = np.zeros(shape, int)
    for i, p in reversed(list(enumerate(parts.values(), 1))):
        for x0, y0, x1, y1 in p.get(v["name"], ()):
            label[
                max(0, round((y0 - v["box"][1]) * s)) : max(0, round((y1 - v["box"][1]) * s)),
                max(0, round((x0 - v["box"][0]) * s)) : max(0, round((x1 - v["box"][0]) * s)),
            ] = i
    return label


def score(job):
    """図 v の、番号 k の部位だけを設定画に置き換えた点。k が None なら、置き換えない点。"""
    cfg, v, parts, k = job
    cv2.setNumThreads(1)
    s = int(cfg.get("scale", 3))
    r = crop(load(v["ref"])[0], v["box"], s)
    m, alpha = load(v["render"])
    if alpha is None:
        raise SystemExit(f"{v['render']}: 透明な背景の PNG ではない")
    m, alpha = [cv2.resize(i, r.shape[1::-1], interpolation=cv2.INTER_AREA) for i in (m, alpha)]
    if k is not None:
        on = regions(v, parts, r.shape[:2], s) == k
        if not on.any():
            return None
        m[on] = r[on]
        alpha[on] = 255 * (silhouette(r, v["box"], s, v.get("guides", ()))[on] > 0)
    return total(measure(r, m, alpha, v, cfg)[0])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("views")
    ap.add_argument("--parts")
    ap.add_argument("--grid", type=int, default=60)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--top", type=int, default=30)
    ap.add_argument("--out")
    a = ap.parse_args()
    cfg = json.loads(Path(a.views).read_text())
    views = cfg["views"]
    parts = (
        json.loads(Path(a.parts).read_text()) if a.parts else {k: p for v in views for k, p in cells(v, a.grid).items()}
    )
    names = ["ほか", *parts]
    if odd := {k for p in parts.values() for k in p} - {v["name"] for v in views}:
        raise SystemExit(f"parts.json に、views.json に無い図の名前がある: {'、'.join(sorted(odd))}")
    todo = [
        (cfg, v, parts, k)
        for v in views
        for k in [None, *(i for i, n in enumerate(names) if i == 0 or v["name"] in parts[n])]
    ]
    with ProcessPoolExecutor(a.jobs) as pool:
        got = {(j[1]["name"], j[3]): p for j, p in zip(todo, pool.map(score, todo), strict=True)}
    now = {v["name"]: got[v["name"], None] for v in views}
    gain = {n: {v: got[v, k] - now[v] for v in now if got.get((v, k)) is not None} for k, n in enumerate(names)}
    rank = sorted(gain, key=lambda n: -sum(gain[n].values()))
    print(f"今の合計点 {np.mean(list(now.values())):.4f}  " + "  ".join(f"{v} {p:.4f}" for v, p in now.items()))
    for n in rank[: a.top]:
        print(
            f"  {sum(gain[n].values()) / len(views):+.4f}  {n}  "
            + "  ".join(f"{v} {g:+.4f}" for v, g in gain[n].items())
        )
    if a.out:
        Path(a.out).write_text(json.dumps({"now": now, "gain": gain}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
