# -*- coding: utf-8 -*-
"""配音韵律量化器 —— 客观衡量"平不平/晨读感"，替代"凭听感"。

★ 为什么需要它
    听众反馈过"拉腔扯调、像学生晨读"✗。听感是主观的，改之前必须先有客观基线，
    否则改完还是靠感觉拍板，说不清到底有没有变好。

★ 指标怎么读（**别只看一个数**）
    f0_iqr     F0 四分位距（半音）—— **"平不平"的核心量**。越小越单调。
               正常讲述约 2~6 半音；朗读腔常低到 1.5~2.5。
    f0_rng     F0 5~95 分位跨度（半音）—— 整段的音域宽度。
    rate       语速（字/秒，需要文本）。
    rate_sd    **段落间**语速标准差 —— 越小越"通篇一个速度"。
    pause_pm   每分钟停顿次数；speech_ratio 有声占比。
    e_iqr      有声帧能量 IQR（dB）—— 忽大忽小的程度。

★ 必须用 IndexTTS 的 venv 跑（那里才有 librosa/soundfile）✗
    C:\\cipai\\tts\\Scripts\\python.exe measure_prosody.py ...

用法:
    measure_prosody.py <wav|目录|manifest.json> [更多...] [--json 出路] [--no-detail]
"""
import io
import json
import os
import re
import statistics
import sys

import numpy as np
import soundfile as sf

try:
    import librosa
except ImportError:
    sys.stderr.write("缺少 librosa ✗ —— 请用 IndexTTS 的 venv python 跑本脚本\n")
    raise

PUNCT = re.compile(r"[^\w\u4e00-\u9fff]")


def analyze(path, text=None, fmin=70, fmax=400):
    y, sr = sf.read(path, dtype="float32", always_2d=False)
    if getattr(y, "ndim", 1) > 1:
        y = y.mean(axis=1)
    dur = len(y) / sr
    if sr != 16000:
        y = librosa.resample(y, orig_sr=sr, target_sr=16000)
        sr = 16000
    f0, vflag, _ = librosa.pyin(y, fmin=fmin, fmax=fmax, sr=sr,
                                frame_length=1024, hop_length=160)
    v = f0[np.isfinite(f0)]
    rms = librosa.feature.rms(y=y, frame_length=1024, hop_length=160)[0]
    m = min(len(rms), len(vflag))
    rms, vflag = rms[:m], vflag[:m]
    er = 20 * np.log10(np.maximum(rms[vflag], 1e-6)) if vflag.any() else np.array([0.0])
    iv = librosa.effects.split(y, top_db=35, frame_length=1024, hop_length=160)
    gaps = [(iv[k][0] - iv[k - 1][1]) / sr for k in range(1, len(iv))
            if (iv[k][0] - iv[k - 1][1]) / sr >= 0.15]
    speech_s = sum((b - a) for a, b in iv) / sr
    if len(v) >= 5:
        st = 12 * np.log2(v / 440.0)
        iqr = float(np.percentile(st, 75) - np.percentile(st, 25))
        rng = float(np.percentile(st, 95) - np.percentile(st, 5))
    else:
        iqr = rng = 0.0
    nchar = len(PUNCT.sub("", text)) if text else 0
    return dict(file=os.path.basename(path), dur=round(dur, 2),
                f0_med=round(float(np.median(v)), 1) if len(v) else 0.0,
                f0_iqr=round(iqr, 2), f0_rng=round(rng, 2), voiced=int(len(v)),
                rate=round(nchar / dur, 2) if nchar else 0.0,
                npause=len(gaps), pause_pm=round(len(gaps) / dur * 60, 1) if dur else 0.0,
                speech_ratio=round(speech_s / dur, 3) if dur else 0.0,
                e_iqr=round(float(np.percentile(er, 75) - np.percentile(er, 25)), 1))


def collect(args):
    """返回 [(wav 路径, 文本或 None)]"""
    out = []
    for a in args:
        if a.endswith(".json") and os.path.exists(a):
            j = json.load(io.open(a, encoding="utf-8"))
            for m in (j.get("lines") or j if isinstance(j, list) else j.get("lines") or []):
                fp = m.get("file")
                if fp and os.path.exists(fp):
                    out.append((fp, m.get("text") or m.get("tts_text")))
        elif os.path.isdir(a):
            mf = os.path.join(a, "manifest.json")
            if os.path.exists(mf):
                out.extend(collect([mf]))
            else:
                for fn in sorted(os.listdir(a)):
                    if fn.endswith(".wav"):
                        out.append((os.path.join(a, fn), None))
        elif os.path.isfile(a):
            out.append((a, None))
    return out


def main():
    argv = [a for a in sys.argv[1:] if not a.startswith("--")]
    detail = "--no-detail" not in sys.argv
    jout = None
    if "--json" in sys.argv:
        jout = sys.argv[sys.argv.index("--json") + 1]
        argv = [a for a in argv if a != jout]
    items = collect(argv)
    if not items:
        sys.stderr.write("没有可分析的 wav ✗\n用法: measure_prosody.py <wav|目录|manifest.json>\n")
        return 2
    rows = []
    print("  文件                              时长  F0中位 ★IQR   跨度  能量IQR 停顿/分 有声  语速")
    for fp, txt in items:
        try:
            o = analyze(fp, txt)
            rows.append(o)
            if detail:
                print("  %-32s %5.1fs %6.1fHz %4.1f半音 %4.1f半音 %5.1fdB %5.1f %4.0f%% %5.2f"
                      % (o["file"][:32], o["dur"], o["f0_med"], o["f0_iqr"], o["f0_rng"],
                         o["e_iqr"], o["pause_pm"], o["speech_ratio"] * 100, o["rate"]))
        except Exception as e:
            print("  %-32s 失败 %s: %s" % (os.path.basename(fp)[:32], type(e).__name__, e))
    if not rows:
        return 1
    iqrs = [r["f0_iqr"] for r in rows if r["voiced"] >= 5]
    rates = [r["rate"] for r in rows if r["rate"] > 0]
    print()
    print("  汇总：%d 个文件" % len(rows))
    print("    ★F0_IQR 中位 %5.2f 半音  （越小越平；正常讲述 2~6）"
          % (statistics.median(iqrs) if iqrs else 0))
    print("      F0 跨度中位 %5.2f 半音" % (statistics.median([r["f0_rng"] for r in rows]) if rows else 0))
    if rates:
        print("      语速中位 %5.2f 字/秒，段间 σ %5.2f（越小越接近一个调）"
              % (statistics.median(rates), statistics.pstdev(rates) if len(rates) > 1 else 0))
    print("      停顿中位 %5.1f 次/分；有声占比中位 %4.0f%%"
          % (statistics.median([r["pause_pm"] for r in rows]),
             statistics.median([r["speech_ratio"] for r in rows]) * 100))
    if jout:
        io.open(jout, "w", encoding="utf-8").write(
            json.dumps(rows, ensure_ascii=False, indent=1))
        print("      明细已写: %s" % jout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
