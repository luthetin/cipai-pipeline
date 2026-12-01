"""全片配音生成器（IndexTTS2 克隆作者音色）。

特点：
  * 按段落生成（≤ MAX_CHARS 字），语气连贯、避开 max_mel_tokens 截断
  * 断点续跑：已存在的段落直接跳过，中途中断可继续
  * 单进程一次加载模型（省掉每次几分钟的加载）
  * 进度与耗时估计实时打印

用法:
  python gen_narration.py [--ref wav] [--steps 25] [--max-chars 60] [--only N]
输出:
  <outdir>/para_001.wav ... 以及 manifest.json（段落文本与行号范围）
"""
import hashlib
import json
import os
import sys
import time
import wave

IDX = r"C:\cipai\tts\index-tts-windows"
# 项目根 = 本脚本的上一级目录；词牌名 = 项目文件夹名。
# 这样每期新建项目后无需再手改路径（曾因漏改而读到上一期的字幕表）。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CIPAI = os.path.basename(ROOT)
OUTDIR = os.path.join(ROOT, "narration")
SUBS = os.path.join(ROOT, CIPAI + "-字幕表.json")
SUBS_TTS = os.path.join(ROOT, CIPAI + "-字幕表-配音文本.json")
REF_DEFAULT = os.path.join(ROOT, "voice_ref", "ref_fluent.wav")

# 必须在导入模型前切到 IndexTTS 目录（模型用相对路径 checkpoints/...）
os.chdir(IDX)
sys.path.insert(0, IDX)
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HOME", os.path.join(IDX, ".huggingface"))



SECTION_ANCHORS = ["这三个字", "别名最多", "先说结论", "没有变体", "先说宫调",
                   "奠基之作", "它的名字来自"]


def arg(name, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def wav_dur(p):
    with wave.open(p) as w:
        return w.getnframes() / w.getframerate()


def _section_breaks():
    """板块首句的字幕下标集合——这些句子**必须另起一段**。
    教训：断段判据原先是硬编码的 SECTION_ANCHORS（还是上一期的词），
    对本期几乎不命中 → 段落跨越板块边界 → 标题空隙插进段落内部，
    把「摊破五个别名」的列举劈成两半，尾巴跑到标题后面。
    """
    for p in (SUBS_TTS, SUBS):
        try:
            j = json.load(open(p, encoding="utf-8"))
            return {int(i) for _, i in (j.get("sections") or [])}
        except Exception:
            continue
    return set()


def build_paragraphs(lines, max_chars):
    """把逐句字幕合并成段落：优先在句末标点收尾，长度不超过 max_chars"""
    paras, cur, start = [], [], None
    _breaks = _section_breaks()
    for i, r in enumerate(lines):
        # 板块首句必须另起一段（缩进与下面各行一致）
        if _breaks and r.get("index") in _breaks and cur:
            _t = "".join(x.get("tts_text") or
                         (fix_pron(x["text"]) + (x.get("tail") or ""))
                         for x in cur)
            paras.append({"start_idx": start, "end_idx": i - 1, "text": _t,
                          "indices": [x["index"] for x in cur],
                          "texts": [x["text"] for x in cur]})
            cur, start = [], None
        if start is None:
            start = i
        cur.append(r)
        # 优先用朗读体检产出的 tts_text（已含多音字、符号、数字读法）；
        # 没有就退回「原文 + 行尾标点」，至少保证断句依据在。
        text = "".join(x.get("tts_text") or
                        (fix_pron(x["text"]) + (x.get("tail") or ""))
                        for x in cur)
        ends_sentence = r["text"].rstrip().endswith(("。", "！", "？", "”", "\""))
        next_is_section = (i + 1 < len(lines)
                           and any(a in lines[i + 1]["text"]
                                   for a in SECTION_ANCHORS))
        too_long = len(text) >= max_chars
        if (too_long or (ends_sentence and len(text) >= max_chars * 0.55)
                or next_is_section or i == len(lines) - 1):
            paras.append({"start_idx": start, "end_idx": i,
                          "text": text,
                          "indices": [x["index"] for x in cur],
                          "texts": [x["text"] for x in cur]})
            cur, start = [], None
    return paras


def main():
    ref = arg("--ref", REF_DEFAULT)
    steps = arg("--steps", "25")
    max_chars = int(arg("--max-chars", "60"))
    only = int(arg("--only", "0"))
    os.environ["IDX_DIFFUSION_STEPS"] = str(steps)
    os.makedirs(OUTDIR, exist_ok=True)

    subs_path = arg("--subs", SUBS_TTS if os.path.exists(SUBS_TTS) else SUBS)
    print(f"字幕表: {subs_path}", flush=True)
    lines = json.load(open(subs_path, encoding="utf-8"))["lines"]
    paras = build_paragraphs(lines, max_chars)
    if only:
        paras = paras[:only]

    total_chars = sum(len(p["text"]) for p in paras)
    print(f"参考音色: {ref}", flush=True)
    print(f"段落 {len(paras)} 个，共 {total_chars} 字，步数 {steps}", flush=True)

    def fname(p):
        return os.path.join(
            OUTDIR, "para_" + hashlib.md5(
                p["text"].encode("utf-8")).hexdigest()[:10] + ".wav")

    todo = [p for p in paras if not os.path.exists(fname(p))]
    print(f"待生成 {len(todo)} 段（已存在的会跳过）", flush=True)
    if not todo:
        print("全部已生成。")
        return

    from indextts.infer_v2 import IndexTTS2
    t0 = time.time()
    tts = IndexTTS2(cfg_path="checkpoints/config.yaml", model_dir="checkpoints",
                    use_fp16=True, device="cuda:0", use_cuda_kernel=False)
    print(f"[加载模型] {time.time() - t0:.1f}s", flush=True)

    manifest, done_audio, done_time = [], 0.0, 0.0
    for i, p in enumerate(paras, 1):
        dst = fname(p)
        if os.path.exists(dst):
            d = wav_dur(dst)
            manifest.append(dict(p, file=dst, duration=round(d, 3)))
            done_audio += d
            continue
        t = time.time()
        tts.infer(spk_audio_prompt=ref, text=p["text"], output_path=dst,
                  interval_silence=0)
        dt = time.time() - t
        d = wav_dur(dst)
        done_audio += d
        done_time += dt
        manifest.append(dict(p, file=dst, duration=round(d, 3)))
        eta = (total_chars - sum(len(x["text"]) for x in paras[:i])) \
            / max(1e-6, sum(len(x["text"]) for x in paras[:i]) / max(done_time, 1)) / 60
        print(f"  [{i:3}/{len(paras)}] {dt:6.1f}s 音频{d:5.1f}s "
              f"RTF{dt / max(d, 1e-6):5.1f}  剩余约 {eta:.0f} 分钟  "
              f"{p['text'][:22]}", flush=True)

    with open(os.path.join(OUTDIR, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    print(f"\n完成：{len(manifest)} 段，音频合计 {done_audio:.0f}s，"
          f"生成耗时 {done_time / 60:.0f} 分钟", flush=True)
    print(f"清单: {os.path.join(OUTDIR, 'manifest.json')}", flush=True)


if __name__ == "__main__":
    main()
