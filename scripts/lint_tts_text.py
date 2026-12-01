"""朗读体检 + 生成配音专用文本（tts_text）。

这是「怎么把它念对」的唯一真源：多音字、符号、数字读法全在这里。
字幕仍显示原文；只有送进 TTS 的文本经过这里。

用法:
  python lint_tts_text.py <字幕表.json>            # 只报告
  python lint_tts_text.py <字幕表.json> --fix      # 写出带 tts_text 的表
"""
import json
import os
import re
import sys

# ---------- 一、多音字：等长同音字替换（保持字数，不影响对齐）----------
# 教训：「叶梦得」的「得」被读成 děi。**人名、地名里的多音字必须逐条过一遍**，
# 因为它们恰恰是最容易读错、又最不能错的地方。
CORRECTIONS = {
    # —— 《水龙吟》本期 ——
    "无射": "无亦",
    "章楶": "章节",
    "曾觌": "曾迪",
    "揾": "问",
    "脍": "快",
    "鸳甃": "鸳皱",
    "菰米": "姑米",
    "嘹唳": "辽利",
    "螺髻": "螺计",
    "一句一句读": "一句一句独",  # dú，避免被误读成“句豆”
    "淲": "彪",     # biāo（诗人韩淲的名字，不是 hǔ）

    "句读": "句豆",     # dòu，不是 dú（作者抓到的实际错误）
    # —— 《浣溪沙》本期新增 ——
    "再少": "再绍",     # shào，年少（苏轼「谁道人生无再少」）
    "六铢": "六珠",     # zhū，铢（韩偓「六铢衣薄惹轻寒」）
    "蕲水": "其水",     # qí（苏轼《游蕲水清泉寺》）
    "缲车": "缫车",     # sāo，缫丝（苏轼「村南村北响缲车」）

    # —— 人名（本期新增）——
    "叶梦得": "叶梦德",   # dé，不是 děi
    "晏几道": "晏机道",   # jī，不是 jǐ
    "赵长卿": "赵常卿",   # cháng，不是 zhǎng
    "秦观": "秦关",     # guān，不是 guàn
    "算来著甚乾忙": "算来着甚干忙",   # 乾 = 干 gān，不是 qián
    "著甚": "着甚",     # zhuó
    # —— 前两期踩过的坑（保留）——
    "拚却": "盼却",   # pàn
    "银釭": "银缸",   # gāng
    "夜娖": "夜辍",   # chuò
    "胡䩮": "胡鹿",   # lù
    "郑嵎": "郑余",   # yú
    "姜夔": "姜葵",   # kuí
    "燕兵": "烟兵",   # yān
    "种树书": "众树书",  # zhòng
    "酝藉": "酝借",   # jiè
    "夹叶": "夹协",   # xié
    "通叶": "通协",   # xié
    "锦襜": "锦搀",   # chān
}

# ---------- 二、逐字读的数字串（格律句式，绝不能当数值念）----------
NUM = {"0": "零", "1": "一", "2": "二", "3": "三", "4": "四",
       "5": "五", "6": "六", "7": "七", "8": "八", "9": "九"}

# 显式指定：这些数字串必须逐字念
EXPLICIT_DIGITS = {
    "7777": "七七七七",
    "33777": "三三七七七",
    "55": "五十五",     # 字数，要当数值念
    "56": "五十六",
}

# ---------- 三、规则表 ----------
def _sentence_pattern(m):
    """7-7-7-7 / 3-3-7-7-7 → 七七七七，三三七七七（斜杠处要有停顿）"""
    parts = re.split(r"\s*[/／]\s*", m.group(0))
    return "，".join("".join(NUM.get(c, "") for c in p if c.isdigit())
                    for p in parts)




# 声调符号 -> 第几声（用于把字幕里的拼音标注转成口语）
_TONE_MAP = {}
for _i, _row in enumerate(("āēīōū",      # 1 声
                           "áéíóú",      # 2 声
                           "ǎěǐǒǔ",      # 3 声
                           "àèìòù"), 1):  # 4 声
    for _c in _row:
        _TONE_MAP[_c] = _i


def _tone_word(w):
    for ch in w:
        if ch in _TONE_MAP:
            return "第" + "一二三四"[_TONE_MAP[ch] - 1] + "声"
    return w


RULES = [
    # 句式写法：7-7-7-7 / 3-3-7-7-7 → 七七七七，三三七七七
    ("句式数字串",
     re.compile(r"\d(?:\s*[-/／]\s*\d)+"),
     "「7-7」会被读成「七减七」",
     _sentence_pattern),
    ("斜杠", re.compile(r"\s*[/／]\s*"),
     "「/」会被读成「斜杠」或「除以」", lambda m: "，"),
    ("加号", re.compile(r"(\d)\s*\+\s*(\d)"),
     "「+」会被读成「加」",
     lambda m: m.group(1) + "加" + m.group(2)),
    ("波浪号", re.compile(r"(\d)\s*[~～]\s*(\d)"),
     "「~」会被读成「波浪号」",
     lambda m: m.group(1) + "到" + m.group(2)),
    ("乘号", re.compile(r"(\d)\s*[×xX*]\s*(\d)"),
     "「×」会被读成「乘」",
     lambda m: m.group(1) + "乘" + m.group(2)),
    ("等号", re.compile(r"="), "「=」会被读成「等于」", lambda m: "等于"),
    ("尖括号", re.compile(r"[<>]"), "尖括号会被读出来", lambda m: ""),
    ("英文单词", re.compile(r"[A-Za-z]{2,}"),
     "夹英文会很别扭（曾出现「这一part」）", None),
    ("罗马数字", re.compile(r"(?<![A-Za-z])[IVX]{2,}(?![A-Za-z])"),
     "可能被逐字母读", None),
    ("四位以上数字", re.compile(r"\d{4,}"),
     "可能被逐位读，也可能读成几千几百——需确认念法", None),
    ("括注残留", re.compile(r"[【】]"), "标记不应进入配音文本", lambda m: ""),
    ("重复标点", re.compile(r"[，。！？]{2,}"), "会造成异常停顿", None),
    ("整行无标点且过长", re.compile(r"^[\u4e00-\u9fff\d]{16,}$"),
     "整行没有任何标点，TTS 只能自己瞎断句", None),
    # 拼音标注不能进配音文本（字幕可以显示，配音要读成"第X声"）
    ("拼音标注", re.compile(r"[a-zA-Z\u00fc]+[\u0100-\u01ff]"),
     "拼音会被 TTS 拼读或跳过；字幕可留，配音须转成「第X声」",
     lambda m: _tone_word(m.group(0))),
]


def speak(line, report=None):
    """把一条字幕转成配音文本。report 用于收集命中的风险。"""
    t = line.get("text", "")
    for bad, good in CORRECTIONS.items():
        t = t.replace(bad, good)
    for name, rx, _desc, fn in RULES:
        if name == "四位以上数字":
            # 显式表优先
            def _sub(m):
                return EXPLICIT_DIGITS.get(m.group(0), m.group(0))
            t = rx.sub(_sub, t)
            continue
        if fn is None:
            continue
        t = rx.sub(fn, t)
    # 再跑一遍显式数字（如 7777 单独出现）——必须带数字边界，
    # 否则 "55"→"五十五" 会把 "1552" 误改成 "1五十五2"
    for k, v in EXPLICIT_DIGITS.items():
        if re.fullmatch(r"\d+", k):
            t = re.sub(r"(?<!\d)" + k + r"(?!\d)", v, t)
    t = re.sub(r"\s+", " ", t).strip()
    # 补回行尾标点（字幕显示不带，配音要带）
    tail = line.get("tail") or ""
    if t and not t.endswith(tuple("。！？，、：；")):
        t += tail
    return t



# ---------- 四、字数核对：说「N 个字」必须与引文实际字数一致 ----------
CN_NUM = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6,
          "七": 7, "八": 8, "九": 9, "十": 10, "十一": 11, "十二": 12,
          "十三": 13, "十四": 14, "十五": 15, "十六": 16, "十七": 17,
          "十八": 18, "十九": 19, "二十": 20}
_QUOTES = "\"\u300c\u300e"
COUNT_RE = re.compile(
    r"([\u4e00\u4e8c\u4e24\u4e09\u56db\u4e94\u516d\u4e03\u516b"
    r"\u4e5d\u5341]{1,3})\s*\u4e2a\u5b57[\u2014\u2014:\uff1a\s]*"
    r"[" + _QUOTES + r"]([^\"\u300d\u300f]{2,20})[\"\u300d\u300f]")


def check_counts(text):
    """返回 [(声称, 实际, 引文)]。曾把「行不得也哥哥」(6 字) 说成四个字。"""
    bad = []
    for m in COUNT_RE.finditer(text):
        claim = CN_NUM.get(m.group(1))
        quote = m.group(2).strip()
        actual = len(re.sub(r"[^\u4e00-\u9fff]", "", quote))
        if claim and actual and claim != actual:
            bad.append((m.group(1), actual, quote))
    return bad


def audit(lines):
    hits = {}
    for r in lines:
        raw = r["text"] + (r.get("tail") or "")
        for name, rx, desc, fn in RULES:
            for m in rx.finditer(raw):
                hits.setdefault(name, []).append((r["index"], m.group(0), raw[:40]))
    return hits


def main():
    path = sys.argv[1]
    do_fix = "--fix" in sys.argv
    out = (sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else None)
    data = json.load(open(path, encoding="utf-8"))
    lines = data["lines"]

    hits = audit(lines)
    cnt_bad = []
    for _r in lines:
        for _c, _a, _q in check_counts(_r.get("text", "")):
            cnt_bad.append((_r["index"], _c, _a, _q))
    total = sum(len(v) for v in hits.values())
    manual = [n for n, _r, _d, f in RULES if f is None and n in hits]
    print(f"扫描 {len(lines)} 条，命中 {total} 处；无法自动修需人工看的类别："
          f"{manual if manual else '无'}\n")
    for name, _rx, desc, fn in RULES:
        v = hits.get(name) or []
        if not v:
            continue
        print(f"  [{name}] {len(v)} 处（{'自动' if fn else '需人工'}）—— {desc}")
        for idx, frag, ctx in v[:4]:
            print(f"      [{idx:3}] 「{frag}」  在：{ctx}")
        if len(v) > 4:
            print(f"      …另有 {len(v) - 4} 处")

    if cnt_bad:
        print(f"\n  [字数核对] {len(cnt_bad)} 处「N 个字」与引文不符（必须改）")
        for _i, _c, _a, _q in cnt_bad:
            print(f"      [{_i:3}] 说是「{_c}个字」，实际 {_a} 字：「{_q}」")

    if not do_fix:
        print("\n（只报告。加 --fix 写出 tts_text）")
        return

    n_changed = 0
    for r in lines:
        t = speak(r)
        if t != r["text"] + (r.get("tail") or ""):
            n_changed += 1
        r["tts_text"] = t
    dst = out or os.path.splitext(path)[0] + "-配音文本.json"
    json.dump(data, open(dst, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"\n已写出 tts_text（{n_changed} 条与原文不同）：{dst}")
    print("抽查：")
    for r in lines:
        if r["index"] in (68, 112, 113):
            print(f"   [{r['index']}] 显示「{r['text']}」 → 念「{r['tts_text']}」")


if __name__ == "__main__":
    main()
