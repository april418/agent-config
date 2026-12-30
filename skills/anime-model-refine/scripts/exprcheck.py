"""書き出した GLB / VRM の表情が、同じ頂点を取り合っていないかを調べる。Blender は要らない。

    uv run python exprcheck.py モデル.vrm [--allow Joy:A ...] [--least 1e-5]

- 重なり: 目・口・感情の表情どうしが同じ頂点を動かす組。同時に掛かると移動量が足され、口が二重に開く、まぶたが突き抜ける、といった崩れになる
- 空の表情: 頂点も材質も動かさない表情
- 同じ名前: 骨と部品などに同じ名前のノードがある。Unity の取り込みで骨を選べず落ちることがある

VRM では表情の組で調べる。VRM 1.0 の override（blend / block）で相手を弱めると書いてある組は、重なりに数えない。
同時に掛からない組（まばたきの左右と両目、母音どうし、感情どうし、視線どうし）は調べない。母音は混ざるので、組にして絵で確かめる。
VRM ではない GLB では、すべてのシェイプキーの組を一覧にするだけで、合否は付けない。--allow で、意図した組を外す。
重なりか、同じ名前があれば終了コード 1。動かす量が least（モデルの単位）以下の頂点は数えない。
"""

import argparse
import itertools
import json
import struct
import sys
from collections import Counter

import numpy as np

KIND = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
GROUP = {
    **dict.fromkeys(("aa", "ih", "ou", "ee", "oh", "a", "i", "u", "e", "o"), "口"),
    **dict.fromkeys(("blink", "blinkleft", "blinkright", "blink_l", "blink_r"), "まばたき"),
    **dict.fromkeys(("lookup", "lookdown", "lookleft", "lookright"), "視線"),
    **dict.fromkeys(("happy", "angry", "sad", "relaxed", "surprised", "joy", "sorrow", "fun"), "感情"),
}
OVERRIDE = {"口": "overrideMouth", "まばたき": "overrideBlink", "視線": "overrideLookAt"}


def load(path):
    with open(path, "rb") as f:
        b = f.read()
    if b[:4] != b"glTF":
        sys.exit("GLB / VRM ではない")
    n = struct.unpack("<I", b[12:16])[0]
    return json.loads(b[20 : 20 + n]), b[28 + n :]


def view(g, b, index, offset, kind, count, width):
    v = g["bufferViews"][index]
    t = np.dtype(kind)
    start, step = v.get("byteOffset", 0) + offset, v.get("byteStride", t.itemsize * width)
    raw = np.frombuffer(b, "u1", step * (count - 1) + t.itemsize * width, start)
    return (
        np.lib.stride_tricks.as_strided(raw, (count, t.itemsize * width), (step, 1))
        .copy()
        .view(t)
        .reshape(count, width)
    )


def deltas(g, b, i):
    a = g["accessors"][i]
    if a["type"] != "VEC3":
        sys.exit("シェイプキーの形が VEC3 ではない")
    out = np.zeros((a["count"], 3))
    if "bufferView" in a:
        out[:] = view(g, b, a["bufferView"], a.get("byteOffset", 0), KIND[a["componentType"]], a["count"], 3)
    if "sparse" in a:
        s, x, v = a["sparse"], a["sparse"]["indices"], a["sparse"]["values"]
        at = view(g, b, x["bufferView"], x.get("byteOffset", 0), KIND[x["componentType"]], s["count"], 1)[:, 0]
        out[at] = view(g, b, v["bufferView"], v.get("byteOffset", 0), KIND[a["componentType"]], s["count"], 3)
    return out


def targets(g, b, least):
    """(メッシュ, 番号) ごとの、動く頂点の集合。頂点は使っている POSITION と番号で見分ける。"""
    out, names = {}, {}
    for m, mesh in enumerate(g.get("meshes", [])):
        label = (
            mesh.get("extras", {}).get("targetNames")
            or mesh["primitives"][0].get("extras", {}).get("targetNames")
            or []
        )
        for prim in mesh["primitives"]:
            for t, tar in enumerate(prim.get("targets", [])):
                names[m, t] = label[t] if t < len(label) else f"{mesh.get('name', m)}#{t}"
                hit = out.setdefault((m, t), set())
                if "POSITION" in tar:
                    d = np.linalg.norm(deltas(g, b, tar["POSITION"]), axis=1)
                    hit |= {(prim["attributes"]["POSITION"], int(i)) for i in np.flatnonzero(d > least)}
    return out, names


def expressions(g, move):
    """表情の名前 → (組, 動く頂点, 弱める相手の組, 材質だけを変えるか)。VRM でなければ None。"""
    ext, out = g.get("extensions", {}), {}
    if "VRMC_vrm" in ext:
        e = ext["VRMC_vrm"].get("expressions", {})
        for name, x in [*e.get("preset", {}).items(), *e.get("custom", {}).items()]:
            v = set()
            for k in x.get("morphTargetBinds", []):
                if k.get("weight", 1) > 0:
                    v |= move.get((g["nodes"][k["node"]].get("mesh"), k["index"]), set())
            weak = {c for c, o in OVERRIDE.items() if x.get(o, "none") != "none"}
            out[name] = (
                GROUP.get(name.lower(), "そのほか"),
                v,
                weak,
                bool(x.get("materialColorBinds") or x.get("textureTransformBinds")),
            )
    elif "VRM" in ext:
        for x in ext["VRM"].get("blendShapeMaster", {}).get("blendShapeGroups", []):
            v = set()
            for k in x.get("binds", []):
                if k.get("weight", 100) > 0:
                    v |= move.get((k["mesh"], k["index"]), set())
            key = x.get("presetName", "unknown").lower()
            out[x.get("name") or key] = (GROUP.get(key, "そのほか"), v, set(), bool(x.get("materialValues")))
    else:
        return None
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model")
    ap.add_argument("--allow", nargs="*", default=[])
    ap.add_argument("--least", type=float, default=1e-5)
    a = ap.parse_args()
    g, b = load(a.model)
    move, names = targets(g, b, a.least)
    expr = expressions(g, move)
    judge = expr is not None
    if not judge:
        expr = {f"{names[k]}@{g['meshes'][k[0]].get('name', k[0])}": (str(k), v, set(), False) for k, v in move.items()}
    allow = {frozenset(x.lower().split(":")) for x in a.allow}
    bad = 0
    if not expr:
        print("表情が無い")
    for name, (_, v, _, mat) in expr.items():
        if not v and not mat and name.lower() != "neutral":
            print(f"空の表情 {name}")
    for (p, (gp, vp, wp, _)), (q, (gq, vq, wq, _)) in itertools.combinations(expr.items(), 2):
        both = len(vp & vq)
        if (
            not both
            or (gp == gq and gp != "そのほか")
            or frozenset((p.lower(), q.lower())) in allow
            or gq in wp
            or gp in wq
        ):
            continue
        bad += judge
        print(
            f"重なり {p} × {q}: {both} 頂点（{p} の {100 * both / len(vp):.0f}%、{q} の {100 * both / len(vq):.0f}%）"
        )
    same = {n: c for n, c in Counter(n.get("name") for n in g.get("nodes", []) if n.get("name")).items() if c > 1}
    for n, c in same.items():
        print(f"同じ名前 {n}: {c} 個")
    print(f"表情 {len(expr)}  重なり {bad if judge else '（一覧のみ）'}  同じ名前 {len(same)}")
    sys.exit(bool(bad or same))


if __name__ == "__main__":
    main()
