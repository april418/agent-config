"""部品ごとに色を変えた blend を書く。線や面がどの部品のものかを、描いて確かめるのに使う。

    blender -b 下書き.blend --python-exit-code 1 -P idcolor.py -- 出力.blend 名前の頭,名前の頭,...

オブジェクト名がその頭で始まる部品を、色相を分けた平らな色にする。輪郭線の "Outline_..." は同じ部品の暗い色になる。
色と名前の対応は印字する。部品が少ないメッシュにまとめてある書き出し後の blend では分けられないので、まとめる前のものを渡す。
"""

import colorsys
import sys

import bpy

out, prefixes = sys.argv[sys.argv.index("--") + 1], sys.argv[sys.argv.index("--") + 2].split(",")
for i, prefix in enumerate(prefixes):
    color = colorsys.hsv_to_rgb(i / len(prefixes), 1, 1)
    print("ID", prefix, [round(255 * v) for v in color])
    for ob in bpy.data.objects:
        if ob.type != "MESH" or not ob.name.replace("Outline_", "").startswith(prefix):
            continue
        dim = 0.4 if ob.name.startswith("Outline_") else 1
        mat = bpy.data.materials.new("id")
        mat.use_nodes = True
        nodes = mat.node_tree.nodes
        nodes.clear()
        emit = nodes.new("ShaderNodeEmission")
        emit.inputs[0].default_value = (*[(c * dim) ** 2.2 for c in color], 1)
        mat.node_tree.links.new(emit.outputs[0], nodes.new("ShaderNodeOutputMaterial").inputs[0])
        mat.use_backface_culling = dim < 1
        ob.data.materials.clear()
        ob.data.materials.append(mat)
        ob.data.polygons.foreach_set("material_index", [0] * len(ob.data.polygons))
bpy.ops.wm.save_as_mainfile(filepath=out)
