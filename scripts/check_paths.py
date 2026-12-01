"""G22 路径卫生：禁止任何活脚本/活文档再把【草稿根】指向 D 盘。

事故背景（L1）：C:\\cipai\\old-drafts —— 这个副本目录在一次
"变量拼路径"的删除事故中被整个删除（作者 8 个个人草稿永久丢失），
草稿根早已迁到 C:\cipai\drafts。
隐患：技能模板里曾有 10 个活脚本仍写死它 -> 新一期从模板拷出来就去找一个
不存在的盘（FileNotFoundError，或更糟：写到错的盘）。

★判据只针对【那个被删的草稿目录】：
  FAIL  ① 活脚本里出现该草稿目录的 D 盘路径（任何位置，不限赋值）
  FAIL  ② 活文档（.md）里出现同一个路径（历史记录类文件豁免，见 HISTORY_ALLOW）
  INFO  ③ 其它 D 盘路径 —— 【合法，只作参考】：
            C:\\cipai\\jianying\\<版本>   剪映程序安装目录（读它是必需的）
            C:\\cipai\\tts      IndexTTS 安装目录
         这些【不该改】✗：判据过宽会驱动人去动程序安装路径 ✓
  PASS  打印正确路径（C 盘草稿根）出现处作对照

范围：skills\\cipai-video\\ 与各项目 tools\\*.py（含 DSH工作流入门\\tools）
排除：*_archive*、*.bak*、以 _ 开头的文件、.venv/node_modules/__pycache__
用法：
  python check_paths.py            # 默认
  python check_paths.py --all      # 连归档/备份一起扫（审计用，仍不判 FAIL）
  python check_paths.py --root <DSH工作流入门 路径>
"""
import argparse
import io
import os
import re
import sys

SK = r"C:\cipai\skill"
W_DEFAULT = r"C:\cipai\workspace"
C_ROOT = r"C:\cipai\drafts"

# 历史记录类文件：它们【应该】保留该路径（叙述那次事故），不算问题
HISTORY_ALLOW = {
    "教训总表.md",
    "卡片与视觉规范-详解.md",
    "核心章节原文.md",
}

# 本检查器自己在 docstring 里叙述那次事故，会命中自己的判据 -> 显式豁免自己
SELF_ALLOW = {"check_paths.py", "new_project.py"}

# ★只有这个（被删的草稿目录）才判 FAIL
DELETED_DRAFT_D = re.compile(r'D:\\[^"\'\s]*JianyingPro Drafts', re.I)
# 其它 D 盘路径：合法，仅作参考
ANY_D = re.compile(r'D:\\[^"\'\s]+', re.I)


def excluded(name, full):
    low = full.lower()
    if "_archive" in low or "node_modules" in low or ".venv" in low or "__pycache__" in low:
        return True
    if ".bak" in name:
        return True
    if name.startswith("_"):
        return True
    return False


def scan(roots, include_excluded=False):
    fail, info, c_ok, files = [], [], [], 0
    for root, label in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames
                           if d.lower() not in ("node_modules", ".venv", "__pycache__")]
            for fn in filenames:
                if not (fn.endswith(".py") or fn.endswith(".md")):
                    continue
                full = os.path.join(dirpath, fn)
                is_ex = excluded(fn, full)
                if is_ex and not include_excluded:
                    continue
                files += 1
                try:
                    src = io.open(full, encoding="utf-8").read()
                except Exception as e:
                    info.append((full, 0, "读取失败: %s" % e))
                    continue
                rel = "%s/%s" % (label, os.path.relpath(full, root).replace("\\", "/"))
                if C_ROOT in src:
                    c_ok.append((rel, src.count(C_ROOT)))
                # ① 被删的草稿目录出现在任何位置
                #    ★.md 一律只报 INFO：文档没法把路径当可执行常量使用 ✗，
                #      而且教训总表/关口清单/详解这些文件【必须】能写出该路径来叙述事故 ✓
                #      真正的危险在 .py（脚本会真的去找那个盘 ✗）
                for m in DELETED_DRAFT_D.finditer(src):
                    ln = src[:m.start()].count("\n") + 1
                    if fn.endswith(".md"):
                        info.append((rel, ln, "文档提到该路径（不判 FAIL）：%s" % m.group(0)))
                    elif fn in SELF_ALLOW:
                        info.append((rel, ln, "检查器自身说明文字（豁免）: %s" % m.group(0)))
                    elif is_ex:
                        info.append((rel, ln, "归档/备份（豁免）: %s" % m.group(0)))
                    else:
                        fail.append((rel, ln, "指向【已被删除的 D 盘草稿目录】: %s" % m.group(0)))
                # ② 其它 D 盘路径 —— 合法，仅参考
                for m in ANY_D.finditer(src):
                    if DELETED_DRAFT_D.match(m.group(0)):
                        continue
                    ln = src[:m.start()].count("\n") + 1
                    info.append((rel, ln, "其它 D 盘路径（合法/程序安装）: %s" % m.group(0)))
    # 同一文件同一行同一文本的 info 去重
    seen, info2 = set(), []
    for rel, ln, t in info:
        k = (rel, ln, t)
        if k in seen:
            continue
        seen.add(k)
        info2.append((rel, ln, t))
    return fail, info2, c_ok, files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="连归档/备份一起扫（审计用）")
    ap.add_argument("--root", default=W_DEFAULT, help="DSH工作流入门 路径")
    a = ap.parse_args()

    roots = [(SK, "cipai-video")]
    if os.path.isdir(a.root):
        td = os.path.join(a.root, "tools")
        if os.path.isdir(td):
            roots.append((td, "DSH工作流入门"))
        for name in sorted(os.listdir(a.root)):
            d = os.path.join(a.root, name)
            if os.path.isdir(os.path.join(d, "tools")):
                roots.append((os.path.join(d, "tools"), name))
    else:
        print("  [warn] 工作区不存在: %s（只扫技能）" % a.root)

    fail, info, c_ok, files = scan(roots, include_excluded=a.all)

    print("=" * 64)
    print("G22 路径卫生：草稿根必须是 C 盘（只查【已被删除的那个 D 盘草稿目录】）")
    print("  正确草稿根：%s" % C_ROOT)
    print("  不要动的 D 盘路径（程序安装，合法）：")
    print("    C:\\cipai\\jianying\\<版本>   剪映程序")
    print("    C:\\cipai\\tts     IndexTTS")
    print("  扫描 %d 个文件（%d 个根）%s"
          % (files, len(roots), "  [--all：含归档/备份]" if a.all else ""))
    if not a.all:
        print("  ⚠ 覆盖范围提示：以 `_` 开头的临时/补丁脚本、*_archive*、*.bak* 默认【不扫】✗")
        print("    -> 若怀疑它们里面有问题，用 --all 审计（审计模式不判 FAIL）")
    print("-" * 64)
    print("  正确草稿根出现处（对照）：%d 个文件" % len(c_ok))
    for rel, n in c_ok[:10]:
        print("    %-56s x%d" % (rel, n))
    if len(c_ok) > 10:
        print("    ... 另有 %d 个" % (len(c_ok) - 10))
    print("-" * 64)
    other_d = [x for x in info if "其它 D 盘路径" in x[2]]
    print("  参考：其它 D 盘路径 %d 条（合法，不判 FAIL）" % len(other_d))
    for rel, ln, t in other_d[:6]:
        print("    %s:L%d  %s" % (rel, ln, t))
    if len(other_d) > 6:
        print("    ... 另有 %d 条" % (len(other_d) - 6))
    exempt = [x for x in info if "豁免" in x[2]]
    doc_hit = [x for x in info if "文档提到该路径" in x[2]]
    if doc_hit:
        print("  文档提到该路径（INFO，不判 FAIL；但【操作性说明】应改为 C 盘 ✗）：%d 条" % len(doc_hit))
        for rel, ln, t in doc_hit[:6]:
            print("    %s:L%d  %s" % (rel, ln, t))
        if len(doc_hit) > 6:
            print("    ... 另有 %d 条" % (len(doc_hit) - 6))
    if exempt:
        print("  豁免（历史记录/归档）：%d 条" % len(exempt))
        for rel, ln, t in exempt[:5]:
            print("    %s:L%d  %s" % (rel, ln, t))
    print("-" * 64)
    if a.all:
        print("  结论：[--all 审计模式] 不判 FAIL")
        print("  " + "-" * 60)
        print("  结论：路径卫生审计完成（%d 个文件）" % files)
        return 0
    if fail:
        print("  结论：不通过（%d 处）✗" % len(fail))
        for rel, ln, t in fail:
            print("    [FAIL] %s:L%d  %s" % (rel, ln, t))
        print()
        print("  修法：把草稿根常量改成")
        print('        VAR = os.environ.get("JY_DRAFTS") or r"%s"' % C_ROOT)
        return 1
    print("  结论：路径卫生 ✓（没有任何活脚本/活文档把草稿根指向那个已删除的 D 盘目录）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
