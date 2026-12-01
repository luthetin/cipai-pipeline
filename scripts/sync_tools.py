"""sync_tools.py —— 跨期同步工具脚本（防止覆盖带内容的脚本）

用法:
    python sync_tools.py --from 浣溪沙 --to 水龙吟            # 只同步纯工具
    python sync_tools.py --from 浣溪沙 --to 水龙吟 --list      # 先看分类
    python sync_tools.py --from 浣溪沙 --to 水龙吟 --force CONTENT   # 强行覆盖(危险)

为什么需要它：
    `build_cipai_v2.py` 里装着【该期专属内容】（卡片锚点/词谱/例词/译文），
    跨期直接覆盖会造成灾难。已发生两次：
      ① 只替换词牌名 → 锚点全是上一期的（24 个失配）
      ② 脚本同步覆盖 → 23 个锚点失配、只剩 4 张卡
    带内容的脚本现在有 PROJECT 指纹断言会拦；本脚本是第二道防线。
"""
import argparse
import filecmp
import os
import shutil
import sys

# 已知的期名（用于内容探测；新一期请追加）
_ALL_EPISODES = ["浣溪沙", "水龙吟", "满庭芳", "鹧鸪天"]

# ── 分类（按文件名）─────────────────────────────────────────────
# CONTENT: 含该期专属内容，**禁止覆盖**（这些文件里有 PROJECT 指纹断言）
CONTENT = {
    "build_cipai_v2.py",     # 卡片锚点/词谱/例词/译文 —— 两次事故的主角
    "add_music.py",          # 含 _作者表（配乐作者名单）
}
# MERGE: 两侧都要保留的内容，**不能整体覆盖**，需要人工合并（脚本只警告）
MERGE = {
    "lint_tts_text.py",      # CORRECTIONS 多音字表 —— 各期累积，覆盖会丢
    "gen_narration.py",      # 含该期的段落切分逻辑与路径
    "add_intro.py",          # 含 INTRO_JSON —— 指向本项目的片头模板 ✗ 不可覆盖
    "assemble_narration.py", # 含本项目字幕表/输出名 ✗
}
# TOOL: 纯工具，可安全同步
TOOL = {
    "align_funasr.py", "align_subtitles.py", "compare_timing.py",
    "check_vip_resources.py", "verify_draft.py", "script_to_subtitles.py",
    "assemble_narration.py", "inject_audio.py", "add_intro.py",
    "finalize_bg.py", "mock_layout.py", "render_contact.py",
    "cleanup_drafts.py",
    "font_test.py", "migrate_narration.py", "ref_rhythm.py",
    "find_fluent_ref.py", "prep_backgrounds.py", "build_gallery.py",
    "gen_set.py", "comfy_gen.py", "sync_tools.py",
}



def looks_episode_specific(path, other_names):
    """内容探测：文件里出现【另一个期】的名字 → 说明它带有该期专属内容，不可覆盖。"""
    try:
        s = open(path, encoding="utf-8", errors="ignore").read()
    except OSError:
        return False
    return any(n and n in s for n in other_names)


def classify(name):
    if name in CONTENT:
        return "CONTENT"
    if name in MERGE:
        return "MERGE"
    if name in TOOL:
        return "TOOL"
    return "UNKNOWN"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="src", required=True, help="源项目（词牌名）")
    ap.add_argument("--to", dest="dst", required=True, help="目标项目（词牌名）")
    ap.add_argument("--root", default=None, help="项目根（默认脚本的上一级目录）")
    ap.add_argument("--list", action="store_true", help="只列出分类，不复制")
    ap.add_argument("--force", default=None, metavar="CLASS",
                    help="强行覆盖指定类别（CONTENT / MERGE），需显式指定")
    a = ap.parse_args()

    here = os.path.dirname(os.path.abspath(__file__))          # <项目>/tools
    # 工作区根 = tools 的上一级(项目) 的上一级；也兼容脚本放在技能目录里的情况
    cand = os.path.dirname(os.path.dirname(here))
    if a.root:
        root = a.root
    elif os.path.isdir(os.path.join(cand, a.src, "tools")):
        root = cand
    else:
        root = os.path.dirname(here)                            # 兜底：<项目> 本身当根
    if not os.path.isdir(os.path.join(root, a.src, "tools")):
        sys.exit(f"找不到源项目 tools/：{os.path.join(root, a.src, 'tools')}\n"
                 f"（工作区根推导为 {root}，可用 --root 显式指定）")
    s_dir = os.path.join(root, a.src, "tools")
    d_dir = os.path.join(root, a.dst, "tools")
    for d in (s_dir, d_dir):
        if not os.path.isdir(d):
            sys.exit(f"目录不存在: {d}")

    copies = skipped = warns = 0
    print(f"同步 {a.src} → {a.dst}   (--force={a.force})")
    print("-" * 68)
    for name in sorted(os.listdir(s_dir)):
        if not name.endswith(".py"):
            continue
        cls = classify(name)
        sp, dp = os.path.join(s_dir, name), os.path.join(d_dir, name)

        # 内容探测：源文件里若出现【目标期的名字之外】的期名，也按带内容处理
        if cls == "TOOL" and looks_episode_specific(sp, [a.src, a.dst]) is False \
                and looks_episode_specific(sp, [x for x in _ALL_EPISODES if x]) is False:
            pass  # 不含任何期名 → 真·纯工具
        elif cls == "TOOL" and looks_episode_specific(sp, [a.src]):
            print(f"  [跳过·含期名] {name}   ← 文件里写着「{a.src}」，属带内容，不可覆盖")
            skipped += 1
            continue

        if cls == "CONTENT" and a.force != "CONTENT":
            print(f"  [跳过·带内容] {name}   ← 跨期不可覆盖（有 PROJECT 指纹）")
            skipped += 1
            continue
        if cls == "MERGE" and a.force != "MERGE":
            if os.path.exists(dp) and not filecmp.cmp(sp, dp, shallow=False):
                print(f"  [警告·需合并] {name}   ← 两侧不同，请人工合并，未覆盖")
                warns += 1
                continue
            print(f"  [跳过·需合并] {name}")
            skipped += 1
            continue
        if cls == "UNKNOWN" and a.force is None:
            print(f"  [跳过·未分类] {name}   ← 若要同步请先加入 TOOL 或显式 --force")
            skipped += 1
            continue

        if os.path.exists(dp) and filecmp.cmp(sp, dp, shallow=False):
            print(f"  [相同] {name}")
            continue
        if os.path.exists(dp):
            shutil.copy2(dp, dp + ".bak-before-sync")     # 只备份，不删除
        shutil.copy2(sp, dp)
        print(f"  [已同步] {name}")
        copies += 1

        if cls == "CONTENT":
            print(f"        ⚠ 你强行覆盖了带内容的脚本：记得把 PROJECT 改成「{a.dst}」，"
                  f"否则断言会拦（这是设计）")

    print("-" * 68)
    print(f"同步 {copies} 个 / 跳过 {skipped} 个 / 警告 {warns} 个")
    if skipped:
        print("提示：带内容的脚本必须各自维护，不能互相覆盖 —— 这是两次事故换来的规则。")


if __name__ == "__main__":
    main()
