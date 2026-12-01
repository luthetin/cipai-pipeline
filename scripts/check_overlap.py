"""检测草稿里文字的"时间+垂直"重叠（标题压卡片、卡片互相压等）。

用与生成器一致的字体度量估算每段文字的垂直占位，再逐对检查。
用法: python check_overlap.py <草稿名>
"""
import json
import os
import sys

DRAFTS = os.environ.get("JY_DRAFTS") or r"C:\cipai\drafts"
US = 1_000_000
FONT_PX_PER_SIZE = 5.5
LINE_FACTOR = 2.0
H = 1077
BOX_PAD = 14          # 黑底框上下内边距


def main():
    name = sys.argv[1]
    c = json.load(open(os.path.join(DRAFTS, name, "draft_content.json"),
                       encoding="utf-8"))
    T = {t["id"]: t for t in c["materials"].get("texts", [])}

    items = []
    for ti, tr in enumerate(c["tracks"]):
        if tr.get("type") != "text":
            continue
        tn = tr.get("name") or "(未命名)"
        if tn in ("口播字幕",):          # 字幕在最底部，单列
            pass
        for s in tr["segments"]:
            m = T.get(s.get("material_id"))
            if not m:
                continue
            ct = json.loads(m["content"])
            txt = ct.get("text", "")
            size = float((ct.get("styles") or [{}])[0].get("size") or 5.0)
            cl = s.get("clip") or {}
            scale = float((cl.get("scale") or {}).get("x") or 1.0)
            y = float((cl.get("transform") or {}).get("y") or 0.0)
            tt = s.get("target_timerange") or {}
            st = (tt.get("start") or 0) / US
            du = (tt.get("duration") or 0) / US
            lines = txt.split("\n")
            hpx = len(lines) * FONT_PX_PER_SIZE * size * scale * LINE_FACTOR
            if (m.get("background_style") or 0) >= 1:
                hpx += BOX_PAD * 2
            half = hpx / 2 / (H / 2)
            items.append(dict(track=ti, name=tn, text=txt[:26], st=st, en=st + du,
                              y0=y - half, y1=y + half, y=y))
    print(f"文字段 {len(items)} 个（不含字幕）\n")

    # 逐对检查
    bad = []
    for i in range(len(items)):
        a = items[i]
        if a["name"] == "口播字幕":
            continue
        for j in range(i + 1, len(items)):
            b = items[j]
            if b["name"] == "口播字幕":
                continue
            # 时间重叠
            if min(a["en"], b["en"]) - max(a["st"], b["st"]) <= 0.15:
                continue
            # 垂直重叠
            ov = min(a["y1"], b["y1"]) - max(a["y0"], b["y0"])
            if ov > 0.01:
                bad.append((ov, a, b))
    bad.sort(reverse=True, key=lambda x: x[0])
    print(f"发现 {len(bad)} 处重叠：\n")
    seen = set()
    for ov, a, b in bad:
        key = (a["name"], b["name"])
        tag = "" if key not in seen else "  (同类)"
        seen.add(key)
        print(f"  重叠 {ov:.3f} 单位")
        print(f"    A [{a['name']}] {a['st']:.1f}-{a['en']:.1f}s y={a['y']:+.3f} "
              f"({a['y0']:+.2f}~{a['y1']:+.2f}) 「{a['text']}」")
        print(f"    B [{b['name']}] {b['st']:.1f}-{b['en']:.1f}s y={b['y']:+.3f} "
              f"({b['y0']:+.2f}~{b['y1']:+.2f}) 「{b['text']}」{tag}")
        if len(seen) > 12:
            print("  ...（更多同类省略）")
            break


if __name__ == "__main__":
    main()
