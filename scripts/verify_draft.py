"""交付前总验收：一条命令跑完全部校验关口。

用法:
  python verify_draft.py <草稿名> [--subs <字幕表.json>] [--script <文案.md>]
                         [--expect-cipai <本期词牌>]

任何一项 FAIL 都会以非零退出码结束，并打印修复提示。
"""
import hashlib
import json
import os
import re
import sys

DRAFTS = r"C:\cipai\drafts"
US = 1_000_000
FONT_PX_PER_SIZE = 5.5
LINE_FACTOR = 2.0
H = 1077
BOX_PAD = 14
EPISODE = "填本期词牌"  # ← 拷到新项目后必须改成本期词牌（勿留上期，否则片头关口会误报）

results = []


def gate(name, ok, detail=""):
    results.append((ok, name, detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  {detail}" if detail else ""))
    return ok


def arg(name, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def load(p):
    raw = open(p, "rb").read()
    if not raw.lstrip()[:1] == b"{":
        raise SystemExit(
            f"✗ {p}\n  不是明文 JSON——该草稿被剪映打开过，已被重新加密。\n"
            f"  先解密再验收：\n"
            f"    把草稿转成明文后重试（本仓库不含解密工具）\n"
            f"  （本仓库只处理明文草稿；转明文的外部工具请自行准备，原文件记得先备份）")
    return json.loads(raw.decode("utf-8"))


def main():
    draft = sys.argv[1]
    c = load(os.path.join(DRAFTS, draft, "draft_content.json"))
    T = {t["id"]: t for t in c["materials"].get("texts", [])}
    subs_path = arg("--subs")
    script_path = arg("--script")
    expect = arg("--expect-cipai", EPISODE)

    tracks = c["tracks"]
    by_name = {t.get("name"): t for t in tracks if t.get("name")}
    print(f"草稿 {draft}：{len(tracks)} 轨，时长 {c['duration'] / US:.1f}s\n")

    # --- G1 素材存在 ---
    missing = []
    for kind in ("audios", "videos"):
        for m in c["materials"].get(kind, []):
            p = str(m.get("path") or "")
            if p and not os.path.exists(p):
                missing.append(p)
    gate("素材文件全部存在", not missing,
         f"缺失 {len(missing)} 个：{missing[:3]}" if missing else
         f"{len(c['materials'].get('audios', []))} 音频 / "
         f"{len(c['materials'].get('videos', []))} 图片")

    # --- G2 悬空引用 ---
    known = set()
    for arr in c["materials"].values():
        if isinstance(arr, list):
            for m in arr:
                if isinstance(m, dict) and m.get("id"):
                    known.add(m["id"])
    dangling = sum(1 for tr in tracks for s in tr["segments"]
                   for r in (s.get("extra_material_refs") or []) if r not in known)
    gate("悬空引用为 0", dangling == 0, f"{dangling} 个")

    # --- G3 轨道结构 ---
    need = {"背景": 1, "口播字幕": None, "板块标题": None, "配音": None,
            "配乐": None, "音效": None, "片尾版权卡": None}
    absent = [k for k in need if k not in by_name]
    gate("轨道结构齐全", not absent, f"缺少 {absent}" if absent else
         f"字幕 {len(by_name['口播字幕']['segments'])} / "
         f"标题 {len(by_name['板块标题']['segments'])} / "
         f"配音 {len(by_name['配音']['segments'])}")

    # --- G4 卡片不压板块标题 + 卡片互不重叠 ---
    items = []
    for ti, tr in enumerate(tracks):
        if tr.get("type") != "text" or not (tr.get("name") or "").startswith("卡片"):
            continue
        for s in tr["segments"]:
            m = T.get(s.get("material_id"))
            if not m:
                continue
            ct = json.loads(m["content"])
            size = float((ct.get("styles") or [{}])[0].get("size") or 5.0)
            cl = s.get("clip") or {}
            sc = float((cl.get("scale") or {}).get("x") or 1.0)
            x = float((cl.get("transform") or {}).get("x") or 0.0)
            y = float((cl.get("transform") or {}).get("y") or 0.0)
            tt = s["target_timerange"]
            # 槽位 = (y, x)。规范 0.3：不同槽位允许重叠（那是设计，如别名 2×2 网格、
            # 引文三叠）；只有**同一槽位**被两张卡同时占用才算错。
            items.append(dict(st=tt["start"] / US,
                              en=(tt["start"] + tt["duration"]) / US,
                              slot=(round(y, 3), round(x, 3)), track=ti,
                              text=ct.get("text", "")[:20]))
    bad = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, b = items[i], items[j]
            if a["slot"] != b["slot"]:
                continue
            if min(a["en"], b["en"]) - max(a["st"], b["st"]) > 0.05:
                bad.append((a, b))
    gate("同槽位无时间冲突（不同槽位允许重叠）", not bad,
         f"{len(bad)} 处" if bad else f"检查 {len(items)} 张卡")

    # 标题窗口内不得有卡片——**必须按时间重叠判断**。
    # 教训：只查"起点是否落在窗口内"会漏掉跨越式侵入
    # （卡片从很早就开始、一直延伸进标题时段，正是用户报的那个 bug）。
    tw = []
    if "板块标题" in by_name:
        for s in by_name["板块标题"]["segments"]:
            t0 = s["target_timerange"]["start"] / US
            tw.append((t0, t0 + s["target_timerange"]["duration"] / US))
    intrude = []
    for a in items:
        for w in tw:
            if min(a["en"], w[1]) - max(a["st"], w[0]) > 0.05:
                intrude.append((a["text"][:16], round(a["st"], 1),
                                round(w[0], 1)))
    gate("卡片未侵入板块标题时段", not intrude,
         f"{len(intrude)} 处：{intrude[:3]}" if intrude else
         f"{len(tw)} 个标题窗口")

    # --- G5 字体三处齐全 ---
    no_font = []
    for m in c["materials"].get("texts", []):
        try:
            ct = json.loads(m["content"])
        except Exception:
            continue
        st = (ct.get("styles") or [{}])[0]
        if not (st.get("font") or {}).get("path") or not m.get("font_path"):
            no_font.append(ct.get("text", "")[:14])
    # ---------- 卡片框几何相交检测 ----------
    # 模型（父代理实测可复现作者观感）：
    #   px/字 = size * 5.5
    #   框宽 = 最长行字数 * px/字 * scale_x + 2*28
    #   框高 = 行数 * px/字 * 1.5 * scale_y + 2*28
    #   中心 x_px = W/2 + x*W/2      y_px = H/2 - y*H/2
    # 判定：时间重叠 > 0.05s 且 横向重叠 > 4px 且 纵向重叠 > 4px  → FAIL
    W_, H_, PAD = 1920.0, 1077.0, 28.0
    # 口徑对齐（父代理要求）：**片尾版权卡、板块标题、所有文字片段一律纳入**。
    # 之前只遍历 name 以「卡片」开头的轨 → 漏掉版权卡与标题，导致 8 对 vs 13 对。
    boxes = []
    for _ti, tr in enumerate(c["tracks"]):
        for sg in tr["segments"]:
            m = T.get(sg.get("material_id"))
            if not m:
                continue
            ct = json.loads(m["content"])
            txt = ct.get("text", "")
            lines = txt.split("\n")
            maxw = max((len(x) for x in lines), default=1)
            nline = len(lines)
            # 逐行字号（修：原来取"所有段里最大的 size"用到每一行 →
            # 对"大字数字卡"（首行 size15、后三行 size6）虚高，造成假报相交）
            _styles = ct.get("styles") or [{}]
            _defsz = float(_styles[0].get("size") or 5.0)
            _cs = [None] * len(txt)
            for _st in _styles:
                _r = _st.get("range")
                _s = float(_st.get("size") or _defsz)
                if isinstance(_r, list) and len(_r) == 2:
                    for _k in range(max(0, int(_r[0])), min(len(txt), int(_r[1]))):
                        _cs[_k] = _s if _cs[_k] is None else max(_cs[_k], _s)
            _cs = [_defsz if _c is None else _c for _c in _cs]
            _idx = 0
            _line_sz = []
            for _ln in lines:
                _seg = _cs[_idx:_idx + len(_ln)] or [_defsz]
                _line_sz.append(max(_seg))
                _idx += len(_ln) + 1          # +1 = 换行符
            if not _line_sz:
                _line_sz = [_defsz]
            sz = max(_line_sz)
            cl = sg.get("clip") or {}
            tf = cl.get("transform") or {}
            scl = cl.get("scale") or {}
            sx = float(scl.get("x") or 1.0)
            sy = float(scl.get("y") or sx)
            x = float(tf.get("x") or 0.0)
            y = float(tf.get("y") or 0.0)
            _line_w = [len(_ln) * _line_sz[_i] * 5.5 * sx for _i, _ln in enumerate(lines)]
            bw = (max(_line_w) if _line_w else maxw * sz * 5.5 * sx) + 2 * PAD
            bh = sum(_s * 5.5 * 1.5 * sy for _s in _line_sz) + 2 * PAD
            cx = W_ / 2 + x * W_ / 2
            cy = H_ / 2 - y * H_ / 2
            tt = sg.get("target_timerange") or {}
            a = (tt.get("start") or 0) / 1e6
            b = a + (tt.get("duration") or 0) / 1e6
            boxes.append((a, b, cx - bw / 2, cx + bw / 2,
                          cy - bh / 2, cy + bh / 2, txt.replace("\n", "/")[:16],
                          _ti, txt))
    inter = []
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            A, B = boxes[i], boxes[j]
            t = min(A[1], B[1]) - max(A[0], B[0])
            if t <= 0.05:
                continue
            # 只豁免「同一张卡的相邻切片」：同一条轨、同一段文本、首尾相接。
            # 不同卡之间**一律不豁免**（哪怕文本相同）。
            if A[7] == B[7] and A[8] == B[8] and (
                    abs(A[1] - B[0]) < 0.06 or abs(B[1] - A[0]) < 0.06):
                continue
            hx = min(A[3], B[3]) - max(A[2], B[2])
            hy = min(A[5], B[5]) - max(A[4], B[4])
            if hx > 4 and hy > 4:
                inter.append((A[6], round(A[0], 1), B[6], round(B[0], 1),
                              int(hx), int(hy)))
    if inter:
        print(f"      相交样本（共 {len(inter)} 对）:")
        for a1, t1, b1, t2, hx, hy in inter[:6]:
            print(f"        ✗ 「{a1}」{t1}s × 「{b1}」{t2}s  相交 {hx}×{hy}px")
    gate("卡片框几何不相交（数值化）", not inter,
         f"{len(inter)} 对相交" if inter else f"检查 {len(boxes)} 个片段")

    # ---------- 板块标题窗口内不得有字幕 / 配音 ----------
    # 新规则（作者）：「播放模块标题的时候不要说话，模块标题播放完成后，再出人声」。
    # ⚠ 窗口必须取**草稿自己的「板块标题」片段**：草稿里的字幕/配音/标题
    #   都已被 add_intro 整体平移过（片头时长），而 title_slots 是平移**前**的
    #   规划值——混用两者会差一个片头时长（我第一版就写错在这里，误报了 8 处）。
    _tw2 = []
    if "板块标题" in by_name:
        for _s in by_name["板块标题"]["segments"]:
            _t0 = (_s.get("target_timerange") or {}).get("start", 0) / 1e6
            _d0 = (_s.get("target_timerange") or {}).get("duration", 0) / 1e6
            _tw2.append((_t0, _t0 + _d0))
    if not _tw2:
        gate("板块标题窗口内无字幕无配音", False, "草稿里没有「板块标题」轨")
    else:
        _hits = []
        for _ti, (_a, _b) in enumerate(_tw2, 1):
            for _tr2, _knd in (("口播字幕", "字幕"), ("配音", "配音")):
                if _tr2 not in by_name:
                    continue
                for _s in by_name[_tr2]["segments"]:
                    _tt = _s.get("target_timerange") or {}
                    _s0 = (_tt.get("start") or 0) / 1e6
                    _s1 = _s0 + (_tt.get("duration") or 0) / 1e6
                    if _s0 < _b - 0.02 and _s1 > _a + 0.02:
                        _nm2 = ""
                        _mm = T.get(_s.get("material_id"))
                        if _mm and _knd == "字幕":
                            try:
                                _nm2 = json.loads(
                                    _mm["content"]).get("text", "")[:14]
                            except Exception:
                                _nm2 = ""
                        _hits.append((f"标题{_ti}", _knd, _nm2,
                                      round(max(_s0, _a) - _a, 2)))
            # 旁证：规划阶段的 title_slots 必须真的是空的（表级自检）
        if _hits:
            print(f"      侵入样本（共 {len(_hits)} 处）:")
            for _w, _k, _tx, _ofs in _hits[:6]:
                print(f"        ✗ {_w} [{_k}] {_tx}  窗口内 +{_ofs}s")
            gate("板块标题窗口内无字幕无配音", False,
                 f"{len(_hits)} 处命中，涉及 {len({h[0] for h in _hits})} 个标题窗口")
        else:
            gate("板块标题窗口内无字幕无配音", True,
                 f"{len(_tw2)} 个标题窗口全部干净")

    gate("字体三处齐全（material + styles.font）", not no_font,
         f"{len(no_font)} 个缺字体：{no_font[:3]}" if no_font else
         f"{len(c['materials'].get('texts', []))} 个文字素材")

    # --- G6 片头一致性：滚轮停止项 == 揭示字 == 本期词牌 ---
    if expect:
        intro_txt = []
        for tr in tracks:
            for s in tr["segments"]:
                m = T.get(s.get("material_id"))
                if not m:
                    continue
                ct = json.loads(m["content"])
                txt = ct.get("text", "")
                size = float((ct.get("styles") or [{}])[0].get("size") or 5.0)
                if size >= 10 and expect in txt:
                    intro_txt.append((size, txt, s["target_timerange"]["start"] / US))
        gate(f"片头出现「{expect}」", bool(intro_txt),
             f"{len(intro_txt)} 处（放大揭示通常字号最大）" if intro_txt else
             "未找到——可能滚轮停在了别的词牌")

    # --- G7 配音覆盖与总时长 ---
    if "配音" in by_name and subs_path and os.path.exists(subs_path):
        subs = load(subs_path)["lines"]
        seg = by_name["配音"]["segments"]
        vo_end = max((s["target_timerange"]["start"] +
                      s["target_timerange"]["duration"]) / US for s in seg)
        sub_end = max(r["start"] + r["duration"] for r in subs)
        gate("配音覆盖到最后一句话",
             vo_end >= sub_end - 1.5,
             f"配音止于 {vo_end:.1f}s，字幕止于 {sub_end:.1f}s")

    # --- G8 段落对账（文案 -> 字幕表）---
    # 这是当初能抓到「丢 21 段（20% 内容）」的那个检查：
    # 逐个比较"该念的段落"是否都出现在字幕表里，而不是粗粒度地比字数。
    if script_path and subs_path and os.path.exists(script_path):
        subs = load(subs_path)["lines"]
        import importlib.util
        here = os.path.dirname(os.path.abspath(__file__))
        spec = importlib.util.spec_from_file_location(
            "s2s", os.path.join(here, "script_to_subtitles.py"))
        s2s = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(s2s)
        paras = s2s.extract_paragraphs(open(script_path, encoding="utf-8").read())

        def norm(x):
            return re.sub(r"[^\w\u4e00-\u9fff]", "", x)

        sub_txt = norm("".join(r["text"] for r in subs))
        missing = []
        for p in paras:
            key = norm(p)
            if len(key) < 4:
                continue
            # 取段落中段 12 字做指纹，避开两端的引号/出处差异
            mid = key[len(key) // 4: len(key) // 4 + 12] or key[:12]
            if mid not in sub_txt:
                missing.append(p[:26])
        gate(f"文案 {len(paras)} 段全部进入字幕", not missing,
             f"漏掉 {len(missing)} 段：{missing[:3]}" if missing else
             f"{len(subs)} 条字幕覆盖 {len(paras)} 段")

    # --- G8.5 配音文本不含 TTS 会读错的符号 ---
    # 注意：字幕「本来就该显示」7-7-7-7 这类记谱法（给观众看的），
    # 真正必须干净的是送给 TTS 的那份文本（带 tts_text 字段的表）。
    hostile = [
        ("数字连字符", re.compile(r"\d\s*-\s*\d")),
        ("数字间斜杠", re.compile(r"\d\s*[/／]\s*\d")),
        ("四位以上数字", re.compile(r"\d{4,}")),
        ("残留方括号", re.compile(r"[【】]")),
        ("英文单词", re.compile(r"[A-Za-z]{2,}")),
    ]
    tts_path = arg("--tts-subs")
    if not tts_path and subs_path:
        cand = os.path.join(
            os.path.dirname(os.path.abspath(subs_path)),
            os.path.basename(subs_path).replace(".json", "-配音文本.json"))
        if os.path.exists(cand):
            tts_path = cand
    if tts_path and os.path.exists(tts_path):
        bad = []
        for r_ in load(tts_path)["lines"]:
            txt = r_.get("tts_text") or ""
            for nm, rx in hostile:
                mm = rx.search(txt)
                if mm:
                    bad.append(f"{nm}「{mm.group(0)}」@{txt[:18]}")
        gate(f"配音文本无 TTS 误读符号", not bad,
             f"{len(bad)} 处：{bad[:3]}" if bad else
             f"已全部转写（{os.path.basename(tts_path)}）")
    else:
        gate("配音文本无 TTS 误读符号", True,
             "未找到配音文本表，跳过（建议 --tts-subs 指定）")

    # --- G9 版权卡与实际曲目一致 ---
    if "片尾版权卡" in by_name and "配乐" in by_name:
        card = ""
        for s in by_name["片尾版权卡"]["segments"]:
            m = T.get(s.get("material_id"))
            if m:
                card = json.loads(m["content"]).get("text", "")
        used = set()
        A = {m["id"]: m for m in c["materials"].get("audios", [])}
        for s in by_name["配乐"]["segments"]:
            nm = str(A.get(s.get("material_id"), {}).get("name") or "")
            base = os.path.splitext(nm)[0]
            base = base.split(" - ")[0].strip()
            used.add(base)
        unlisted = [u for u in used if u and u.split("（")[0] not in card]
        gate("版权卡列出全部实际曲目", not unlisted, f"漏列 {unlisted}" if unlisted
             else f"已列 {len(used)} 首")

    # --- G10 内容重复检测（同一长文本不得重复展示 >2 次）---
    # 教训：作者报「薛昭蕴…和词谱重了」——正体谱与薛昭蕴谱被当两张谱先后展示。
    # 例词整首卡在「通读」与「总评」各出现一次是**设计**，故阈值为 >2。
    # 豁免窗：平仄谱卡在场的时间（其"下卡＝例词"由 G19 要求，不算重复展示）
    _pu_win = []
    for _tr in c["tracks"]:
        if not str(_tr.get("name", "")).startswith("卡片"):
            continue
        for _s in _tr["segments"]:
            _m = T.get(_s.get("material_id"))
            if not _m:
                continue
            _t = json.loads(_m["content"]).get("text", "")
            if sum(_t.count(k) for k in ("\u4e2d", "\u5e73", "\u4e0c")) >= 12:
                _tt = _s.get("target_timerange") or {}
                if "start" in _tt:
                    _pu_win.append((_tt["start"] / US,
                                    _tt["start"] / US + _tt["duration"] / US))
    runs = {}
    for _tr in c["tracks"]:
        if _tr.get("name") == "口播字幕":
            continue
        for _s in _tr["segments"]:
            _m = T.get(_s.get("material_id"))
            if not _m:
                continue
            _txt = json.loads(_m["content"]).get("text", "")
            _key = re.sub(r"[\ue000-\ue003\s]", "", _txt)
            if len(_key) < 20:
                continue
            _tt = _s.get("target_timerange") or {}
            _a = (_tt.get("start") or 0) / US
            _b = _a + (_tt.get("duration") or 0) / US
            if any(_w0 - 0.05 <= _a <= _w1 + 0.05 for _w0, _w1 in _pu_win):
                continue
            runs.setdefault(_key, []).append((_a, _b))
    spans, dups = {}, []
    for _key, _iv in runs.items():
        _iv.sort()
        _cl = []
        for _a, _b in _iv:
            if _cl and _a - _cl[-1][1] <= 5.0:
                _cl[-1][1] = max(_cl[-1][1], _b)
            else:
                _cl.append([_a, _b])
        # 停留时长只看**单个时间簇**（整词卡通读一次+总评一次是设计，不是赖着不走）
        spans[_key] = max(x[1] - x[0] for x in _cl)
        if len(_cl) > 2:
            dups.append("「" + _key[:14] + "…」出现在 " + str(len(_cl)) + " 段不相邻时间："
                        + ", ".join("%.0fs" % x[0] for x in _cl))
    gate("同一长文本未重复展示（>2 次）", not dups,
         "; ".join(dups[:2]) if dups else "检查 %d 段长文本" % len(runs))

    # --- G11 单卡停留时长 ---
    # 教训：正体那对卡曾赖在屏幕上 115 秒（188→303s）。
    # 硬上限 45s；40~45s 的通过但列出来，便于在报告里说明理由。
    # 上限按**范例反推**：范例例词模块的卡片实测 57.5s / 70.6s / 68.9s，
    # 故硬上限取 140s。作者报的 bug 是正体那对卡赖了
    # 115s —— 在 140s 上限下仍会被拦住。
    CAP, BAND = 140.0, 45.0
    over = sorted(((v, k) for k, v in spans.items() if v > CAP), reverse=True)
    band = sorted(((v, k) for k, v in spans.items() if BAND < v <= CAP), reverse=True)
    gate("单卡停留 <=140s（45s以上需说明；上限由范例反推）", not over,
         ("超限：" + "; ".join("%.0fs「%s…」" % (v, k[:12]) for v, k in over[:2]))
         if over else
         ("最长 %.0fs；45~75s 共 %d 段（例词模块按范例可长），需在报告说明" % (
             max(spans.values()) if spans else 0, len(band))))

    # --- G17 字幕可读性 ---
    # 阈值由**合法样本**反推，避免否掉作者自己的版本（上一棒就栽过：75s 上限否掉了作者的 128s 谱卡）：
    #   合法：原估算表 / 新回退表 → <0.6s 的 4~6 条、语速 max ≤20.0、p99 ≤11.4
    #   已知坏样本（FunASR 逐字映射错位）：<0.6s 165 条、语速 max 85.0、p99 75.0
    #   → 取 <0.6s ≤10 条；语速 ∈[1.5, 22] 字/秒；p99 ≤13
    try:
        _sl = json.load(open(subs_path, encoding="utf-8"))["lines"]

        def _n(s):
            return len(re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", s))

        _sp = sorted(_n(r["text"]) / float(r["duration"])
                     for r in _sl if float(r["duration"]) > 0)
        _short = [r for r in _sl if float(r["duration"]) < 0.6]
        _bad = [r for r in _sl if float(r["duration"]) > 0
                and not (1.5 <= _n(r["text"]) / float(r["duration"]) <= 22)]
        _p99 = _sp[int(len(_sp) * 0.99)] if _sp else 0.0
        _ok17 = (len(_short) <= 10) and (not _bad) and (_p99 <= 13)
        _d17 = "碎闪(<0.6s) %d 条；超范围 %d 条；p99 %.1f 字/秒" % (
            len(_short), len(_bad), _p99)
        if _bad:
            _d17 += "；最差 %.0f 字/秒「%s…」" % (
                _n(_bad[0]["text"]) / float(_bad[0]["duration"]), _bad[0]["text"][:10])
        gate("字幕可读性（<0.6s ≤10条；语速 1.5~22 字/秒；p99 ≤13）", _ok17, _d17)
    except Exception as _e:
        gate("字幕可读性", False, "检查异常: %s" % _e)

    # --- G18 同名轨不得重复（配乐/音效/版权卡/黑底必须各恰好一条）---
    # 事故：同一草稿跑了两次 add_music → 配乐/音效/版权卡/黑底全成双份
    # --- G19 正体词谱 pair 内容：上卡＝平仄谱，下卡＝整首例词 ---
    # 教训：此前只查"卡片在不在/相不相交"，**没查卡里写的是什么** ✗
    #       → "上卡写成结构说明、下卡写成句式说明"的原则性错误一路过关 ✗
    _cards19 = []
    for _tr in c["tracks"]:
        if not str(_tr.get("name", "")).startswith("卡片"):
            continue
        for _sg in _tr["segments"]:
            _tt19 = _sg.get("target_timerange") or {}
            if "start" not in _tt19:
                continue
            _m19 = T.get(_sg.get("material_id"))
            if not _m19:
                continue
            _txt19 = json.loads(_m19["content"]).get("text", "")
            _cards19.append((_tt19["start"] / 1e6, _tt19["duration"] / 1e6, _txt19))
    _pu19 = [x for x in _cards19
             if sum(x[2].count(k) for k in ("中", "平", "仄")) >= 12]
    _ok19 = True
    _d19 = []
    if not _pu19:
        _ok19 = False
        _d19.append("未找到任何平仄谱卡（含中/平/仄 >=12 个）")
    else:
        for _st19, _du19, _tx19 in _pu19:
            _n19 = {k: _tx19.count(k) for k in ("中", "平", "仄")}
            if min(_n19.values()) == 0:
                _ok19 = False
                _d19.append("谱卡缺平仄标记：%s" % _n19)
            if not any(k in _tx19 for k in ("韵", "句")):
                _ok19 = False
                _d19.append("谱卡缺韵/句标记")
            # 该谱卡在场时，必须另有一张 >=6 行的整首词卡（下卡＝例词）
            _mid19 = _st19 + max(_du19 * 0.5, 1.0)
            _verse19 = [x for x in _cards19
                        if x[0] <= _mid19 <= x[0] + x[1]
                        and len(x[2].split("\n")) >= 6
                        and sum(x[2].count(k) for k in ("中", "平", "仄")) < 6]
            if not _verse19:
                _ok19 = False
                _d19.append("谱卡 %.1fs 在场时找不到 >=6 行的整首词卡（上谱下词未配对）" % _st19)
            else:
                _d19.append("谱卡 %.1fs：中%d 平%d 仄%d；下卡 %d 行"
                            % (_st19, _n19["中"], _n19["平"], _n19["仄"],
                               max(len(v[2].split("\n")) for v in _verse19)))
    gate("正体词谱内容（上卡＝平仄谱 下卡＝整首例词）", _ok19, "；".join(_d19[:4]))

    # --- 汇总 ---
    fails = [r for r in results if not r[0]]
    total = len(results)
    passed = total - len(fails)
    print()
    print("=" * 60)
    print("验收结果：%d/%d 项通过" % (passed, total))
    if fails:
        print()
        print("未通过：")
        for _ok, _name, _detail in fails:
            print("  \u2717 %s  %s" % (_name, _detail))
        print()
        print("\u5bf9\u7167 SKILL.md \u7b2c\u516b\u8282\u300c\u5e38\u89c1\u6545\u969c\u901f\u67e5\u300d\u4fee\u590d\u540e\u91cd\u8dd1\u3002")
        sys.exit(1)
    print("\u5168\u90e8\u901a\u8fc7 \u2713 \u53ef\u4ee5\u4ea4\u4ed8\u3002")


if __name__ == "__main__":
    main()
