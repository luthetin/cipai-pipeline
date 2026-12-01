"""字幕时间对齐 · 回退方案（段落边界用 FunASR 真实时长，段内按原比例分配）

背景：FunASR 的 timestamp 是**按 token** 给的，按"一字一对"取会得到大量
重复时间戳 → 句子被压成 ~0.2s ✗（实测 172/442 条不可读）。
逐字粒度不可用，故放弃它，改用**段落边界**：

    · 段落的真实起止来自音频本身（narration 里的 wav 时长 / align 的 start_abs+dur）
      → 这是**准的**，也是对齐真正的价值所在
    · 段内每句的时长，按**原估算表**的时长比例分配
      → 保住了原本可读的节奏（原表只有 6 条可疑）

同时保留：
    · 标题空隙夹取（字幕不得骑在板块标题窗口上）
    · 起点单调性（不出现逆序）

不修改原脚本；输出新表，原表保留。
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ALIGN = os.path.join(ROOT, "narration", "align_funasr.json")
PROJ = os.path.basename(ROOT.rstrip("/\\"))   # 从项目根推导当期词牌，勿写死
OLD = os.path.join(ROOT, f"{PROJ}-字幕表-实测.json")
OUT = os.path.join(ROOT, f"{PROJ}-字幕表-对齐.json")
TITLE_SEC = 2.733334
INTRO_SEC = 8.6


def main():
    align = json.load(open(ALIGN, encoding="utf-8"))          # 键=文件名，条目含 name/start_abs/dur
    old = json.load(open(OLD, encoding="utf-8"))
    lines = old["lines"]

    # 段落号 -> 真实起止
    seg = {}
    for k, v in align.items():
        m = re.search(r"para_(\d+)", str(v.get("name") or ""))
        if not m:
            continue
        st = v.get("start_abs")
        du = v.get("dur")
        if st is None or du is None:
            continue
        seg[int(m.group(1))] = (float(st), float(du))

    groups = {}
    for ln in lines:
        groups.setdefault(int(ln["para"]), []).append(ln)
    for g in groups.values():
        g.sort(key=lambda x: int(x["index"]))

    new_lines = []
    skipped = []
    for pn, g in sorted(groups.items()):
        s = seg.get(pn)
        if s is None:
            skipped.append(pn)
            new_lines.extend(g)
            continue
        p_start, p_dur = s
        # 原表里该段各行的时长（用作比例权重）
        w = [max(float(x["duration"]), 0.1) for x in g]
        tot = sum(w)
        scale = p_dur / tot if tot > 0 else 1.0
        cur = p_start
        for x, wi in zip(g, w):
            dur = wi * scale
            y = dict(x)
            y["start_est"] = x["start"]
            y["start"] = round(cur, 3)
            y["duration"] = round(dur, 3)
            y["timing"] = "para_boundary"
            new_lines.append(y)
            cur += dur

    # ---- 标题空隙夹取：字幕不得骑在板块标题窗口上 ----
    # 窗口来源：原表可能带 title_slots；否则按"标题片段的起止"从实测表推出
    slots = old.get("title_slots") or []
    if not slots:
        # 退路：从 align 的段落边界之间找空隙（相邻段之间的空档 >= TITLE_SEC*0.8 视为标题窗口）
        bounds = sorted(seg.values())
        slots = []
        for i in range(len(bounds) - 1):
            gap_s = bounds[i][0] + bounds[i][1]
            gap_e = bounds[i + 1][0]
            if gap_e - gap_s >= TITLE_SEC * 0.8:
                slots.append([gap_s, gap_e])
    clamped = 0
    for y in new_lines:
        a, b = y["start"], y["start"] + y["duration"]
        for ws, we in slots:
            if a < we - 0.02 and b > ws + 0.02:
                if a < ws - 0.05:                 # 尾巴伸进窗口 → 早收
                    y["duration"] = round(max(0.3, ws - 0.05 - a), 3)
                elif b > we + 0.05:                # 头部压在窗口里 → 后移
                    y["start"] = round(we + 0.05, 3)
                clamped += 1
                break

    # 起点单调
    new_lines.sort(key=lambda x: int(x["index"]))
    prev_end = -1.0
    for y in new_lines:
        if y["start"] < prev_end - 0.001:
            y["start"] = round(prev_end, 3)
        prev_end = y["start"] + y["duration"]
    print(f"  标题窗口 {len(slots)} 个，夹取 {clamped} 条")

    json.dump({"lines": new_lines}, open(OUT, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(f"写出 {OUT}")
    print(f"  段落 {len(groups)} 个（用真实边界 {len(seg)} 个，缺失 {len(skipped)} 个）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
