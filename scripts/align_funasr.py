"""FunASR 逐字时间戳对齐（校验用，不接入流水线）。

用 FunASR 的 paraformer-zh 对 narration/para_*.wav 做识别，取原生逐字毫秒时间戳，
再与"我已知的段落文本"做字符级对齐（识别文本与原文可能有细微差异），
最后叠加段落的绝对起点，得到 **全片逐字绝对时间**。

⚠️ 本脚本必须用 **IndexTTS 的 venv python** 运行（只有它装了 funasr）：
    C:\\cipai\\tts\\Scripts\\python.exe

用法:
    <venv python> tools/align_funasr.py [--device cpu] [--limit N] [--out 路径]
输出:
    narration/align_funasr.json
      { "<para_xxxx.wav>": { "name": "para_001",
                             "text": "段落原文",
                             "start_abs": 4.033,        # 该段在全片的绝对起点（秒）
                             "dur": 7.686,
                             "chars": [ {"c":"先","s":120,"e":300,"s_abs":4.153,"e_abs":4.333}, ... ] } }
"""
import argparse
import difflib
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
NARR = os.path.join(ROOT, "narration")

IDX = r"C:\cipai\tts\index-tts-windows"
# 复用 IndexTTS 已下好的 modelscope 缓存，避免重复下载
os.environ.setdefault("MODELSCOPE_CACHE", os.path.join(IDX, ".modelscope"))
os.environ.setdefault("MODELSCOPE_DOMAIN", "www.modelscope.cn")
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")


def load_inputs():
    """返回 [(wav_path, para_name, text, start_abs, dur)]，按绝对起点排序。"""
    with open(os.path.join(NARR, "manifest.json"), encoding="utf-8") as f:
        man = json.load(f)
    abs_start = {}
    amp = os.path.join(NARR, "audio_manifest.json")
    if os.path.exists(amp):
        with open(amp, encoding="utf-8") as f:
            for e in json.load(f):
                abs_start[os.path.normcase(os.path.abspath(e["path"]))] = (
                    float(e["start"]), float(e["duration"]), e.get("name"))
    rows = []
    for m in man:
        wav = m["file"]
        key = os.path.normcase(os.path.abspath(wav))
        st, du, nm = abs_start.get(key, (None, None, None))
        rows.append((wav, nm or os.path.basename(wav), m.get("text", ""),
                     st, du if du is not None else float(m.get("duration") or 0)))
    rows.sort(key=lambda r: (r[3] if r[3] is not None else 1e9))
    return rows


def map_chars(rec_text, rec_ts, known_text):
    """把识别出的 (字, 起, 止) 映射到"我已知的文本"的每个字上。

    识别文本与原文可能有个别差异 → 用 difflib 做字符级对齐，
    原文中有而识别没有的字，时间用相邻字插值补齐。
    """
    # 只保留汉字/数字/字母作为可比对字符，标点不参与（FunASR 通常不输出标点）
    def is_core(ch):
        return ch.isalnum() or "\u4e00" <= ch <= "\u9fff"

    rec_pairs = [(c, s, e) for (c, s, e) in rec_ts if is_core(c)] or \
                [(c, None, None) for c in rec_text if is_core(c)]
    known_idx = [i for i, ch in enumerate(known_text) if is_core(ch)]
    known_core = [known_text[i] for i in known_idx]
    rec_core = [c for (c, _, _) in rec_pairs]

    sm = difflib.SequenceMatcher(None, rec_core, known_core, autojunk=False)
    out = {}
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                c, s, e = rec_pairs[i1 + k]
                out[known_idx[j1 + k]] = (s, e)
        elif tag == "replace":
            # 长度一致就一一对应，否则按比例摊
            n_rec, n_kn = i2 - i1, j2 - j1
            for k in range(n_kn):
                r = i1 + min(n_rec - 1, int(k * n_rec / max(1, n_kn)))
                s, e = rec_pairs[r][1], rec_pairs[r][2]
                out[known_idx[j1 + k]] = (s, e)
        # delete / insert 两端的字交给后面的插值补
    # 插值：把没有时间的字按前后已知时间线性补齐
    known_pos = list(range(len(known_idx)))
    have = [k for k in known_pos if known_idx[k] in out]
    if not have:
        return []
    res = []
    for k in known_pos:
        gi = known_idx[k]
        if gi in out and out[gi][0] is not None:
            s, e = out[gi]
        else:
            prev = max([h for h in have if h < k], default=None)
            nxt = min([h for h in have if h > k], default=None)
            if prev is not None and nxt is not None:
                a = out[known_idx[prev]][1]
                b = out[known_idx[nxt]][0]
                span = (b - a) / max(1, (nxt - prev))
                s = a + span * (k - prev - 1)
                e = s + span
            elif prev is not None:
                s = out[known_idx[prev]][1]
                e = s + 200
            else:
                a = out[known_idx[nxt]][0]
                s = max(0, a - 200 * (nxt - k))
                e = s + 200
        res.append((gi, known_text[gi], int(s), int(e)))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--device", default="cpu", choices=["cpu", "cuda:0"])
    ap.add_argument("--limit", type=int, default=0, help="只跑前 N 段（调试）")
    ap.add_argument("--out", default=os.path.join(NARR, "align_funasr.json"))
    ap.add_argument("--model", default="paraformer-zh")
    args = ap.parse_args()

    rows = load_inputs()
    if args.limit:
        rows = rows[:args.limit]
    print(f"待对齐 {len(rows)} 段；设备 {args.device}")

    from funasr import AutoModel
    t0 = time.time()
    model = AutoModel(model=args.model, vad_model="fsmn-vad",
                      punc_model=None, disable_update=True, device=args.device)
    print(f"[建模型] {time.time() - t0:.1f}s")

    result = {}
    t1 = time.time()
    for i, (wav, name, text, st_abs, dur) in enumerate(rows, 1):
        if not os.path.exists(wav):
            print(f"  [{i}/{len(rows)}] 缺文件 {os.path.basename(wav)}")
            continue
        try:
            res = model.generate(input=wav, batch_size_s=300,
                                 return_raw_text=True)
        except Exception as e:                       # noqa: BLE001
            print(f"  [{i}/{len(rows)}] 识别失败 {os.path.basename(wav)}: "
                  f"{type(e).__name__} {str(e)[:80]}")
            continue
        if not res:
            continue
        r0 = res[0]
        rec_text = r0.get("text", "") or ""
        ts = r0.get("timestamp") or []
        rec_ts = []
        for k, ch in enumerate(rec_text):
            if k < len(ts) and isinstance(ts[k], (list, tuple)) and len(ts[k]) == 2:
                rec_ts.append((ch, int(ts[k][0]), int(ts[k][1])))
        chars = map_chars(rec_text, rec_ts, text)
        off = int(round((st_abs or 0) * 1000))
        result[os.path.basename(wav)] = dict(
            name=name, text=text, start_abs=st_abs, dur=dur,
            rec_text=rec_text[:120],
            chars=[dict(c=c, s=s, e=e, s_abs=off + s, e_abs=off + e)
                   for (_, c, s, e) in chars])
        if i % 10 == 0 or i == len(rows):
            el = time.time() - t1
            print(f"  [{i}/{len(rows)}] 已用 {el:.0f}s  "
                  f"预计剩余 {el / i * (len(rows) - i):.0f}s")

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False)
    n_ch = sum(len(v["chars"]) for v in result.values())
    print(f"\n完成：{len(result)} 段 / {n_ch} 字 → {args.out}")


if __name__ == "__main__":
    main()
