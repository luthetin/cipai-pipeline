"""装配：段落音频 -> 逐句时间轴 + 配音清单。

流程：
  1. 读 gen_narration.py 产出的 manifest.json（段落音频 + 覆盖哪些句）
  2. 每段内部用"字符加权 + 停顿谷检测"切回逐句
  3. 段落之间加设计停顿（板块起始再额外留白）
  4. 输出：
       <out_tbl>      实测时间轴的字幕表
       <out_audio>    配音清单（段落音频 + 绝对起始，供 inject_audio.py 用）

用法:
  python assemble_narration.py [--gap 0.7] [--lead 0.8]
"""
import json
import os
import sys
import wave

import numpy as np

ROOT = r"C:\cipai\workspace\浣溪沙"
NARR = os.path.join(ROOT, "narration")
OUT_TBL = os.path.join(ROOT, "浣溪沙-字幕表-实测.json")
OUT_AUDIO = os.path.join(NARR, "audio_manifest.json")
HOP = 0.02
SEARCH = 0.7
MIN_DUR = 0.35
SECTION_ANCHORS = ["先说一个外号", "在两宋一共留下", "它最多的时候",
                   "的正体", "除了两个正体", "属于哪个调",
                   "得了个外号的那首词", "装了秦观的离别之后"]


def arg(name, d):
    return float(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else d


def load_wav(p):
    with wave.open(p) as w:
        sr = w.getframerate()
        a = np.frombuffer(w.readframes(w.getnframes()),
                          dtype=np.int16).astype(np.float32) / 32768.0
    return a, sr


def frame_db(a, sr):
    step = max(1, int(sr * HOP))
    m = len(a) // step
    fr = a[:m * step].reshape(m, step)
    return 20 * np.log10(np.sqrt((fr ** 2).mean(axis=1)) + 1e-9)


def split_para(path, texts):
    """把段落音频切成 len(texts) 段，返回 [(start, dur), ...]"""
    a, sr = load_wav(path)
    total = len(a) / sr
    if len(texts) == 1:
        return [(0.0, total)]
    db = frame_db(a, sr)
    times = np.arange(len(db)) * HOP
    w = np.array([max(1, len(t)) for t in texts], dtype=np.float64)
    est = (np.cumsum(w) / w.sum())[:-1] * total
    cuts, prev = [], 0.0
    for k, e in enumerate(est):
        lo = max(prev + MIN_DUR, e - SEARCH)
        hi = min(total - MIN_DUR * (len(texts) - k - 1), e + SEARCH)
        if hi > lo:
            i0, i1 = int(lo / HOP), min(len(db) - 1, int(hi / HOP))
            c = times[i0 + int(np.argmin(db[i0:i1 + 1]))] if i1 > i0 else e
        else:
            c = e
        c = max(prev + MIN_DUR, min(c, total - MIN_DUR))
        cuts.append(c)
        prev = c
    b = [0.0] + cuts + [total]
    return [(b[i], b[i + 1] - b[i]) for i in range(len(texts))]


def _section_gaps():
    """从 build_cipai_v2 取板块标题锚点与标题时长（新规则：标题期间不出人声）。"""
    import importlib.util
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     "build_cipai_v2.py")
    spec = importlib.util.spec_from_file_location("_bcv2", p)
    m = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(m)
    except Exception:
        return [], 0.0
    return [k for _, k in getattr(m, "SECTIONS", [])], getattr(m, "TITLE_DUR", 0.0)


def main():
    gap = arg("--gap", 0.7)
    _anchors, TITLE_DUR = _section_gaps()
    lead = arg("--lead", 0.8)
    manifest = json.load(open(os.path.join(NARR, "manifest.json"),
                              encoding="utf-8"))
    subs = json.load(open(os.path.join(ROOT, "浣溪沙-字幕表.json"),
                          encoding="utf-8"))
    by_index = {r["index"]: r for r in subs["lines"]}

    # 板块标题必须插在**板块真正的起点之前**。
    # 教训：以前靠"锚点字所在段落之后"插空隙，而锚点句常在段落中间 →
    # 标题落进板块内部（例：别名板块的标题插到了第 3、4 个别名之间，
    # 标题避让又把第 4 个别名整张卡截掉）。现在改用字幕表落盘的板块首句。
    _sec_first = subs.get("sections") or []
    _gap_before = {}                      # manifest 段落下标(0基) -> 板块名
    for _nm, _idx in _sec_first:
        for _pi, _p in enumerate(manifest):
            if _idx in (_p.get("indices") or []):
                _gap_before[_pi] = _nm
                break
    print(f"  板块标题空隙：{len(_gap_before)} 个板块，每个 "
          f"+{TITLE_DUR:.2f}s（按板块首段插入）")

    t = lead
    new_lines, audio_manifest = [], []
    title_slots = []          # 真实空隙区间 [[a, b], ...]，供 build_cipai_v2 放标题
    for pi, p in enumerate(manifest):
        # 新规则（作者）：板块标题播放期间不出人声。
        # 在该板块首段**之前**留出 [标题时长 + 前后各 0.25s 留白] 的空隙，
        # 标题本体只占中间那段 —— 两侧留白保证人声不压标题。
        if pi in _gap_before:
            gap_start = t
            t += TITLE_DUR + 0.5
            title_slots.append([round(gap_start + 0.25, 3),
                                round(gap_start + 0.25 + TITLE_DUR, 3)])
        # 段落内逐句切分
        segs = split_para(p["file"], p["texts"])
        for (st, du), txt, idx in zip(segs, p["texts"], p["indices"]):
            new_lines.append({"index": idx, "start": round(t + st, 3),
                              "duration": round(du, 3), "text": txt,
                              "para": pi + 1,
                              "sec": (by_index.get(idx) or {}).get("sec")})
        audio_manifest.append({"path": p["file"], "start": round(t, 3),
                               "duration": round(p["duration"], 3),
                               "name": f"para_{pi + 1:03d}"})
        t += p["duration"] + gap

    total = new_lines[-1]["start"] + new_lines[-1]["duration"]
    out = dict(subs)
    out["lines"] = new_lines
    out["timing_source"] = "index-tts-clone"
    out["total_duration"] = round(total, 3)
    out["title_slots"] = title_slots
    out["title_dur"] = TITLE_DUR
    json.dump(out, open(OUT_TBL, "w", encoding="utf-8"), ensure_ascii=False,
              indent=1)
    json.dump(audio_manifest, open(OUT_AUDIO, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    old = subs["lines"][-1]["start"] + subs["lines"][-1]["duration"]
    print(f"段落 {len(manifest)} 个 -> 逐句 {len(new_lines)} 条")
    print(f"板块标题空隙 {len(title_slots)} 个（共 +{len(title_slots) * (TITLE_DUR + 0.5):.1f}s）")
    for i, (a, b) in enumerate(title_slots, 1):
        print(f"   标题{i}: [{a:.2f}, {b:.2f}]s")
    print(f"总时长：估算 {old:.1f}s -> 实测 {total:.1f}s "
          f"({total / 60:.1f} 分钟)")
    print(f"字幕表: {OUT_TBL}")
    print(f"配音清单: {OUT_AUDIO}（{len(audio_manifest)} 段，"
          f"供 inject_audio.py 注入）")


if __name__ == "__main__":
    main()
