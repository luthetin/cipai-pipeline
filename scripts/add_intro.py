"""把「滚轮片头」（来自 3月8日 (1)）整体搬进目标草稿，并生成新草稿。

做法：
  * 复制片头的全部轨道（11 个词牌名滚轮 + 贴纸 + 揭示文字 + 特效 + 音效）
  * 片头原背景图已丢失 -> 丢弃片头的 video 轨，把我们自己的背景图从 0 秒铺到全片
  * 目标草稿的原有内容整体后移 intro_dur 秒
  * 揭示文字由「雨霖铃」改为「浣溪沙」

用法:
  python add_intro.py <源草稿名> <新草稿名> [intro_dur秒]
"""
import copy
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DRAFTS = os.environ.get("JY_DRAFTS") or r"C:\cipai\drafts"
# 片头模板是共享资产（解密后的「3月8日 (1)」），各期项目共用，不要随项目复制
INTRO_JSON = (r"C:\cipai\workspace\decrypted"
              r"\3月8日 (1)\draft_content.json")
US = 1_000_000

REVEAL_NEW_TEXT = "浣溪沙"          # 揭示文字改成我们这期的词牌
DROP_INTRO_VIDEO_TRACK = True        # 片头原背景图丢失，丢弃它的 video 轨


def load_plain(path):
    raw = open(path, "rb").read(4)
    if not raw.startswith(b"{"):
        raise SystemExit(f"错误：{path} 不是明文（可能被剪映重写过）。"
                         f"请先用 build_cipai_draft.py 重新生成源草稿。")
    return json.load(open(path, encoding="utf-8"))


def main():
    src_name = sys.argv[1]
    dst_name = sys.argv[2]
    intro_dur = float(sys.argv[3]) if len(sys.argv) > 3 else 8.6
    off = int(intro_dur * US)

    src_dir = os.path.join(DRAFTS, src_name)
    dst_dir = os.path.join(DRAFTS, dst_name)
    if os.path.exists(dst_dir):
        raise SystemExit(f"目标草稿已存在：{dst_dir}")

    dst = load_plain(os.path.join(src_dir, "draft_content.json"))
    intro = load_plain(INTRO_JSON)

    # ---------- 1. 目标原有内容整体后移 ----------
    shifted = 0
    for tr in dst["tracks"]:
        for s in tr.get("segments", []):
            tt = s.get("target_timerange")
            if tt and "start" in tt:
                tt["start"] += off
                shifted += 1
    # 背景轨单独处理：从 0 开始覆盖全片（含片头）
    bg_track = next((t for t in dst["tracks"]
                     if t.get("type") == "video"), None)
    if bg_track and bg_track["segments"]:
        seg = bg_track["segments"][0]
        total = dst["duration"] + off
        seg["target_timerange"] = {"start": 0, "duration": total}
    dst["duration"] = dst["duration"] + off
    print(f"目标内容后移 {intro_dur}s，共 {shifted} 段；背景轨改为 0 → "
          f"{dst['duration'] / US:.1f}s")

    # ---------- 2. 合并片头素材 ----------
    added = {}
    for key, arr in intro.get("materials", {}).items():
        if not isinstance(arr, list) or not arr:
            continue
        have = {m.get("id") for m in dst["materials"].setdefault(key, [])
                if isinstance(m, dict)}
        n = 0
        for m in arr:
            if isinstance(m, dict) and m.get("id") not in have:
                dst["materials"][key].append(copy.deepcopy(m))
                n += 1
        if n:
            added[key] = n
    print("合并片头素材:", added)

    # ---------- 3. 追加片头轨道 ----------
    skip = set()
    if DROP_INTRO_VIDEO_TRACK:
        skip = {i for i, t in enumerate(intro["tracks"]) if t.get("type") == "video"}
    n_tr = n_seg = 0
    for i, tr in enumerate(intro["tracks"]):
        if i in skip:
            continue
        dst["tracks"].append(copy.deepcopy(tr))
        n_tr += 1
        n_seg += len(tr.get("segments", []))
    print(f"追加片头轨道 {n_tr} 条 / {n_seg} 段"
          f"（跳过 video 轨 {len(skip)} 条：原背景图丢失）")

    # ---------- 4. 让滚轮停下的那一项 = 本期词牌，并与放大字一致 ----------
    texts = {t["id"]: t for t in dst["materials"]["texts"]}

    def get_text(t):
        try:
            return json.loads(t["content"]).get("text", "")
        except Exception:
            return ""

    def set_text(t, new):
        content = json.loads(t["content"])
        content["text"] = new
        for st in content.get("styles", []):
            st["range"] = [0, len(new)]
        t["content"] = json.dumps(content, ensure_ascii=False,
                                  separators=(",", ":"))

    # 放大揭示字（白色、字号>=10）—— 只在片头自己的素材里找，
    # 否则会误伤正片里的板块标题（也是白色、字号15）
    intro_ids = {t.get("id") for t in intro["materials"].get("texts", [])}
    reveals = []
    for t in texts.values():
        if t.get("id") not in intro_ids:
            continue
        ct = json.loads(t["content"])
        size = (ct.get("styles") or [{}])[0].get("size")
        if str(t.get("text_color", "")).upper() == "#FFFFFF" and (size or 0) >= 10:
            reveals.append(t)

    # 滚轮项：片头 text 轨、字号 5 的那些
    wheel = []
    for tr in intro["tracks"]:
        if tr.get("type") != "text":
            continue
        for s in tr["segments"]:
            t = texts.get(s.get("material_id"))
            if not t:
                continue
            size = (json.loads(t["content"]).get("styles") or [{}])[0].get("size")
            if size != 5:
                continue
            x = (s.get("clip") or {}).get("transform", {}).get("x", 0.0)
            wheel.append((abs(x), x, t))
    wheel.sort(key=lambda w: w[0])

    if wheel:
        landing = wheel[0][2]
        old_landing = get_text(landing)
        others = [w[2] for w in wheel[1:] if get_text(w[2]) == REVEAL_NEW_TEXT]
        set_text(landing, REVEAL_NEW_TEXT)
        for o in others:                      # 避免滚轮里出现两个同名
            set_text(o, old_landing)
        print(f"滚轮停下的那一项：{old_landing!r} -> {REVEAL_NEW_TEXT!r}"
              f"（位置 x={wheel[0][1]:.3f}）")
        if others:
            print(f"  原「{REVEAL_NEW_TEXT}」项改为 {old_landing!r}，"
                  f"保持 11 项不重复")

    for t in reveals:
        set_text(t, REVEAL_NEW_TEXT)
    print(f"放大揭示字改为「{REVEAL_NEW_TEXT}」: {len(reveals)} 个素材")

    # 图形/文字相交修法：滚轮停下的那一项与放大揭示字都在 y=0、文本同为词牌名，
    # 实测时间重叠 0.5s（0.0+4.9 与 4.4+4.2）→ 几何关口报 252x154px 相交。
    # 修法：把滚轮项的片段**收在揭示字开始之前**。
    if wheel:
        _rids = {r["id"] for r in reveals}
        _rev_st = sorted(
            (sg.get("target_timerange") or {}).get("start", 0) / 1e6
            for tr in dst["tracks"] for sg in tr["segments"]
            if sg.get("material_id") in _rids)
        _lid = landing["id"]
        for tr in dst["tracks"]:
            for sg in tr["segments"]:
                if sg.get("material_id") != _lid:
                    continue
                _tt = sg.get("target_timerange") or {}
                _a = _tt.get("start", 0) / 1e6
                _b = _a + _tt.get("duration", 0) / 1e6
                for _rs in _rev_st:
                    if _a < _rs < _b:
                        _tt["duration"] = int((_rs - _a) * 1e6)
                        print(f"  滚轮项与揭示字不能同框：收到 "
                              f"{_a:.1f}->{_rs:.1f}s")
                        break

    # 片头文字也统一加粗（范例全库文字均为 bold_width=0.008）
    n_bold = 0
    for t in texts.values():
        t["bold_width"] = 0.008
        try:
            content = json.loads(t["content"])
            for st in content.get("styles", []):
                st["bold"] = True
            t["content"] = json.dumps(content, ensure_ascii=False,
                                      separators=(",", ":"))
            n_bold += 1
        except Exception:
            pass
    print(f"片头文字加粗: {n_bold} 个素材")

    # ---------- 4.5 清理：未被引用且文件已丢失的素材 ----------
    # 片头模板的原背景图早已丢失（其 video 轨已丢弃），但素材还挂在表里。
    # 不清掉会导致验收报「素材缺失」，也可能在剪映里弹出媒体丢失提示。
    used = set()
    for tr in dst["tracks"]:
        for s in tr["segments"]:
            if s.get("material_id"):
                used.add(s["material_id"])
            for r in (s.get("extra_material_refs") or []):
                used.add(r)
    removed = 0
    for kind in ("videos", "audios"):
        arr = dst["materials"].get(kind) or []
        kept = []
        for m in arr:
            path = str(m.get("path") or "")
            if m.get("id") not in used and path and not os.path.exists(path):
                print(f"  移除未引用且已丢失的素材: {os.path.basename(path)}")
                removed += 1
                continue
            kept.append(m)
        dst["materials"][kind] = kept
    if removed:
        print(f"  共清理 {removed} 个")

    # ---------- 5. 落盘 ----------
    os.makedirs(dst_dir, exist_ok=True)
    shutil.copy2(os.path.join(src_dir, "draft_meta_info.json"),
                 os.path.join(dst_dir, "draft_meta_info.json"))
    out = os.path.join(dst_dir, "draft_content.json")
    json.dump(dst, open(out, "w", encoding="utf-8"),
              ensure_ascii=False, separators=(",", ":"))
    print(f"\n新草稿: {dst_dir}")
    print(f"  时长 {dst['duration'] / US:.1f}s  轨道 {len(dst['tracks'])} 条")
    print(f"  文件 {os.path.getsize(out)} 字节")
    nonempty = {k: len(v) for k, v in dst["materials"].items()
                if isinstance(v, list) and v}
    print(f"  非空素材: {nonempty}")


if __name__ == "__main__":
    main()
