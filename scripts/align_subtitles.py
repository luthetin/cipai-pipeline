"""把字幕时间从"按字数估算"切换到 FunASR 逐字真实时间。

输入 : narration/align_funasr.json（逐字绝对毫秒）、<词牌>-字幕表-实测.json
输出 : <词牌>-字幕表-对齐.json（新表，不覆盖原表）
       review/timing_align_report.md（对齐前后偏差统计）

关键点
- align 的 s_abs/e_abs 与实测表**同为片头前坐标系**（标题空隙已烘进 start_abs），
  两者可直接比较，不要再加 8.6s —— 这个坑踩过。
- 字幕行文本是段落文本的**子串**（但行尾标点被剥离），按"段落内字符偏移"定位；
  段落原文与 ASR 识别串之间用 difflib 对齐，再映射到 chars 的时间。
"""
import difflib
import json
import os
import re
import sys
from statistics import median

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CIPAI = os.path.basename(ROOT)
ALIGN = os.path.join(ROOT, "narration", "align_funasr.json")
OLD = os.path.join(ROOT, f"{CIPAI}-字幕表-实测.json")
NEW = os.path.join(ROOT, f"{CIPAI}-字幕表-对齐.json")
REPORT = os.path.join(ROOT, "review", "timing_align_report.md")

PUNCT = "，。、；：？！…—「」『』“”‘’（）《》〈〉·　 \t\n\r"


def norm(s):
    return "".join(ch for ch in s if ch not in PUNCT)


def main():
    align = json.load(open(ALIGN, encoding="utf-8"))
    old = json.load(open(OLD, encoding="utf-8"))
    lines = old["lines"]

    # 段落号 -> align 条目
    by_num = {}
    for k, v in align.items():
        m = re.search(r"para_(\d+)", str(v.get("name") or ""))
        if m:
            by_num[int(m.group(1))] = v

    # 按段落分组字幕行
    groups = {}
    for ln in lines:
        groups.setdefault(int(ln["para"]), []).append(ln)
    for g in groups.values():
        g.sort(key=lambda x: int(x["index"]))

    new_lines = []
    deltas = []          # (index, old_start, new_start, delta, text)
    unmatched = []

    for para_num, g in sorted(groups.items()):
        a = by_num.get(para_num)
        if not a:
            unmatched.append(para_num)
            new_lines.extend(g)
            continue
        chars = a["chars"]
        rec = norm(a.get("rec_text") or "".join(c["c"] for c in chars))
        # 段落的"原文"= 该段各行文本按顺序拼接（行内标点保留与否不影响索引：我们只用归一化串）
        para_text_raw = "".join(x["text"] for x in g)
        orig = norm(para_text_raw)

        # difflib：把 orig 的每个字符映射到 rec 的下标（None = 该字在识别串里没有对应）
        sm = difflib.SequenceMatcher(None, orig, rec, autojunk=False)
        o2r = [None] * len(orig)
        for blk in sm.get_matching_blocks():
            for i in range(blk.size):
                oi, ri = blk.a + i, blk.b + i
                if oi < len(o2r) and ri < len(rec):
                    o2r[oi] = ri
        # 未匹配的字符：沿用前一个已知下标（保持单调）
        last = 0
        for i in range(len(o2r)):
            if o2r[i] is None:
                o2r[i] = last
            else:
                last = o2r[i]

        # 逐行分配
        cursor = 0
        for x in g:
            ln_norm = norm(x["text"])
            if not ln_norm:
                new_lines.append(x)
                continue
            start_o = orig.find(ln_norm, max(0, cursor - 2))
            if start_o < 0:
                start_o = cursor
            end_o = min(start_o + len(ln_norm) - 1, len(orig) - 1)
            cursor = end_o + 1
            r0 = o2r[start_o] if start_o < len(o2r) else None
            r1 = o2r[end_o] if end_o < len(o2r) else None
            if r0 is None or r1 is None or r0 >= len(chars) or r1 >= len(chars):
                new_lines.append(x)
                continue
            ns = chars[r0]["s_abs"] / 1000.0
            ne = chars[r1]["e_abs"] / 1000.0
            if ne <= ns:
                ne = ns + 0.5
            y = dict(x)
            y["start_est"] = x["start"]
            y["start"] = round(ns, 3)
            y["duration"] = round(ne - ns, 3)
            y["timing"] = "funasr"
            new_lines.append(y)
            deltas.append((int(x["index"]), float(x["start"]), ns, ns - float(x["start"]), x["text"]))

    # 单调性修正：后一条起点不得早于前一条
    fixed = 0
    for i in range(1, len(new_lines)):
        p, c = new_lines[i - 1], new_lines[i]
        pe = float(p["start"]) + float(p["duration"])
        if float(c["start"]) < pe - 0.05:
            c["start"] = round(pe + 0.02, 3)
            fixed += 1

    # ★夹出标题窗口：字幕绝不允许落进板块标题占用的时段。
    # 教训：标题空隙插在段落之间，但段落的音频时长可能跨过空隙，
    # 于是逐字对齐后会有整条字幕骑在空隙上（实测 4 处 FAIL）。
    slots = sorted([list(map(float, w)) for w in (old.get("title_slots") or [])])
    clamped = 0
    for c in new_lines:
        a = float(c["start"])
        b = a + float(c["duration"])
        for w0, w1 in slots:
            if a < w1 - 0.02 and b > w0 + 0.02:
                if a <= w0 + 0.02:            # 起点在窗口前 → 收尾到窗口前
                    nb = max(a + 0.4, w0 - 0.02)
                    c["duration"] = round(nb - a, 3)
                else:                          # 起点在窗口内 → 整体挪到窗口后
                    c["start"] = round(w1 + 0.02, 3)
                clamped += 1
                a = float(c["start"])
                b = a + float(c["duration"])
    # 夹完再跑一次单调性
    for i in range(1, len(new_lines)):
        p, c = new_lines[i - 1], new_lines[i]
        pe = float(p["start"]) + float(p["duration"])
        if float(c["start"]) < pe - 0.05:
            c["start"] = round(pe + 0.02, 3)

    new = dict(old)
    new["lines"] = new_lines
    new["timing_source"] = "funasr-char-align"
    new["total_duration"] = round(max(float(x["start"]) + float(x["duration"]) for x in new_lines), 3)
    new["total_s"] = new["total_duration"]
    new["count"] = len(new_lines)
    json.dump(new, open(NEW, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    # 报告
    ds = sorted(d[3] for d in deltas)
    os.makedirs(os.path.dirname(REPORT), exist_ok=True)
    with open(REPORT, "w", encoding="utf-8") as f:
        f.write(f"# {CIPAI} 字幕时间对齐报告（FunASR 逐字）\n\n")
        f.write(f"- 字幕行 {len(new_lines)}，其中按真实时间重排 {len(deltas)} 行；"
                f"单调性修正 {fixed} 行；段落未匹配 {len(unmatched)}\n")
        f.write(f"- **偏差 = 新起点 − 原估算起点**（负数=原来偏早）\n\n")
        if ds:
            f.write(f"| 统计 | 值 |\n| --- | --- |\n")
            f.write(f"| 中位数 | {median(ds):+.3f}s |\n")
            f.write(f"| 均值 | {sum(ds)/len(ds):+.3f}s |\n")
            f.write(f"| 最小值(最偏早) | {ds[0]:+.3f}s |\n")
            f.write(f"| 最大值(最偏晚) | {ds[-1]:+.3f}s |\n")
            p90 = ds[int(len(ds) * 0.9)]
            f.write(f"| 90 分位 | {p90:+.3f}s |\n\n")
        f.write("## 偏差最大的 20 条\n\n| # | 原起点 | 新起点 | 偏差 | 文本 |\n| --- | --- | --- | --- | --- |\n")
        for i, o, n, d, t in sorted(deltas, key=lambda z: abs(z[3]), reverse=True)[:20]:
            f.write(f"| {i} | {o:.2f} | {n:.2f} | {d:+.3f} | {t[:26]} |\n")
    print(f"新表: {NEW}")
    print(f"报告: {REPORT}")
    if ds:
        print(f"偏差中位 {median(ds):+.3f}s / 均值 {sum(ds)/len(ds):+.3f}s / "
              f"区间 [{ds[0]:+.3f}, {ds[-1]:+.3f}]  重排 {len(deltas)} 行")


if __name__ == "__main__":
    main()
