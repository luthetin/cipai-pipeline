"""锚点时序核对器 —— 从 CARD_GROUPS 定义侧读锚点，与草稿实际起时比对。

用法: python check_anchor_timing.py <草稿名> --proj <词牌> [--align <对齐表>]
  ★失败（锚点不唯一）→ 退出码 1；任何异常都不得静默通过

G21 判据（两条，都只看"唯一性"）：
  A. 锚点用**引擎的原样子串**匹配字幕表，命中 >=2 条 → FAIL
     事故：两首例词都写了「先看前段。」→ 引擎只命中第一处
           → 第二首的卡片**全被定到第一首的时间上**（报 6 处同槽位冲突）
  B. 同一锚点串被 **>=2 个不同 card group** 引用 → FAIL
     （不同组共用锚点 = 两组卡片同时开播 = 必错位；
       同一组内共用是引擎设计，属正常，只 warn）

规格事故（本轮真实发生，必须记住）：
  1. 曾"先去标点再匹配" → 「总评。」变「总评」，「总评两句。…」也含「总评」→ 报"命中 2 条" ✗
     而引擎是**原样子串**匹配：「总评。」不是「总评两句。…」的子串 → 其实唯一 ✓
     → 假报警**驱动人去改对的代码**（本轮真发生了）
       「一个会喊狼来了的关口，比没有关口更糟」
  2. 曾把"所有重复出现的字幕句"都当锚点 → 「先看前段。」虽真撞 2 条，
     但它不是脚本里的锚点 → 无影响，不该报 ✗
     → **只查 build 脚本里真正被引用的锚点**
  3. 曾把元组直接喂给正则 → TypeError: expected string or bytes-like object, got 'tuple'
     （enter 可能是 (锚点, 偏移) 元组 → 必须用 anchor_of 统一取锚点串）
"""
import argparse
import importlib.util
import json
import os
import sys

INTRO_SEC = 8.6          # 片头偏移：字幕表是片头前坐标，草稿是片头后
TOL = 0.6                # 仅用于时间差"定位线索"的标红，不是判据
US = 1_000_000
DRAFTS = r"C:\cipai\drafts"
ROOT = r"C:\cipai\workspace"


def anchor_of(v):
    """enter/focus 可能是 str，也可能是 (锚点, 偏移) 元组 —— 统一取锚点串。

    ★崩溃事故：曾直接把元组喂给正则 → TypeError: expected string or bytes-like object, got 'tuple'
    """
    if isinstance(v, str):
        return v
    if isinstance(v, (list, tuple)) and v and isinstance(v[0], str):
        return v[0]
    return ""


def collect_anchors(proj_dir):
    """★只收集 build 脚本里 CARD_GROUPS 真正引用的锚点。

    返回 (groups, [(锚点, {引用它的 group 下标}), ...], 同组内重复的锚点列表)
    """
    p = os.path.join(proj_dir, "tools", "build_cipai_v2.py")
    if not os.path.exists(p):
        return None, [], []
    spec = importlib.util.spec_from_file_location("bc", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    groups = getattr(m, "CARD_GROUPS", None) or getattr(m, "GROUPS", None)
    if not groups:
        return None, [], []

    order = []
    where = {}          # 锚点 -> set(group 下标)
    within = set()      # 同一组内被多次引用的锚点
    for gi, g in enumerate(groups):
        vals = [anchor_of(g.get("enter"))]
        for c in g.get("cards", []) or []:
            vals.append(anchor_of(c.get("enter")))
            vals.append(anchor_of(c.get("focus")))
        vals = [v for v in vals if v]
        for v in vals:
            if v not in where:
                order.append(v)
                where[v] = set()
            where[v].add(gi)
        seen_here = set()
        for v in vals:
            if v in seen_here:
                within.add(v)
            seen_here.add(v)
    return groups, [(k, where[k]) for k in order], sorted(within)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("draft")
    ap.add_argument("--proj", required=True)
    ap.add_argument("--align", default=None)
    a = ap.parse_args()

    proj_dir = os.path.join(ROOT, a.proj)
    align = a.align or os.path.join(proj_dir, f"{a.proj}-字幕表-对齐.json")
    if not os.path.exists(align):
        print(f"✗ 找不到对齐表：{align}")
        return 1
    subs = json.load(open(align, encoding="utf-8"))["lines"]
    subs = sorted(subs, key=lambda r: r["start"])

    dp = os.path.join(DRAFTS, a.draft, "draft_content.json")
    if not os.path.exists(dp):
        print(f"✗ 找不到草稿：{dp}")
        return 1
    with open(dp, "rb") as f:
        head = f.read(1)
    if head != b"{":
        print(f"✗ {a.draft} 不是明文（剪映打开过）→ 先把它转成明文草稿再核（本仓库不含解密工具）")
        return 1
    d = json.load(open(dp, encoding="utf-8"))
    T = {t["id"]: t for t in d["materials"]["texts"]}
    actual = []
    for tr in d["tracks"]:
        if not str(tr.get("name") or "").startswith("卡片"):
            continue
        for sg in tr["segments"]:
            m = T.get(sg.get("material_id"))
            if not m:
                continue
            tt = sg["target_timerange"]
            actual.append((tt["start"] / US, json.loads(m["content"]).get("text", "")))

    groups, anchors, within = collect_anchors(proj_dir)
    if groups is None:
        print("✗ 找不到 CARD_GROUPS（或 build 脚本无法导入）")
        return 1
    if not anchors:
        print("✗ CARD_GROUPS 里没有任何锚点（enter/focus 全为空）—— 请检查内容块")
        return 1

    print(f"=== {a.proj} / {a.draft}：锚点唯一性核对（G21）===")
    print(f"  从 CARD_GROUPS 取到 {len(anchors)} 个锚点（已去重）；字幕表 {len(subs)} 条")
    print("  ★匹配语义 = 引擎的原样子串匹配（不去标点、不归一化）")
    print()

    amb = []            # A：命中 >=2 条
    cross = []          # B：被 >=2 个不同 group 引用
    rows = []
    for key, gis in anchors:
        hits = [(r["start"], r.get("index")) for r in subs if key in r["text"]]
        want = (hits[0][0] + INTRO_SEC) if hits else None
        cand = [x for x in actual if key in x[1]]
        got = min((x[0] for x in cand), default=None)
        diff = (got - want) if (got is not None and want is not None) else None
        rows.append((key, len(hits), hits, want, diff, len(gis)))
        if len(hits) >= 2:
            amb.append((key, len(hits), [round(h[0], 2) for h in hits]))
        if len(gis) >= 2:
            cross.append((key, sorted(gis)))

    print(f"  {'锚点':<22} {'命中':>4} {'组数':>4} {'锚点真实起':>10} {'差值':>8}")
    for key, n, hits, want, diff, ng in rows:
        show = key.replace("\n", "/")[:20]
        parts = []
        if n >= 2:
            parts.append("✗命中不唯一")
        if ng >= 2:
            parts.append("✗跨组共用")
        note = ("  " + " ".join(parts)) if parts else ""
        w = f"{want:10.2f}" if want is not None else f"{'-':>10}"
        df = f"{diff:+8.2f}" if diff is not None else f"{'-':>8}"
        if diff is not None and abs(diff) > TOL:
            df += " ✗"
        print(f"  {show:<22} {n:>4} {ng:>4} {w} {df}{note}")

    print()
    print(f"  ★A 命中不唯一（原样子串 >=2 条）：{len(amb)} 处")
    for key, n, locs in amb[:12]:
        print(f"      「{key[:26]}」命中 {n} 条：{locs}")
    print(f"  ★B 同一锚点被多个 card group 引用：{len(cross)} 处")
    for key, gis in cross[:12]:
        print(f"      「{key[:26]}」被 group {gis} 引用")
    if within:
        print(f"  （参考·仅 warn）同一组内重复引用：{len(within)} 处 -> {[w[:18] for w in within[:6]]}")
    print()
    print("  （参考）差值那一栏【不是判据】，只作定位线索 ✓")
    print("      已知假报模式：同一段整词文本会合法地出现在多张卡上")
    print("      （谱卡下卡 / 通读 / 总评，见 G10 豁免窗）")

    ok = (not amb) and (not cross)
    print()
    if ok:
        print("  结论：锚点全部唯一 ✓（G21 PASS）")
    else:
        print(f"  G21 不通过 ✗（A 命中不唯一 {len(amb)} 处 / B 跨组共用 {len(cross)} 处）")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
