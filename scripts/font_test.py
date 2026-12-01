"""字体生效方式测试：4 个变体放同一份草稿，一次打开即可判断哪种写法有效。

T1 默认（对照）
T2 仅改素材级 font_path          —— 我 v2 的做法（已知显示为默认）
T3 素材级 font_path + content.styles[].font（系统字体写法）
T4 剪映预设「思源中宋」完整注册形式（resource_id + fonts[] + content.styles）

用法: python font_test.py
"""
import json
import os
import sys
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
VENDOR = os.path.join(ROOT, "vendor")
sys.path.insert(0, VENDOR)
sys.path.insert(0, os.path.join(VENDOR, "pyjianyingdraft-0.3.0"))

from pyJianYingDraft.draft_folder import DraftFolder            # noqa: E402
from pyJianYingDraft.track import TrackSpec, TrackType          # noqa: E402
from pyJianYingDraft.text_segment import TextSegment, TextStyle  # noqa: E402
from pyJianYingDraft.segment import ClipSettings                 # noqa: E402
from pyJianYingDraft.time_util import Timerange                  # noqa: E402

DRAFTS_ROOT = os.environ.get("JY_DRAFTS") or r"C:\cipai\drafts"
DRAFT_NAME = "DSH字体测试"
W, H, FPS = 1920, 1077, 30

# 系统字体（已装在 Windows Fonts 下）
SYS_FONT = "C:/Windows/Fonts/STKAITI.TTF"

# 剪映预设「思源中宋」
SY_RESOURCE = "6807743192671195655"
SY_EFFECT = "643579"
SY_MD5 = "e8b002bff0884028c9f13a9d6eeb03bc"
SY_TITLE = "思源中宋"
SY_CACHE = ("C:/cipai/jycache/effect/"
            f"{SY_RESOURCE}/{SY_MD5}/{SY_TITLE}.TTF")

CASES = [
    ("T1 默认字体（对照）", None),
    ("T2 仅素材 font_path", "mat_path"),
    ("T3 系统字体＋content.styles", "sys_styles"),
    ("T4 剪映预设 思源中宋", "preset"),
]


def main():
    folder = DraftFolder(DRAFTS_ROOT)
    script = folder.create_draft(DRAFT_NAME, W, H, FPS)
    ref = script.append_track(TrackSpec(TrackType.text, "字体测试"))

    order = []
    for i, (label, kind) in enumerate(CASES):
        text = f"{label}\n汉字排版样式样例 AaBb 123"
        seg = TextSegment(text, Timerange(i * 3_000_000, 3_000_000),
                          style=TextStyle(size=9.0, align=1),
                          clip_settings=ClipSettings(transform_y=0.4 - i * 0.28))
        script.add_segment(seg, ref)
        order.append((seg.material_id, kind, label))

    script.duration = 12_000_000
    script.save()

    p = os.path.join(DRAFTS_ROOT, DRAFT_NAME, "draft_content.json")
    c = json.load(open(p, encoding="utf-8"))
    texts = {t["id"]: t for t in c["materials"]["texts"]}

    for mid, kind, label in order:
        t = texts.get(mid)
        if not t:
            print(f"!! 找不到 {label} 的素材")
            continue
        content = json.loads(t["content"])
        st = content["styles"][0]
        if kind is None:
            pass                                   # T1 什么都不动
        elif kind == "mat_path":
            t["font_path"] = SYS_FONT              # 只改素材级
        elif kind == "sys_styles":
            t["font_path"] = SYS_FONT
            st["font"] = {"path": SYS_FONT, "id": ""}
        elif kind == "preset":
            t["font_path"] = SY_CACHE
            t["font_resource_id"] = SY_RESOURCE
            t["font_source_platform"] = 1
            t["fonts"] = [{
                "id": str(uuid.uuid4()).upper(),
                "resource_id": SY_RESOURCE,
                "category_id": "preset",
                "category_name": "剪映预设",
                "source_platform": 1,
                "path": SY_CACHE,
                "effect_id": SY_RESOURCE,
                "title": SY_TITLE,
                "request_id": "",
            }]
            st["font"] = {"path": SY_CACHE, "id": SY_RESOURCE}
        t["content"] = json.dumps(content, ensure_ascii=False, separators=(",", ":"))

    json.dump(c, open(p, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))

    print(f"草稿：{os.path.join(DRAFTS_ROOT, DRAFT_NAME)}")
    print(f"文件：{os.path.getsize(p)} 字节\n")
    print("各变体写入了什么：")
    for mid, kind, label in order:
        t = texts[mid]
        content = json.loads(t["content"])
        f = content["styles"][0].get("font")
        print(f"  {label:<26} kind={str(kind):<11}")
        print(f"      material.font_path     = {str(t.get('font_path'))[:76]}")
        print(f"      material.font_resource = {t.get('font_resource_id')}")
        print(f"      material.fonts         = {'有' if t.get('fonts') else '无'}")
        print(f"      content.styles.font    = {json.dumps(f, ensure_ascii=False) if f else '无'}")


if __name__ == "__main__":
    main()
