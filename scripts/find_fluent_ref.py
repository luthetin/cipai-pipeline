"""在所有录音里自动找出"最流畅的一段"作为克隆参考。

评分依据（越流畅越好）：
  * 停顿密度低（每 10 秒的换气停顿次数少）
  * 单次连续发音段长（一口气说得多）
  * 能量稳定、不削波

用法:
  python find_fluent_ref.py [窗口秒数，默认5] [输出wav]
"""
import glob
import os
import subprocess
import sys
import wave

import numpy as np

FFMPEG = r"C:\cipai\jianying\ffmpeg.exe"
SRC = r"C:\cipai\voice"
WAVDIR = r"C:\cipai\workspace\voice_ref\_wav"
OUT = r"C:\cipai\workspace\voice_ref\ref_fluent.wav"
HOP = 0.02
PAUSE_THR_DB = 25      # 低于峰值 25dB 视为停顿
MIN_PAUSE = 0.08       # 至少 80ms 才算停顿


def to_wav(src, dst):
    if os.path.exists(dst):
        return dst
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    r = subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", src,
                        "-ac", "1", "-ar", "22050", "-sample_fmt", "s16", dst],
                       capture_output=True)
    return dst if r.returncode == 0 else None


def db_series(a, sr):
    step = max(1, int(sr * HOP))
    m = len(a) // step
    if m < 4:
        return None
    fr = a[:m * step].reshape(m, step)
    return 20 * np.log10(np.sqrt((fr ** 2).mean(axis=1)) + 1e-9)


def score_window(db, sr, start_s, win_s):
    i0, i1 = int(start_s / HOP), int((start_s + win_s) / HOP)
    seg = db[i0:i1]
    if len(seg) < 10:
        return None
    thr = seg.max() - PAUSE_THR_DB
    quiet = seg < thr
    runs, voiced_runs, i = [], [], 0
    while i < len(quiet):
        j = i
        while j < len(quiet) and quiet[j] == quiet[i]:
            j += 1
        L = (j - i) * HOP
        (runs if quiet[i] else voiced_runs).append(L)
        i = j
    pauses = [r for r in runs if r >= MIN_PAUSE]
    per10 = len(pauses) / win_s * 10
    longest = max(voiced_runs) if voiced_runs else 0.0
    # 分数：停顿越少越好、连续段越长越好
    sc = longest * 2.0 - per10 * 0.25
    return dict(per10=per10, longest=longest, pauses=len(pauses),
                level=float(np.median(seg)), score=sc)


def main():
    win = float(sys.argv[1]) if len(sys.argv) > 1 else 5.0
    out = sys.argv[2] if len(sys.argv) > 2 else OUT
    files = sorted(glob.glob(os.path.join(SRC, "*.m4a")))
    cands = []
    for f in files:
        base = os.path.splitext(os.path.basename(f))[0]
        w = to_wav(f, os.path.join(WAVDIR, base.replace(" ", "_") + ".wav"))
        if not w or not os.path.exists(w):
            continue
        with wave.open(w) as fh:
            nf = fh.getnframes()
            if nf == 0:
                continue
            sr = fh.getframerate()
            a = np.frombuffer(fh.readframes(nf), dtype=np.int16).astype(np.float32) / 32768.0
        db = db_series(a, sr)
        if db is None:
            continue
        dur = len(a) / sr
        st = 0.0
        while st + win <= dur:
            r = score_window(db, sr, st, win)
            if r:
                cands.append((r["score"], base, st, r))
            st += 1.0
    if not cands:
        print("没找到可用窗口")
        return
    cands.sort(reverse=True)
    print(f"扫描 {len(files)} 个录音，评估 {len(cands)} 个 {win:.0f} 秒窗口")
    print(f"\n{'排名':<5}{'文件':<18}{'起点':>7}{'停顿/10s':>9}{'最长连续':>9}{'中位dB':>8}")
    seen = set()
    shown = 0
    for sc, base, st, r in cands:
        if base in seen:
            continue
        seen.add(base)
        shown += 1
        print(f"{shown:<5}{base:<18}{st:6.1f}s{r['per10']:9.1f}"
              f"{r['longest']:8.2f}s{r['level']:8.1f}")
        if shown >= 10:
            break

    sc, base, st, r = cands[0]
    src = os.path.join(WAVDIR, base.replace(" ", "_") + ".wav")
    print(f"\n最佳：{base} @ {st:.1f}s（停顿 {r['per10']:.1f}/10s，"
          f"最长连续 {r['longest']:.2f}s）")
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-ss", f"{st:.2f}",
                    "-t", f"{win:.2f}", "-i", src, "-ac", "1", "-ar", "22050",
                    "-af", "loudnorm=I=-20:TP=-2:LRA=11", out],
                   capture_output=True)
    if os.path.exists(out):
        with wave.open(out) as fh:
            print(f"已导出: {out}  ({fh.getnframes() / fh.getframerate():.2f}s)")


if __name__ == "__main__":
    main()
