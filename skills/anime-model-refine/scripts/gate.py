"""検査をまとめて流し、1 つでも不合格なら終了コード 1 で終わる。

    uv run python gate.py gate.json [--from 段の番号]

gate.json の "steps" は段の並び。同じ段の検査は並行で流し、段の中に落ちた検査があれば、古い出力を測らないよう次の段へ進まない。

    {"steps": [[{"name": "下書き", "run": "sh scripts/compare.sh"}],
               [{"name": "目印", "run": "uv run python marks.py views.json gate.json"}]],
     "report": {"path": "out/_compare/report.json", "after": "下書き",
                "limit": {"front.silhouette_iou": [0.92, null], "front.diff_area": [null, 0.16]}}}

report は compare.py の数値の下限と上限。after の検査が終わった後に見る。--from でその検査を飛ばしたときは、今ある report.json で始めに見る。検査ごとの出力は out/_gate/<名前>.log に残る。
"""

import argparse
import concurrent.futures as cf
import json
import subprocess
import time
from pathlib import Path


def run(step, logs):
    t = time.time()
    r = subprocess.run(step["run"], shell=True, capture_output=True, text=True, check=False)
    text = r.stdout + r.stderr
    (logs / f"{step['name']}.log").write_text(text)
    return step["name"], r.returncode, time.time() - t, text


def limits(rep):
    views = json.loads(Path(rep["path"]).read_text())["views"]
    bad = []
    for key, (low, high) in rep["limit"].items():
        v = views
        for k in key.split("."):
            v = v[k]
        if not ((low is None or v >= low) and (high is None or v <= high)):  # NaN も落とす
            bad.append(f"{key} = {v}（範囲 {low} 〜 {high}）")
    return bad


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("gate")
    ap.add_argument(
        "--from",
        dest="start",
        type=int,
        default=1,
        help="この番号の段から流す。前の段の出力が今のモデルのものだと分かっているときだけ使う",
    )
    a = ap.parse_args()
    g = json.loads(Path(a.gate).read_text())
    logs = Path("out/_gate")
    logs.mkdir(parents=True, exist_ok=True)
    failed, rep = [], g.get("report")
    if not 1 <= a.start <= len(g["steps"]):
        raise SystemExit(f"--from は 1〜{len(g['steps'])} で書く")
    if rep and not any(s["name"] == rep.get("after") for st in g["steps"] for s in st):
        raise SystemExit(f"report の after が、steps のどの検査の名前とも違う: {rep.get('after')}")
    if (
        rep
        and not any(s["name"] == rep["after"] for st in g["steps"][a.start - 1 :] for s in st)
        and (b := limits(rep))
    ):
        raise SystemExit("GATE 不合格: 飛ばした段の、設定画との差\n    " + "\n    ".join(b))
    for i, stage in enumerate(g["steps"], 1):
        if i < a.start:
            continue
        with cf.ThreadPoolExecutor(len(stage)) as ex:
            for name, code, sec, text in ex.map(lambda s: run(s, logs), stage):
                print(f"GATE {i} {name}: {'合格' if code == 0 else '不合格'} {sec:.0f} 秒", flush=True)
                if code:
                    failed.append(name)
                    print(
                        "\n".join(
                            "    " + x
                            for x in [t for t in text.splitlines() if "不合格" in t][:12] or text.splitlines()[-12:]
                        )
                    )
                if rep and name == rep["after"] and not code:
                    for b in limits(rep):
                        failed.append("report")
                        print(f"GATE {i} 設定画との差: 不合格 {b}")
        if failed:
            left = [s["name"] for st in g["steps"][i:] for s in st]
            print(
                f"GATE 不合格: {'、'.join(dict.fromkeys(failed))}"
                + (f"。流していない検査: {'、'.join(left)}" if left else "")
            )
            raise SystemExit(1)
    print("GATE すべて合格")


if __name__ == "__main__":
    main()
