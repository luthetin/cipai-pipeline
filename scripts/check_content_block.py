r"""内容块体检 —— 抓「静默语义错误」（AST 级）。

■ 事故（"只替换词牌名"的第三种形态，最隐蔽）
  从上一期模板**整块重写** build_cipai_v2.py 的内容块时，模板里**残留上一期的
  例词/别名常量**。新写的常量若与残留**同名** →
      · Python 后定义覆盖先定义 → **静默覆盖** ✗
      · 例词会变成上一期的词（真实案例：蝶恋花的 `YS_*` 被模板残留的
        晏殊《浣溪沙》`YS_*` 覆盖 → 例词二变成《浣溪沙》）
  两个"防不住"：
      · `ast.parse` 查不出（语法完全合法）
      · 锚点全命中也不代表对（锚点是字符串，重名不影响锚点）

■ 查三件事
  P1 同名常量**重复定义**（主判据，高精度）
     → 报出名字、各自行号、以及**两次取值是否真的不同**（决定是否真会改行为）
  P2 **上期残留常量**（辅判据，保守）
     → 常量里的特征中文串只出现在**别期**字幕表里
     → 排除通用平仄谱记号（中/平/仄/韵/句/读/叶），并要求 ≥2 条独立证据
  P3 死常量（模块级、全文件无人引用；选报，`--no-p3` 关）

■ 退出码
  有 FAIL → 1（能在流水线里当门禁）。**报 FAIL 却退出 0 的关口，比没有关口更糟。**

用法:
    python tools\check_content_block.py              # ★无参数＝只校验"本副本所在的项目"
    python check_content_block.py --all              # 显式校验全部已知项目
    python check_content_block.py 蝶恋花              # 显式校验一个项目
    python check_content_block.py 蝶恋花 --no-p3
    python check_content_block.py --file <路径> --proj 蝶恋花   # 校验任意文件（自证用）

■ 为什么无参数必须校验"自己所在的项目"（2026-10-10 修）
  旧行为：无参数 = 校验**全部**项目 → 结尾那句"全部通过"其实是在说**别的期** ✗
  新行为：从 `__file__` 推导本项目名（本副本位于 `<项目根>\tools\`）；
          **推导不出就报错退出（退出码 2），绝不静默回退到 PROJECTS 第一项** ✗
  同族缺陷（一并修）：目标文件**不存在**时，旧代码只打印「跳过」并 continue ✗
          → 不计 FAIL、**仍输出「全部通过 ✓」+ 退出码 0** ✗✗ 现已改为 FAIL ✓
  教训：**「报了通过却没查」与「报了 FAIL 却不计数」是同一族**，都比没有检查更糟 ✗
"""
import ast
import json
import os
import re
import sys

W = r"C:\cipai\workspace"

# 已知项目（用于 P2 的"别期"比对；发现新项目时补这里）
PROJECTS = ["浣溪沙", "水龙吟", "满庭芳", "鹧鸪天", "蝶恋花", "武陵春", "菩萨蛮"]

CJK_MIN = 5        # 连续 >= N 个汉字才算有辨识度
VAL_MIN = 8        # 常量值短于这个字数不查 P2（太短易误报）
P2_MIN_HITS = 2    # 同一常量至少命中 N 条独立特征串才判 FAIL（保守）

# 通用平仄谱记号字符：只由这些组成的串是**词谱通用写法**，不是某期的特征 ✗
PU_CHARS = set("中平仄韵句读叶叠换协上下片")


def _is_pu_notation(run):
    """整串只由谱记号+空白组成 → 通用记号，跳过（防假报）。"""
    return all((c in PU_CHARS) or c.isspace() for c in run)


def _subtable_text(proj):
    """该期字幕表全文。找不到返回 None。"""
    for name in (f"{proj}-字幕表.json", f"{proj}-字幕表-对齐.json",
                 f"{proj}-字幕表-实测.json"):
        p = os.path.join(W, proj, name)
        if os.path.exists(p):
            try:
                data = json.load(open(p, encoding="utf-8"))
                return "".join(r.get("text", "") for r in data["lines"])
            except Exception:
                continue
    return None


def _module_constants(tree):
    """模块级赋值 → {name: [(lineno, str_value_or_None, ast_dump), ...]}（源码顺序）。

    支持 resolve 简单拼接（A + B、相邻字面量），够覆盖本项目写法。
    """
    consts, resolved = {}, {}

    def eval_node(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name):
            return resolved.get(node.id)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            a, b = eval_node(node.left), eval_node(node.right)
            if a is not None and b is not None:
                return a + b
        return None

    for node in tree.body:                              # 只看模块级
        targets, value_node = [], None
        if isinstance(node, ast.Assign):
            targets = [t for t in node.targets if isinstance(t, ast.Name)]
            value_node = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            targets = [node.target]
            value_node = node.value
        for t in targets:
            val = eval_node(value_node) if value_node is not None else None
            dumped = ast.dump(value_node) if value_node is not None else ""
            consts.setdefault(t.id, []).append((node.lineno, val, dumped))
            if val is not None:
                resolved[t.id] = val
    return consts


def _loaded_names(tree):
    """全文件被"读到"的名字（用于 P3）。"""
    return {n.id for n in ast.walk(tree)
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}


def check_file(path, proj, other_texts, do_p3=True):
    fails, warns, info = [], [], []
    src = open(path, encoding="utf-8").read()
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        return [f"语法错误，无法解析：{e}"], [], []

    consts = _module_constants(tree)
    info.append(f"模块级赋值 {len(consts)} 个名字")

    # ---------- P1 同名常量重复定义 ----------
    for name, entries in consts.items():
        if len(entries) < 2:
            continue
        lines = "、".join(f"L{ln}" for ln, _, _ in entries)
        dumps = [d for _, _, d in entries]
        differ = len(set(dumps)) > 1
        if differ:
            # 取值不同 ⇒ 后面那个静默覆盖前面 ⇒ 真事故机制 → FAIL
            fails.append(f"P1 同名常量重复定义: `{name}` 在 {lines} "
                         f"→ **取值不同 → 后面那个生效** ✗")
        else:
            # 取值相同 ⇒ 覆盖后行为不变 ⇒ 无害冗余 → 只 warn
            # （纪律：新检查不能否掉合法样本——曾用 75s 上限否掉过作者自己的 128s 卡）
            warns.append(f"P1 同名常量重复定义（取值相同，冗余不拦）: "
                         f"`{name}` 在 {lines}")

    # ---------- P2 上期残留常量（保守） ----------
    my_text = other_texts.get(proj)
    if my_text:
        for name, entries in consts.items():
            hits = {}                                  # other -> set(run)
            for ln, val, _ in entries:
                if not val or len(val) < VAL_MIN:
                    continue
                for run in re.findall(r"[\u4e00-\u9fff]{%d,}" % CJK_MIN, val):
                    if _is_pu_notation(run):
                        continue                       # 通用谱记号，跳过 ✗
                    if run in my_text:
                        continue                       # 本期也有 → 正常
                    for other, otext in other_texts.items():
                        if other == proj or not otext:
                            continue
                        if run in otext:
                            hits.setdefault(other, set()).add(run)
            for other, runs in hits.items():
                shown = "、".join(f"「{r[:14]}」" for r in sorted(runs)[:3])
                msg = (f"P2 `{name}` 里的 {shown} 只出现在《{other}》字幕表里 "
                       f"（命中 {len(runs)} 条）")
                if len(runs) >= P2_MIN_HITS:
                    fails.append(f"P2 疑似上期残留: {msg} ✗")
                else:
                    warns.append(f"{msg} ← 仅 1 条，可能是共用词句，未判 FAIL")
    else:
        warns.append("P2 跳过：找不到本期字幕表")

    # ---------- P3 死常量 ----------
    if do_p3:
        loaded = _loaded_names(tree)
        for name, entries in consts.items():
            if name not in loaded:
                warns.append(f"P3 死常量（全文件无人引用）: `{name}`(L{entries[0][0]})")
    return fails, warns, info


def _own_project():
    """从本副本路径推导项目名：`<项目根>\\tools\\check_content_block.py` → `<项目根>` 的目录名。

    推导不出返回 None —— **绝不猜、绝不静默回退** ✗
    """
    here = os.path.dirname(os.path.abspath(__file__))     # ...\<项目>\tools
    return os.path.basename(os.path.dirname(here))        # <项目>


def main():
    args = list(sys.argv[1:])
    do_p3 = "--no-p3" not in args
    args = [a for a in args if a != "--no-p3"]
    do_all = "--all" in args
    args = [a for a in args if a != "--all"]

    if "--file" in args:                               # 任意文件模式（自证用）
        path = args[args.index("--file") + 1]
        proj = args[args.index("--proj") + 1] if "--proj" in args else "蝶恋花"
        projs, files = [proj], {proj: path}
    elif args:                                         # 显式点名
        projs = args
        files = {p: os.path.join(W, p, "tools", "build_cipai_v2.py") for p in projs}
    elif do_all:                                       # 显式 --all
        projs = [p for p in PROJECTS if os.path.isdir(os.path.join(W, p))]
        files = {p: os.path.join(W, p, "tools", "build_cipai_v2.py") for p in projs}
    else:
        # ★无参数：只看"本副本所在的项目" ✗ 不猜、不回退
        own = _own_project()
        if own not in PROJECTS:
            print(f"错误：未能从本副本路径推导出已知项目名（推出「{own}」）。")
            print(f"      本副本应位于 <项目根>\\tools\\ 下，当前: {os.path.abspath(__file__)}")
            print(f"      · 要校验某个项目 → 显式传项目名")
            print(f"      · 要校验全部     → 加 --all")
            print(f"      · 「{own}」若是新项目 → 请把它补进本文件的 PROJECTS 列表")
            sys.exit(2)                                # 非零退出，绝不静默当作通过 ✗
        projs = [own]
        files = {own: os.path.join(W, own, "tools", "build_cipai_v2.py")}

    other_texts = {p: _subtable_text(p) for p in PROJECTS}
    total_fail = 0
    print(f"本次校验的项目 = {', '.join(projs)}" +
          ("   （--all 显式全查）" if do_all else ""))
    for p in projs:
        print(f"\n===== 内容块体检：{p} =====")
        if not os.path.exists(files[p]):
            # ★缺文件 = FAIL：旧行为只打印"跳过"却仍输出「全部通过 ✓」+ 退出 0 ✗✗
            print(f"  [FAIL] 找不到内容块文件：{files[p]} ✗")
            total_fail += 1
            continue
        fails, warns, info = check_file(files[p], p, other_texts, do_p3)
        for s in info:
            print(f"  · {s}")
        for s in fails:
            print(f"  [FAIL] {s}")
        for s in warns:
            print(f"  [warn] {s}")
        if not fails:
            print("  [PASS] 未发现同名重复定义 / 上期残留常量")
        total_fail += len(fails)

    print()
    print("=" * 60)
    if total_fail:
        print(f"结论：发现 {total_fail} 处问题 ✗（P1 同名重复 / P2 上期残留）")
        sys.exit(1)
    print("结论：全部通过 ✓")
    sys.exit(0)


if __name__ == "__main__":
    main()
