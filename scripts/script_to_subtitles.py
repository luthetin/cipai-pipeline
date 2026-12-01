"""文案 → 字幕表（按范例实测的字幕切分规则）。

规则（来自《水调歌头·剪辑范例》实测）：
  * 一句一屏，按标点切成短句
  * 目标 8–16 字，单屏上限 20 字
  * 语速按 4.5 字/秒估时长，单屏最短 1.2s
  * 句间留 0.6s 空隙
  * 多音字注音等括注保留

用法: python script_to_subtitles.py <文案.md> [输出前缀]
"""
import json
import os
import re
import sys

SPEED = 4.5          # 字/秒
GAP = 0.6            # 句间空隙（秒）
MIN_DUR = 1.2
TARGET = 14          # 目标字数
MAX_LEN = 20         # 单屏上限

# 断句标点（保留标点）
BREAK = "。！？；，、：——…"
# 注意：不能用 startswith("*") 来跳过列表项 —— 那会把所有以 **粗体** 开头的
# 正文段落一起丢掉（曾导致 21 段内容缺失）。列表项要用正则单独判断。
SKIP_PREFIX = ("#", ">", "|", "-", "`", "【待核", "【源", "---")
SKIP_RE = (re.compile(r"^[-*+]\s+"),        # 无序列表
           re.compile(r"^\d+\.\s"),          # 有序列表
           re.compile(r"^[─\-=]{3,}$"))      # 分隔线


def clean_markdown(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"`(.+?)`", r"\1", text)
    text = re.sub(r"【源\d+[^】]*】", "", text)
    text = re.sub(r"【待核[^】]*】", "", text)
    return text.strip()


def extract_paragraphs(md: str, sections_out=None):
    """抽出需要口播的段落（跳过标题、引文、代码块、表格等）

    sections_out：若传入 list，会填入 (板块名, 该板块首段在 out 里的下标)。
    板块名来自文案里的「## 【X】」标题行——新规则要求"板块标题播放期间不出人声"，
    装配时必须知道**每个板块真正从哪一段开始**，不能靠锚点字反推（会插进板块中间）。
    """
    out = []
    in_table = False
    in_code = False
    cur_sec = None
    for raw in md.splitlines():
        line = raw.strip()
        if line.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        if not line:
            in_table = False
            continue
        # 板块标题：## 【开篇】 ## 【词牌名来源】…（文案里**不带编号**）
        # 注意排除「待核清单」这类非口播的方括号标题。
        _s = line.lstrip("#").strip()
        if len(_s) > 3 and _s.startswith("【") and _s.endswith("】"):
            _nm = _s.strip("【】").strip()
            if not _nm.startswith(("待核", "源", "供后续", "TTS", "平仄谱")):
                cur_sec = _nm
                continue
        if line.startswith("|"):
            in_table = True
            continue
        if in_table:
            continue
        if line.startswith(SKIP_PREFIX):
            continue
        if any(r.match(line) for r in SKIP_RE):
            continue
        if line.startswith("【") and line.endswith("】"):   # 章节标题，不念
            continue
        line = clean_markdown(line)
        if len(line) < 2:
            continue
        if sections_out is not None:
            sections_out.append([cur_sec, len(out)])
        out.append(line)
    return out


def split_clauses(text: str):
    """按标点切成小句，保留标点"""
    parts, buf = [], ""
    for ch in text:
        buf += ch
        if ch in BREAK:
            parts.append(buf)
            buf = ""
    if buf:
        parts.append(buf)
    return [p for p in parts if p.strip()]


def pack(clauses):
    """把小句贪心合并成一屏一屏"""
    lines, cur = [], ""
    for c in clauses:
        if not cur:
            cur = c
            continue
        if len(cur) + len(c) <= TARGET or len(cur) < 8:
            if len(cur) + len(c) <= MAX_LEN:
                cur += c
                continue
        lines.append(cur)
        cur = c
    if cur:
        lines.append(cur)
    # 二次切分：仍超长的，在靠后的逗号/顿号处断开
    final = []
    for ln in lines:
        while len(ln) > MAX_LEN:
            cut = max(ln.rfind("，", 0, MAX_LEN), ln.rfind("、", 0, MAX_LEN),
                      ln.rfind("：", 0, MAX_LEN), ln.rfind("——", 0, MAX_LEN))
            if cut <= 0:
                break
            step = 2 if ln[cut:cut + 2] == "——" else 1
            final.append(ln[:cut + step])
            ln = ln[cut + step:]
        if ln.strip():
            final.append(ln)
    return final


def cleanup_line(ln: str) -> str:
    """字幕收拾：去掉行尾的半句标点（，、；：—），保留 。！？ 与《》引号
    范例实测的字幕是不带行尾逗号的"""
    ln = ln.strip()
    while ln and ln[-1] in "，、；：—":
        ln = ln[:-1].rstrip()
    return ln


# 收尾引号/书名号：这些字符**要留在字幕里**（观众看的是引文的收口），
# 但行尾标点的清理是按"最后一个字符"做的 —— 于是「…彩笔雕。」里的
# 「，」被清掉了，「」」却留着，而 tail 又把它当"被清掉的标点"收走 →
# 字幕显示「…彩笔雕」、tail=「」」，拼回去变成「…彩笔雕」」」多一个 ✗。
# （2026-10-12《喝火令》实测：全片 47 条字幕以收尾引号结尾，其中多条 tail 被污染。）
TAIL_KEEP = ("」", "』", "”")


def split_visible_tail(ln: str):
    """把一屏文本拆成（字幕可见文本, 被清掉的行尾标点）。

    规则：先把收尾引号**摘下来**，再按 cleanup_line 清行尾标点，
    最后把引号接回可见文本 —— 引号永远不进 tail。
    """
    s = ln.strip()
    keep = ""
    while s and s[-1] in TAIL_KEEP:
        keep = s[-1] + keep
        s = s[:-1].rstrip()
    cleaned = cleanup_line(s)
    visible = cleaned + keep
    # tail = 可见文本之后的剩余（只在顺序一致时取，避免错切）
    tail = ln.strip()[len(visible):] if ln.strip().startswith(visible) else ""
    return visible, tail


def main():
    src = sys.argv[1]
    prefix = sys.argv[2] if len(sys.argv) > 2 else os.path.splitext(src)[0] + "-字幕表"
    md = open(src, encoding="utf-8").read()

    _secs = []
    paras = extract_paragraphs(md, _secs)
    _sec_of_para = {}
    for _nm, _pi in _secs:
        if _nm:
            _sec_of_para[_pi] = _nm
    lines, t = [], 0.0
    _cur_sec = None
    _sec_first = []            # [[板块名, 该板块首句 index], ...]
    for _pi, p in enumerate(paras):
        if _pi in _sec_of_para:
            _cur_sec = _sec_of_para[_pi]
        for ln in pack(split_clauses(p)):
            # ★收尾引号必须留在字幕里、且不得进 tail（见 split_visible_tail 注释）
            cleaned, tail = split_visible_tail(ln)
            if len(cleaned) < 2:
                continue
            if _cur_sec and (not _sec_first or _sec_first[-1][0] != _cur_sec):
                _sec_first.append([_cur_sec, len(lines) + 1])
            dur = max(MIN_DUR, round(len(cleaned) / SPEED, 2))
            lines.append({"index": len(lines) + 1, "start": round(t, 2),
                          "duration": dur, "text": cleaned, "tail": tail,
                          "sec": _cur_sec})
            t += dur + GAP

    total = round(t, 2)
    data = {"source": os.path.abspath(src), "speed_cps": SPEED,
            "gap_s": GAP, "total_s": total, "count": len(lines),
            "sections": _sec_first, "lines": lines}

    with open(prefix + ".json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    # 可读版
    with open(prefix + ".md", "w", encoding="utf-8") as f:
        f.write(f"# 字幕表（共 {len(lines)} 条，估算总时长 {total / 60:.1f} 分钟）\n\n")
        f.write(f"> 语速 {SPEED} 字/秒，句间空隙 {GAP}s，单屏最短 {MIN_DUR}s\n\n")
        f.write("| # | 起 | 时长 | 字数 | 字幕 |\n| --- | --- | --- | --- | --- |\n")
        for r in lines:
            f.write(f"| {r['index']} | {r['start']:.1f}s | {r['duration']:.1f}s | "
                    f"{len(r['text'])} | {r['text']} |\n")

    lens = [len(r["text"]) for r in lines]
    print(f"段落数 {len(paras)}  字幕条数 {len(lines)}")
    print(f"估算总时长 {total:.0f}s = {total / 60:.1f} 分钟")
    print(f"单屏字数：最短 {min(lens)}  最长 {max(lens)}  平均 {sum(lens) / len(lens):.1f}")
    over = [r for r in lines if len(r["text"]) > MAX_LEN]
    print(f"超长条数（>{MAX_LEN}字）: {len(over)}")
    for r in over[:6]:
        print(f"   [{r['index']}] {len(r['text'])}字 {r['text']}")
    print(f"\n写出 {prefix}.json / {prefix}.md")
    print("\n前 12 条：")
    for r in lines[:12]:
        print(f"  {r['index']:>3} {r['start']:>6.1f}s +{r['duration']:.1f}s  {r['text']}")


if __name__ == "__main__":
    main()
