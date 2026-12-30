"""これから書く画像を、先に赤い仮の画像で上書きする。

    uv run python pending.py 画像.png ...
    uv run python pending.py --check 画像.png ...

組み立てや描画が途中で落ちると、前の回の画像が残る。それを見て「直った」と取り違えないよう、描く側のスクリプトが最初に呼ぶ。
赤い画像が残っていたら、その画像は描けていない。描く側のスクリプトは最後に --check でも呼ぶ。描く処理が呼ばれないまま終了コード 0 で終わることもあり、
赤い画像のままか、画像が無ければ、終了コードを 1 にして知らせる。
"""

import sys
from pathlib import Path

import cv2
import numpy as np


def blank():
    im = np.full((160, 640, 3), (40, 40, 220), np.uint8)
    return cv2.putText(im, "NOT RENDERED YET", (24, 96), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (255, 255, 255), 4, cv2.LINE_AA)


def mark(paths):
    for p in map(Path, paths):
        p.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(p), blank())


def left(paths):
    """仮の画像のままか、無い画像。"""
    return [p for p in paths if (im := cv2.imread(p)) is None or im.shape == blank().shape and (im == blank()).all()]


if __name__ == "__main__":
    if sys.argv[1:2] == ["--check"]:
        if odd := left(sys.argv[2:]):
            raise SystemExit(f"不合格: 描けていない画像がある: {'、'.join(odd)}")
    else:
        mark(sys.argv[1:])
