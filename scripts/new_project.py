"""new_project.py —— 一条命令建出「能直接开工」的新一期工程

用法:
    python new_project.py 菩萨蛮                 # 建 C:\\cipai\\workspace\\菩萨蛮\\
    python new_project.py 菩萨蛮 --root <工作区根>
    python new_project.py 菩萨蛮 --force          # 目标已存在时强行重来（会先备份）

为什么需要它：
    「扔一个词牌名就自动产出一期」的第一步一直是手工：拷脚本、改词牌名、改路径、
    写指纹、防重复 SECTIONS、防跨期覆盖 —— 而**今晚几乎所有事故都出在这一步** ✗
      ① 只替换词牌名 → 锚点全是上一期的（白跑一轮）
      ② 脚本覆盖 → 23 个锚点失配、只剩 4 张卡
      ③ 草稿根写在 D 盘 → 找不到草稿
      ④ 重名常量静默覆盖 → 例词变成别期的（ast.parse 查不出 ✗）
    本脚本把 ①②③ 变成自动，并把 ④ 的检查跑出来。

设计要点：
    · 复用 sync_tools.py 的分类（CONTENT/MERGE/TOOL），不重造 ✗
    · 带内容的脚本 `build_cipai_v2.py`：**只拷骨架 + 写本期 PROJECT 指纹 + 改正 SUBTITLE_JSON** ✗
      **但内容块仍是上一期的** ✗ → 事实卡里自动标出行号范围，提醒必须整块重写
    · 幂等：目标已存在 → 拒绝，要 --force
    · 建完**自动跑三道检查**并打印结论（check_paths / check_content_block / check_project_fingerprint）
    · 零删除：任何覆盖都先 .bak
"""
import argparse
import ast
import os
import re
import shutil
import subprocess
import sys
import datetime

HERE = os.path.dirname(os.path.abspath(__file__))

# ── 技能目录定位（本脚本可能被拷进某个项目的 tools\，所以要能自己找回来）──
def find_skill():
    cands = []
    if os.environ.get("CIPAI_SKILL"):
        cands.append(os.environ["CIPAI_SKILL"])
    cands.append(os.path.dirname(HERE))                      # 从技能 scripts\ 跑
    cands.append(os.path.dirname(os.path.dirname(HERE)))      # 从 <项目>\tools\ 跑
    cands.append(r"C:\cipai\skill")
    for c in cands:
        if c and os.path.isfile(os.path.join(c, "SKILL.md")):
            return c
    sys.exit("找不到技能目录（含 SKILL.md）。可用环境变量 CIPAI_SKILL 指定。")

SKILL = find_skill()
SKILL_SCRIPTS = os.path.join(SKILL, "scripts")
SKILL_ASSETS = os.path.join(SKILL, "assets")
WORKSPACE = os.environ.get("CIPAI_WORKSPACE") or r"C:\cipai\workspace"

# ── 复用 sync_tools 的分类（不重造 ✗）──
sys.path.insert(0, SKILL_SCRIPTS)
try:
    import sync_tools as ST
    CONTENT, MERGE, TOOL = ST.CONTENT, ST.MERGE, ST.TOOL
except Exception:
    CONTENT = {"build_cipai_v2.py", "add_music.py"}
    MERGE = {"lint_tts_text.py", "gen_narration.py", "add_intro.py", "assemble_narration.py"}
    TOOL = set()

# 需要拷进来的全部脚本；以实际存在于技能 scripts\ 的为准
WANT = [
    "build_cipai_v2.py", "add_intro.py", "add_music.py", "verify_draft.py",
    "inject_audio.py", "assemble_narration.py", "script_to_subtitles.py",
    "lint_tts_text.py", "gen_narration.py", "align_funasr.py", "align_subtitles.py",
    "align_subtitles_para.py", "check_anchor_timing.py", "check_vip_resources.py",
    "check_project_fingerprint.py", "check_content_block.py", "check_paths.py",
    "render_contact.py", "mock_layout.py", "finalize_bg.py",
    "find_fluent_ref.py", "measure_prosody.py", "prep_backgrounds.py", "comfy_gen.py",
]

DIRS = ["tools", "voice_ref", "bg/final", "bg/provided", "narration", "review", "_archive"]

BAD = re.compile(r"C:\\cipai\\old-drafts")       # 那次被删掉的盘 ✗


def log(s=""):
    print(s, flush=True)


def newest_episode(root_ws, exclude):
    """找最近改动的已建期（用于"技能里缺的脚本"兜底，以及参考音/曲库取材）。"""
    best, best_t = None, -1
    for ep in os.listdir(root_ws):
        p = os.path.join(root_ws, ep)
        if ep == exclude or ep.startswith("_") or not os.path.isdir(p):
            continue
        if not os.path.isdir(os.path.join(p, "tools")):
            continue
        t = os.path.getmtime(p)
        if t > best_t:
            best, best_t = p, t
    return best


def ensure_registered(proj, root_ws):
    """把新期登记进两个检查器的名单 —— 否则新期一开工就被自己的检查器挡住 ✗
    （这正是"第一步还是手工"的一部分：check_content_block 会报"推导出 X 但不在 PROJECTS"）
    改前先备份、先 ast.parse 再写盘 ✓
    """
    done = []
    cb = os.path.join(SKILL_SCRIPTS, "check_content_block.py")
    if os.path.isfile(cb):
        s = open(cb, encoding="utf-8").read()
        if '"%s"' % proj not in s.split("PROJECTS")[1][:400]:
            s2 = re.sub(r'(?m)^(PROJECTS\s*=\s*\[)([^\]]*)\]',
                        lambda m: m.group(1) + m.group(2).rstrip() +
                        (', ' if m.group(2).strip() else '') + '"%s"]' % proj, s, count=1)
            if s2 != s:
                ast.parse(s2)
                open(cb + ".bak-before-register", "w", encoding="utf-8").write(s)
                open(cb, "w", encoding="utf-8").write(s2)
                done.append("check_content_block.py → PROJECTS += %s" % proj)
    fp = os.path.join(SKILL_SCRIPTS, "check_project_fingerprint.py")
    if os.path.isfile(fp):
        s = open(fp, encoding="utf-8").read()
        if '"%s"' % proj not in s:
            s2 = re.sub(r'(?m)^(FINGERPRINT\s*=\s*\{)',
                        lambda m: m.group(1) + '\n    "%s": [],   # TODO 有字幕表后按实测补指纹词'
                        % proj, s, count=1)
            if s2 != s:
                ast.parse(s2)
                open(fp + ".bak-before-register", "w", encoding="utf-8").write(s)
                open(fp, "w", encoding="utf-8").write(s2)
                done.append("check_project_fingerprint.py → FINGERPRINT += %s（指纹词待补 ✓）" % proj)
    return done


def copy_scripts(root, proj, fallback_dir=None):
    """拷脚本。带内容的只拷骨架，并把 PROJECT 指纹写成本期名。
    技能里缺的脚本 → 从 fallback_dir（最近改动的已建期）兜底 ✓
    """
    d = os.path.join(root, "tools")
    copied, skipped = [], []
    for name in WANT:
        sp = os.path.join(SKILL_SCRIPTS, name)
        from_fallback = False
        if not os.path.isfile(sp) and fallback_dir:
            alt = os.path.join(fallback_dir, "tools", name)
            if os.path.isfile(alt):
                sp, from_fallback = alt, True
        if not os.path.isfile(sp):
            skipped.append((name, "技能里没有、已建期也没有"))
            continue
        dp = os.path.join(d, name)
        shutil.copy2(sp, dp)
        if from_fallback:
            skipped.append((name, "★技能里缺，已从 %s 兜底拷入（建议补进技能 ✗）"
                            % os.path.basename(fallback_dir)))
        copied.append((name, "CONTENT" if name in CONTENT else
                       "MERGE" if name in MERGE else "TOOL"))
    # 带内容的关键脚本：写指纹 + 改正本项目字幕表名
    bp = os.path.join(d, "build_cipai_v2.py")
    if os.path.isfile(bp):
        s = open(bp, encoding="utf-8").read()
        s2 = re.sub(r'(?m)^PROJECT\s*=\s*".*?"',
                    'PROJECT = "%s"' % proj, s, count=1)
        s2 = re.sub(r'(?m)^(SUBTITLE_JSON\s*=\s*os\.path\.join\(\s*ROOT,\s*)".*?"',
                    r'\1"%s-字幕表.json"' % proj, s2, count=1)
        ast.parse(s2)                       # ★先过语法再写盘
        open(bp, "w", encoding="utf-8").write(s2)
    return copied, skipped


def content_block_map(path):
    """从 build 脚本里抽出内容块的行号范围，并查重复定义（重名静默覆盖 ✗）。"""
    s = open(path, encoding="utf-8").read()
    lines = s.splitlines()
    keys = ["PROJECT", "SECTIONS", "SLOT_Y", "COL", "CARD_STYLES", "PUZI",
            "PU_HIGHLIGHTS", "CARD_GROUPS"]
    found = {}
    dup = {}
    for i, l in enumerate(lines, 1):
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*[:=]", l)
        if not m:
            continue
        n = m.group(1)
        if n in keys:
            found.setdefault(n, []).append(i)
        if n.isupper() and len(n) > 2:
            dup.setdefault(n, []).append(i)
    dup = {k: v for k, v in dup.items() if len(v) > 1}
    return found, dup, len(lines)


def write_factcard(root, proj, blockmap, dup, copied, checks):
    tpl = os.path.join(SKILL_ASSETS, "事实卡-模板.md")
    body = open(tpl, encoding="utf-8").read() if os.path.isfile(tpl) else "# %s 事实卡\n" % proj
    body = body.replace("<词牌>", proj).replace("<根>", root)

    rows = []
    for k in ("PROJECT", "SECTIONS", "SLOT_Y", "COL", "CARD_STYLES", "PUZI",
              "PU_HIGHLIGHTS", "CARD_GROUPS"):
        v = blockmap.get(k)
        rows.append("| `%s` | %s | |" % (k, ("L" + "、L".join(map(str, v))) if v else "**未找到 ✗**"))
    dupnote = ("\n".join("- ✗ **`%s` 被定义了 %d 次**（行 %s）—— 取值不同的那对是"
                         "「重名静默覆盖」事故 ✗，`ast.parse` 查不出 ✗，**必须先清理**"
                         % (k, len(v), "、".join(map(str, v))) for k, v in dup.items())
               or "- ✓ 无同名顶层常量重复定义")

    todo = """
## ★开工前必须做的事（本脚本只能建骨架，内容要你来 ✗）

- [ ] **整块重写 `tools\\build_cipai_v2.py` 的内容块** ✗✗
      —— 骨架是从技能拷来的，**里面仍是上一期的内容** ✗（`PROJECT` 指纹已写成「%s」✓，
      所以跑 `check_project_fingerprint.py` 会报失配 —— **这是设计，不是 bug** ✓）
      —— 对照上面「内容块准确行号」逐块替换：SECTIONS / SLOT_Y / COL /
         PUZI（上卡＝平仄谱）/ 例词（下卡＝整首词）/ 译文 / CARD_GROUPS
      —— ★**第一个动作是先删掉上一期的例词/别名常量** ✗（重名会静默覆盖 ✗）
      —— 改完必须跑 `python tools\\check_content_block.py`（它专抓静默覆盖 ✓）
- [ ] ① 文献考据 → `%s-文献包.md`（每条标【源N】；核不到就不写 ✗）
- [ ] ② 九模块口播文案 → `%s-口播文案-v1.md`
- [ ] ③ 字幕表 → ③.5 朗读体检（`lint_tts_text.py --fix`）
- [ ] ④ 配音（IndexTTS 的 venv python；IDX_DIFFUSION_STEPS=15；参考音已就位 ✓）
- [ ] ⑤ 装配 → ⑤b 对齐（`align_funasr.py`）→ ⑤c 成表（`align_subtitles*.py`）
- [ ] ⑥ **建稿（★必须喂「对齐表」，不是原始表 ✗）** → ⑦注入 → ⑧片头 → ⑨配乐 → ⑩全部关口
      —— 详见 `SKILL.md` 的逐道工序一节，与 `references\\工序与规格详解.md`（按需加载 ✓）
""" % (proj, proj, proj)

    checks_txt = "\n".join("| `%s` | 退出码 %s | %s |" % (k, v[0], v[1])
                           for k, v in checks.items()) or "| — | — | 未跑 |"

    card = body + """

---

# 本文件由 `new_project.py` 自动生成于 %s
（骨架来自技能模板；**下面的行号与检查结果是实测的** ✓）

## ★内容块准确行号（写卡片内容用，**不必打开整份脚本**）

| 变量 | 行号 | 内容 |
| --- | --- | --- |
%s

**重名常量检查**：
%s

## ★建工程时的三道检查（实测输出）

| 检查 | 结果 | 说明 |
| --- | --- | --- |
%s

%s
""" % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "\n".join(rows), dupnote,
       checks_txt, todo)
    open(os.path.join(root, "%s-事实卡.md" % proj), "w", encoding="utf-8").write(card)


def run_check(root, proj, name):
    p = os.path.join(root, "tools", name)
    if not os.path.isfile(p):
        return ("-", "脚本不存在")
    py = os.environ.get("CIPAI_PY") or sys.executable
    try:
        r = subprocess.run([py, "-X", "utf8", p], cwd=root, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=180)
        out = (r.stdout or "") + (r.stderr or "")
        key = [l.strip() for l in out.splitlines()
               if re.search(r"结论|路径卫生|本次校验|OK|FAIL|warn|不通过|指纹", l)]
        return (str(r.returncode), " ｜ ".join(key[:4]) or out.strip()[:120] or "(无输出)")
    except Exception as e:
        return ("-", "跑失败: %s" % e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("proj", help="词牌名，如 菩萨蛮")
    ap.add_argument("--root", default=WORKSPACE, help="工作区根")
    ap.add_argument("--force", action="store_true", help="目标已存在时强行重来")
    a = ap.parse_args()
    proj, root_ws = a.proj, a.root
    root = os.path.join(root_ws, proj)

    if os.path.isdir(root) and not a.force:
        sys.exit("✗ 目标已存在：%s\n"
                 "  幂等护栏：拒绝运行（照 add_intro.py 的做法 ✓）。\n"
                 "  要继续请显式加 --force（会先把整个目录备份到 _archive\\）" % root)
    if os.path.isdir(root) and a.force:
        bak = os.path.join(root_ws, "_archive", "%s-覆盖前-%s" %
                           (proj, datetime.datetime.now().strftime("%Y%m%d_%H%M%S")))
        os.makedirs(os.path.dirname(bak), exist_ok=True)
        shutil.copytree(root, bak)          # 只备份，不删除 ✓
        log("已备份旧目录 → %s" % bak)

    log("=" * 64)
    log("建新一期：%s" % proj)
    log("  技能   : %s" % SKILL)
    log("  工作区 : %s" % root_ws)
    log("  目标   : %s" % root)
    log("=" * 64)

    for d in DIRS:
        os.makedirs(os.path.join(root, d), exist_ok=True)
    log("✓ 目录建好：%s" % "、".join(DIRS))

    # ★先登记（否则新期一开工就被自己的检查器挡住 ✗），再拷脚本 → 拷到的就是已登记版 ✓
    reg = ensure_registered(proj, root_ws)
    if reg:
        for r in reg:
            log("✓ 已自动登记：%s" % r)
    else:
        log("✓ 检查器名单里已有本期（或无需登记）")

    fb = newest_episode(root_ws, proj)
    if fb:
        log("· 兜底源（技能里缺的脚本从它取）：%s" % os.path.basename(fb))
    copied, skipped = copy_scripts(root, proj, fallback_dir=fb)
    log("✓ 拷入脚本 %d 个（CONTENT %d / MERGE %d / TOOL %d）"
        % (len(copied), sum(1 for _, c in copied if c == "CONTENT"),
           sum(1 for _, c in copied if c == "MERGE"),
           sum(1 for _, c in copied if c == "TOOL")))
    for n, why in skipped:
        log("  · %s（%s）" % (n, why))

    # 参考音色 + 曲库 + 背景取材（从已建期里取最新的 ✓ 别自己造 ✗）
    picks = {}
    for name, rel in (("ref_fluent.wav", "voice_ref"), ("music_pool.json", "")):
        best = None
        for ep in sorted(os.listdir(root_ws)):
            if ep == proj or ep.startswith("_"):
                continue
            cand = os.path.join(root_ws, ep, rel, name) if rel else os.path.join(root_ws, ep, name)
            if os.path.isfile(cand):
                best = cand
        if best:
            dst = os.path.join(root, rel, name) if rel else os.path.join(root, name)
            shutil.copy2(best, dst)
            picks[name] = os.path.relpath(best, root_ws)
            log("✓ %s ← %s" % (name, picks[name]))
        else:
            log("✗ 没找到可复制的 %s（请手工放一份）" % name)
    for extra in ("bg_input.json", "bg_prompts.json"):
        sp = os.path.join(SKILL_ASSETS, extra)
        if os.path.isfile(sp):
            shutil.copy2(sp, os.path.join(root, "bg", extra))
    log("✓ bg 取材模板已放好（bg_input.json / bg_prompts.json）")

    # 内容块行号 + 重名检查
    bp = os.path.join(root, "tools", "build_cipai_v2.py")
    blockmap, dup, nlines = content_block_map(bp)
    log("✓ build_cipai_v2.py %d 行；内容块行号已抽出（写进事实卡 ✓）" % nlines)
    m = re.search(r'(?m)^PROJECT\s*=\s*"(.*?)"', open(bp, encoding="utf-8").read())
    log("✓ PROJECT 指纹 = %r" % (m.group(1) if m else None))
    if dup:
        log("⚠ 发现同名顶层常量重复定义（重名静默覆盖事故 ✗）：%s" % ", ".join(dup))
        log("  → 必须清掉上一期的残留常量，见事实卡 ✓")
    else:
        log("✓ 无同名顶层常量重复定义")

    # 收尾：把建期记录写进事实卡（先落盘 ✓，断电也不丢）
    checks = {}
    for name, label in (("check_paths.py", "路径卫生（不许有 D 盘草稿路径 ✗）"),
                        ("check_content_block.py", "内容块（自己认自己的项目 ✓）"),
                        ("check_project_fingerprint.py", "项目指纹（新期未登记→只警告 ✓）")):
        checks[label] = run_check(root, proj, name)
    write_factcard(root, proj, blockmap, dup, copied, checks)
    log("✓ 事实卡已写：%s-事实卡.md" % proj)

    log("-" * 64)
    log("三道检查：")
    for k, (code, detail) in checks.items():
        log("  [%s] %s → %s" % (code, k, detail))
    log("-" * 64)
    log("下一步（详见 SKILL.md 与 事实卡 里的 TODO）：")
    log("  1) ★整块重写 tools\\build_cipai_v2.py 的内容块（先删上一期残留常量 ✗）")
    log("  2) 跑 python tools\\check_content_block.py 验证无静默覆盖 ✓")
    log("  3) ① 文献考据 → ② 九模块文案 → ③ 字幕表 → ③.5 体检 → ④ 配音")
    log("  4) ⑤ 装配 → ⑤b/c 对齐 → ⑥ 建稿（★喂【对齐表】✗）→ ⑦⑧⑨ → ⑩ 全部关口")
    log("=" * 64)


if __name__ == "__main__":
    main()
