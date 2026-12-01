"""量参考音频的"停顿密度"，判断克隆出来的顿挫是否来自参考本身。

判据：把音频按 20ms 分帧算能量，找低于（该段峰值-25dB）的连续区间作为停顿，
      统计每 10 秒里的停顿次数与平均停顿长度。真人流畅朗读：约 3~8 次/10s。
"""
import glob
import os
import wave

import numpy as np

IDX = r"C:\cipai\tts\index-tts-windows"
ROOT = r"C:\cipai\workspace"

TARGETS = [
    ("参考(4秒版)", os.path.join(ROOT, "voice_ref", "ref_4s.wav")),
    ("参考(13.9秒版)", os.path.join(ROOT, "voice_ref", "ref_clean.wav")),
    ("参考(水调歌头2)", os.path.join(ROOT, "voice_ref", "ref_a.wav")),
] + [(f"官方示例 {os.path.basename(p)}", p)
     for p in sorted(glob.glob(os.path.join(IDX, "examples", "voice_0*.wav")))[:4]]

HOP = 0.02


def analyze(path):
    with wave.open(path) as w:
        sr = w.getframerate()
        ch = w.getnchannels()
        n = w.getnframes()
        raw = w.readframes(n)
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    # 统一重采样到 16k 麻烦，直接用原采样率
    step = max(1, int(sr * HOP))
    m = len(a) // step
    fr = a[:m * step].reshape(m, step)
    db = 20 * np.log10(np.sqrt((fr ** 2).mean(axis=1)) + 1e-9)
    thr = db.max() - 25
    quiet = db < thr
    # 连续静音段
    runs, i = [], 0
    while i < len(quiet):
        if quiet[i]:
            j = i
            while j < len(quiet) and quiet[j]:
                j += 1
            runs.append(((j - i) * HOP, i * HOP))
            i = j
        else:
            i += 1
    dur = len(a) / sr
    # 只算 0.08s 以上的停顿（换气级）
    pauses = [r for r in runs if r[0] >= 0.08]
    return dict(dur=dur, n=len(pauses), per10=len(pauses) / dur * 10,
                avg=float(np.mean([p[0] for p in pauses])) if pauses else 0.0,
                thresh=thr)


print(f"{'音频':<30} {'时长':>7} {'停顿数':>7} {'每10秒':>7} {'平均停顿':>9}  判断")
for tag, p in TARGETS:
    if not os.path.exists(p):
        print(f"{tag:<30}  (不存在)")
        continue
    try:
        r = analyze(p)
    except Exception as e:
        print(f"{tag:<30}  读取失败 ({type(e).__name__})")
        continue
    if r["per10"] > 25:
        verdict = "顿挫过多 ⚠（克隆会照学）"
    elif r["per10"] > 14:
        verdict = "偏顿"
    else:
        verdict = "流畅 ✓"
    print(f"{tag:<30} {r['dur']:6.1f}s {r['n']:7d} {r['per10']:7.1f} "
          f"{r['avg']:8.2f}s  {verdict}")
