"""見本の回転動画が使えるかを測り、向きの分かったコマを書き出す。

    uv run python turntable.py 動画.mp4 --out 出力先 [--front 0] [--last 239] [--key 90:65 --key 180:121 --key 270:176] [--every 15]

動画の代わりに、連番の画像が入ったフォルダも渡せる。--front は正面のコマ、--last は 1 周して正面に戻ったコマ。
設定画から始まる動画では、冒頭の設定画のコマを数えず、頭だけになった最初の正面を --front に渡す。

- 同じ絵: 前のコマとほとんど変わらないコマ。生成動画は同じ絵を数コマ続けることがあり、当てはめの重みが偏るので 1 枚に減らす
- 上端・下端・高さ・中心のぶれ: 人物の大きさか位置が回転の途中で変わっていないか。髪や腕で外形の幅は変わるので、幅は見ない
- 枠への接触: 端が切れているコマ
- 始めと終わり: 1 周して同じ絵へ戻ったか。戻らなければ、途中で形か表情が変わっている
- 真後ろの候補: 正面の輪郭を裏返した形に最も近いコマ。等速なら中央に来る。ずれていれば回る速さが一定ではない

向きは時刻から決めない。真横と真後ろを目で見て決め、--key に「角度:コマ」で渡すと、その間だけを補間する。
結果は report.json、角度の表は angles.json、角度ごとのコマは az_<角度>.png に書く。許す差を超えた項目があれば終了コード 1。
許す差は仮の値で、実際の動画で決めたものではない。--drift と --seam で変える。背景は無地であること。
"""

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np


def read(path):
    p = Path(path)
    if p.is_dir():
        files = sorted(f for f in p.iterdir() if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"))
        return [cv2.imread(str(f)) for f in files]
    cap, out = cv2.VideoCapture(str(p)), []
    while True:
        ok, f = cap.read()
        if not ok:
            return out
        out.append(f)


def silhouette(f, level):
    """四隅の色を背景とみなし、最大のひとかたまりを人物とする。"""
    c = np.concatenate([f[:8, :8], f[:8, -8:]]).reshape(-1, 3)
    m = (np.abs(f.astype(int) - np.median(c, axis=0)).max(axis=2) > level).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(m)
    return lab == 1 + int(np.argmax(st[1:, 4])) if n > 1 else m > 0


def repeats(frames):
    """前のコマと同じ絵かどうか。差が 2 つの群に分かれないときは、同じ絵は無いとする。"""
    d = np.array([np.inf] + [np.abs(a.astype(int) - b.astype(int)).mean() for a, b in zip(frames, frames[1:])])
    v = np.sort(d[1:])
    if not len(v):
        return np.zeros(len(frames), bool)
    g = np.log(v + 0.01)
    i = int(np.argmax(np.diff(g))) if len(g) > 1 else 0
    if len(g) < 2 or np.diff(g)[i] < np.log(3):
        return d < 1e-9
    return d <= v[i]


def iou(a, b):
    return (a & b).sum() / max((a | b).sum(), 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--out", required=True)
    ap.add_argument("--front", type=int, default=0)
    ap.add_argument("--last", type=int)
    ap.add_argument("--key", action="append", default=[], help="角度:コマ")
    ap.add_argument("--every", type=float, default=15)
    ap.add_argument("--level", type=int, default=18, help="背景との色の差")
    ap.add_argument("--drift", type=float, default=1.0, help="上端・下端・高さのぶれ（身長に対する %%）")
    ap.add_argument("--seam", type=float, default=0.97, help="始めと終わりの輪郭の IoU の下限")
    a = ap.parse_args()
    frames = read(a.video)
    last = len(frames) - 1 if a.last is None else a.last
    if not frames or not 0 <= a.front < last < len(frames):
        sys.exit(f"コマの範囲が正しくない（{len(frames)} コマ、front {a.front}、last {last}）")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    use = frames[a.front : last + 1]
    sil = [silhouette(f, a.level) for f in use]
    if not all(s.any() for s in sil):
        sys.exit("人物の写っていないコマがある。--front と --last を見直す")
    box = np.array([[*np.flatnonzero(s.any(axis=1))[[0, -1]], *np.flatnonzero(s.any(axis=0))[[0, -1]]] for s in sil])
    h, w = sil[0].shape
    tall = np.median(box[:, 1] - box[:, 0])
    rep = repeats(use)
    edge = [int(i + a.front) for i, b in enumerate(box) if b[0] == 0 or b[1] == h - 1 or b[2] == 0 or b[3] == w - 1]
    n = len(use) - 1
    half = range(int(n * 0.35), int(n * 0.65) + 1)

    def centred(s, b):
        c = (b[2] + b[3]) // 2
        return np.roll(s, w // 2 - c, axis=1)

    mirror = np.roll(centred(sil[0], box[0])[:, ::-1], 1 - w % 2, axis=1)  # 幅が偶数だと、裏返した中心が 1px ずれる
    back = max(half, key=lambda i: iou(mirror, centred(sil[i], box[i])))
    report = {
        "frames": len(use),
        "distinct": int((~rep).sum()),
        "top_drift_pct": round(float(np.ptp(box[:, 0]) / tall * 100), 2),
        "bottom_drift_pct": round(float(np.ptp(box[:, 1]) / tall * 100), 2),
        "height_drift_pct": round(float(np.ptp(box[:, 1] - box[:, 0]) / tall * 100), 2),
        "touching_edge": edge,
        "seam_iou": round(float(iou(sil[0], sil[-1])), 4),
        "seam_color": round(float(np.abs(use[0].astype(int) - use[-1].astype(int))[sil[0] & sil[-1]].mean()), 2),
        "back_candidate": back + a.front,
        "back_if_steady": a.front + n / 2,
    }
    bad = [k for k in ("top_drift_pct", "bottom_drift_pct", "height_drift_pct") if report[k] > a.drift]
    bad += ["touching_edge"] * bool(edge) + ["seam_iou"] * (report["seam_iou"] < a.seam)
    report["failed"] = bad
    key = {0.0: a.front, 360.0: last}
    for k in a.key:
        ang, f = k.split(":")
        key[float(ang)] = int(f)
    ang = np.array(sorted(key))
    pos = np.array([key[x] for x in ang], float)
    if (np.diff(pos) <= 0).any():
        sys.exit("--key のコマは角度の順に増えていなければならない")
    table = [
        {"frame": i + a.front, "az": round(float(np.interp(i + a.front, pos, ang)), 2), "repeat": bool(rep[i])}
        for i in range(len(use))
    ]
    (out / "angles.json").write_text(json.dumps(table, indent=1))
    (out / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
    for old in out.glob("az_*.png"):
        old.unlink()
    for t in np.arange(0, 360, a.every):
        f = min(table, key=lambda r: abs(r["az"] - t))["frame"]
        cv2.imwrite(str(out / f"az_{t:05.1f}.png"), frames[f])
    for k, v in report.items():
        print(f"{k}: {v}")
    if len(key) == 2:
        print("注意: --key が無いので、角度は等速とみなした値。真横と真後ろを目で決めて渡す")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
