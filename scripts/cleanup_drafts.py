"""清理我为本项目创建的测试草稿。

安全策略：
  * 删除名单写死（不用通配符），绝不匹配作者的正式草稿
  * 不硬删：移动到工作区的 trash_drafts/，可随时还原
  * 同步从剪映索引 root_meta_info.json 里摘掉对应条目（先备份）
  * 被占用的草稿跳过并报告，不强行处理

用法:
  python cleanup_drafts.py            # 演练，只列清单
  python cleanup_drafts.py --apply    # 执行
"""
import json
import os
import shutil
import sys
import time

DRAFTS = os.environ.get("JY_DRAFTS") or r"C:\cipai\drafts"
TRASH = r"C:\cipai\workspace\trash_drafts"
INDEX = os.path.expandvars(
    r"%LOCALAPPDATA%\JianyingPro\User Data\Projects\com.lveditor.draft"
    r"\root_meta_info.json")

KEEP = {"鹧鸪天成片v2", "鹧鸪天成片v2含片头"}

# 我为本项目创建的草稿（写死名单）
MINE = [
    "鹧鸪天·花中杰士（自动生成）",
    "鹧鸪天·花中杰士 v2",
    "鹧鸪天·花中杰士 v3",
    "鹧鸪天·花中杰士 v4",
    "鹧鸪天·花中杰士 v5",
    "鹧鸪天·花中杰士 v6（含片头）",
    "鹧鸪天·花中杰士 v7",
    "鹧鸪天·花中杰士 v8（含片头）",
    "鹧鸪天·版式v2",
    "鹧鸪天·版式v2（含片头）",
    "鹧鸪天·版式v3",
    "鹧鸪天·版式v3（含片头）",
    "鹧鸪天成片v1",
    "鹧鸪天成片v1含片头",
    "DSH字体测试",
    "DSH高亮标定",
    "DSH-Lib测试",
]


def main():
    apply = "--apply" in sys.argv
    targets = [n for n in MINE if n not in KEEP]
    print(f"{'执行' if apply else '演练'}：计划处理 {len(targets)} 份草稿")
    print(f"保留：{sorted(KEEP)}")
    print()

    os.makedirs(TRASH, exist_ok=True)
    moved, skipped, missing = [], [], []

    for name in targets:
        src = os.path.join(DRAFTS, name)
        if not os.path.isdir(src):
            missing.append(name)
            continue
        # 确认是我的产物：必须在写死名单里 + 含 draft_meta_info.json
        # （剪映接管后会补出 .backup/Resources 等目录，属正常，不阻拦）
        if not os.path.exists(os.path.join(src, "draft_meta_info.json")):
            skipped.append((name, "缺少 draft_meta_info.json，不像是草稿目录"))
            continue
        if os.path.exists(os.path.join(src, ".locked")):
            skipped.append((name, "被剪映占用（.locked 存在），请先退出剪映"))
            continue
        files = sorted(os.listdir(src))
        size = sum(os.path.getsize(os.path.join(src, f)) for f in files
                   if os.path.isfile(os.path.join(src, f)))
        if apply:
            dst = os.path.join(TRASH, name)
            try:
                if os.path.exists(dst):
                    dst = dst + f"_{int(time.time())}"
                shutil.move(src, dst)
                moved.append(name)
                print(f"  移动 ✓ {name}  ({size // 1024} KB)")
            except Exception as e:
                skipped.append((name, f"{type(e).__name__}: {e}"))
                print(f"  跳过 ✗ {name}  ({type(e).__name__})")
        else:
            print(f"  将移动 {name}  ({size // 1024} KB)")
            moved.append(name)

    print()
    if missing:
        print(f"不存在（可能已清理）：{missing}")
    if skipped:
        print("跳过：")
        for n, why in skipped:
            print(f"  - {n}: {why}")

    if not apply:
        print("\n（演练完成，未改动任何文件。加 --apply 执行）")
        return

    # 同步剪映索引
    if os.path.exists(INDEX):
        shutil.copy2(INDEX, INDEX + f".dsh-bak-{int(time.time())}")
        d = json.loads(open(INDEX, encoding="utf-8").read())
        before = len(d.get("all_draft_store", []))
        d["all_draft_store"] = [it for it in d.get("all_draft_store", [])
                                if it.get("draft_name") not in set(moved)]
        after = len(d["all_draft_store"])
        json.dump(d, open(INDEX, "w", encoding="utf-8"), ensure_ascii=False,
                  separators=(",", ":"))
        print(f"\n剪映索引：{before} -> {after} 条（已备份）")
    print(f"\n移入回收目录：{TRASH}")
    print(f"共 {len(moved)} 份。需要还原随时说。")


if __name__ == "__main__":
    main()
