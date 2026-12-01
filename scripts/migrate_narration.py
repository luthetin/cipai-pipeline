"""让配音生成器支持"按内容复用"：把旧的 para_NNN.wav 按文本哈希改名，
没变的段落就不必重跑。

用法: python migrate_narration.py
"""
import hashlib
import json
import os
import shutil
import sys

ROOT = r"C:\cipai\workspace"
NARR = os.path.join(ROOT, "narration")
OLD = os.path.join(ROOT, "narration_old_nopunct")

sys.path.insert(0, os.path.join(ROOT, "tools"))


def h(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest()[:10]


def load_paragraphs():
    src = open(os.path.join(ROOT, "tools", "gen_narration.py"),
               encoding="utf-8").read()
    ns = {}
    exec(compile(src.split("def main()")[0], "gn", "exec"), ns)
    lines = json.load(open(os.path.join(ROOT, "鹧鸪天-字幕表.json"),
                           encoding="utf-8"))["lines"]
    return ns["build_paragraphs"](lines, 60), ns


def main():
    paras, ns = load_paragraphs()
    print(f"新分组：{len(paras)} 段")

    # 1) 旧的按内容改名为哈希
    reused = 0
    for srcdir in (OLD, NARR):
        man = os.path.join(srcdir, "manifest.json")
        if not os.path.exists(man):
            continue
        try:
            oldman = json.load(open(man, encoding="utf-8"))
        except Exception:
            continue
        for e in oldman:
            txt = e.get("text")
            f = e.get("file")
            if not txt or not f or not os.path.exists(f):
                continue
            dst = os.path.join(NARR, f"para_{h(txt)}.wav")
            if os.path.exists(dst):
                continue
            shutil.copy2(f, dst)
            reused += 1
    print(f"从旧结果复用（改名）: {reused} 个文件")

    # 2) 统计新分组里有多少能直接命中
    hit = sum(1 for p in paras
              if os.path.exists(os.path.join(NARR, f"para_{h(p['text'])}.wav")))
    print(f"新分组中可直接复用: {hit} / {len(paras)} 段")
    print(f"需要新生成: {len(paras) - hit} 段")
    todo_chars = sum(len(p["text"]) for p in paras
                     if not os.path.exists(os.path.join(
                         NARR, f"para_{h(p['text'])}.wav")))
    print(f"待生成字数 {todo_chars}（按 6 字/秒 约 {todo_chars / 6:.0f} 秒音频，"
          f"按 RTF 15 约 {todo_chars / 6 * 15 / 60:.0f} 分钟）")


if __name__ == "__main__":
    main()
