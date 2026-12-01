"""项目指纹校验器 —— 防止「A 项目的 build 脚本被 B 项目覆盖」。

背景（两次真实事故）：
  1) 同步脚本时只替换了词牌名，没换卡片内容 → 24 个锚点失配、只建出 5 张卡
  2) 浣溪沙的 build 脚本覆盖了水龙吟的（19:31）→ 报出的锚点全是浣溪沙的、只建出 4 张卡

原理：每个项目的 build_cipai_v2.py 里必然含**该期专有的锚点/例词短语**。
      用它跟"目录名 + 该期字幕表"比对，就能判出串没串。

用法: python check_project_fingerprint.py [项目名 ...]      # 缺省校验全部
"""
import json
import os
import re
import sys

W = r"C:\cipai\workspace"
# 每个项目的"指纹词"：该期文案里必然出现、别期不会出现的短语（可增补）
FINGERPRINT = {
    "菩萨蛮": [],   # TODO 有字幕表后按实测补指纹词
    "浣溪沙": ["小庭花", "满院春", "醉木犀", "怨啼鹃", "薛昭蕴"],
    "水龙吟": ["丰年瑞", "庄椿岁", "小楼连苑", "鼓笛慢", "楚天千里"],
    "满庭芳": ["满庭霜", "锁阳台", "潇湘夜雨"],
    "鹧鸪天": ["行不得也哥哥", "鹧鸪"],
    # 武陵春：候选词已实测"只在武陵春字幕表出现、他期 0 处"再收入（勿凭印象加）
    "武陵春": ["毛滂", "风过冰檐", "风住尘香", "物是人非", "欲语泪先流"],
    # TODO 蝶恋花：等它交付后再从它的字幕表实测取词（别猜）
}


def check(proj):
    R = os.path.join(W, proj)
    bp = os.path.join(R, "tools", "build_cipai_v2.py")
    sp = os.path.join(R, f"{proj}-字幕表.json")
    if not os.path.exists(bp):
        return proj, "跳过", "无 build_cipai_v2.py"
    src = open(bp, encoding="utf-8").read()

    mine = FINGERPRINT.get(proj, [])
    hit_mine = [(k, src.count(k)) for k in mine if src.count(k)]
    # 别的项目的指纹词出现了几个？
    intruders = []
    for other, keys in FINGERPRINT.items():
        if other == proj:
            continue
        for k in keys:
            c = src.count(k)
            if c:
                intruders.append((other, k, c))

    # 锚点是否都能在该期字幕表里找到（最关键的一项）
    miss = []
    if os.path.exists(sp):
        lines = json.load(open(sp, encoding="utf-8"))["lines"]
        txt = "".join(r["text"] for r in lines)
        anc = re.findall(r'anchor="([^"]+)"', src)
        anc += re.findall(r'enter=\("([^"]+)"', src)
        anc += re.findall(r'enter="([^"]+)"', src)
        anc += re.findall(r'focus=\("([^"]+)"', src)
        for a in dict.fromkeys(anc):
            if a and a not in txt:
                miss.append(a)

    status = "OK"
    if intruders and not hit_mine:
        status = "✗ 串了"
    elif miss:
        status = "⚠ 有失配锚点"
    elif not hit_mine:
        status = "⚠ 找不到自己的指纹"
    return proj, status, f"本期指纹 {len(hit_mine)}/{len(mine)}；他期指纹 {len(intruders)}；失配锚点 {len(miss)}"


def main():
    projs = sys.argv[1:] or [p for p in FINGERPRINT
                             if os.path.isdir(os.path.join(W, p))]
    bad = 0
    print(f"  {'项目':<8} {'判定':<14} 明细")
    for p in projs:
        proj, status, detail = check(p)
        # ✗ 串了 / 有失配锚点 → 都算失败（失配锚点会让卡片静默消失，铁律13）
        # 「找不到自己的指纹」只算警告：新一期还没登记指纹词属正常，不该拦 ✗
        if status.startswith("✗") or "失配锚点" in status:
            bad += 1
        print(f"  {proj:<8} {status:<14} {detail}")
    print()
    print(f"  → {'全部正常 ✓' if not bad else f'有 {bad} 个项目疑似串了 ✗'}")

    # 串了的话，把外来指纹列出来，便于定位
    for p in projs:
        R = os.path.join(W, p)
        bp = os.path.join(R, "tools", "build_cipai_v2.py")
        if not os.path.exists(bp):
            continue
        src = open(bp, encoding="utf-8").read()
        if not any(src.count(k) for k in FINGERPRINT.get(p, [])):
            print(f"\n  【{p}】疑似被覆盖，文件里的他期指纹：")
            for other, keys in FINGERPRINT.items():
                if other == p:
                    continue
                for k in keys:
                    c = src.count(k)
                    if c:
                        print(f"     {k} × {c}   ← 属于《{other}》")

    print()
    print("=" * 60)
    if bad:
        print(f"结论：{bad} 个项目有问题 ✗（串期 / 锚点失配）")
        sys.exit(1)                      # ← 报 FAIL 却退出 0 的关口，比没有关口更糟
    print("结论：全部正常 ✓")
    sys.exit(0)


if __name__ == "__main__":
    main()
