"""把配乐方案写进草稿：BGM 轨 + 音效轨 + 片尾版权卡。

方案来源：《浣溪沙-配乐方案.md》（规则由作者《水调歌头》范例实测反推）
  BGM 音量 0.03~0.13；SFX 0.25；「呼」与板块标题同时开始；片尾 5.4s 版权卡。

用法:
  python add_music.py <草稿名> [--shift 8.6] [--vol-scale 1.0]
"""
import json
import os
import sys
import uuid

DRAFTS = os.environ.get("JY_DRAFTS") or r"C:\cipai\drafts"
US = 1_000_000
DOWN = r"C:/cipai/downloads"
CACHE = ("C:/cipai/jycache/"
         "music")
FONT_CARD = "C:/Windows/Fonts/STKAITI.TTF"

SFX_HU = f"{CACHE}/249bf13f91735789e519cd940682ff6d.mp3"    # 「呼」转场
SFX_PO = f"{CACHE}/95057664ca36a3dff21467f523e3b266.mp3"    # 啵
SFX_SHUA = f"{CACHE}/8c73a5c20941fd34f95cee992919a1fe.mp3"  # 唰

# BGM 曲目顺序（按板块边界自动分配，不再写死时间）
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BGM_POOL_JSON = os.path.join(ROOT, "music_pool.json")
# 每期从曲库按「情绪类别 + 词牌名轮换」挑曲，避免每期都用同五首
import hashlib as _hl
import json as _json
def _pick_music(need=5):
    """只从「已验证纯音乐」取曲；按词牌名偏移轮换顺序。
    宁可重复使用，也绝不误用未经确认的曲子（曾误用有人声的《星月原野》）。"""
    pool = _json.load(open(BGM_POOL_JSON, encoding="utf-8"))
    ep = os.path.basename(ROOT)
    off = int(_hl.md5(ep.encode("utf-8")).hexdigest()[:6], 16)
    ok = [x for x in pool.get("已验证纯音乐", [])
          if os.path.exists(os.path.join(DOWN, x))]
    if not ok:
        print("  ⚠ 曲池为空，跳过配乐")
        return []
    picks = [ok[(off + i) % len(ok)] for i in range(need)]
    seen, uniq = set(), []
    for x in picks:
        if x not in seen:
            seen.add(x)
            uniq.append(x)
    print(f"  本期配乐（词牌偏移 {off % 997}，均来自已验证纯音乐）：")
    for x in uniq:
        print(f"    {x}")
    return uniq


BGM_ORDER = None   # 运行时由 _pick_music() 决定
BGM_VOL = [0.03, 0.03, 0.03, 0.13, 0.06]

HU_DUR, HU_VOL = 3.1, 0.25

CREDIT_ = None   # 占位，实际在 main 里按板块时间生成

def _credit_text(picks):
    """片尾版权卡：必须与实际使用的曲目一致（G9 会校验）"""
    pool = _json.load(open(BGM_POOL_JSON, encoding="utf-8"))
    arts = pool.get("_作者表", {})
    lines = ["BGM:"]
    for x in picks:
        base = os.path.splitext(x)[0]        # 去扩展名
        base = base.split(" - ")[0].strip()  # 文件名里若带作者，只取曲名
        name = base
        a_ = arts.get(x, "")
        lines.append(f"{name}——{a_}" if a_ else name)
    lines.append("")
    lines.append("侵删")
    return "\n".join(lines)


CREDIT_DUR = 5.4


def arg(name, d):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else d


def audio_material(path, duration_us):
    rid = str(uuid.uuid4())
    return {
        "id": str(uuid.uuid4()).upper(), "unique_id": uuid.uuid4().hex,
        "type": "extract_music", "name": os.path.basename(path),
        "duration": int(duration_us), "path": path,
        "category_name": "local", "music_id": rid, "resource_id": rid,
        "local_material_id": str(uuid.uuid4()),
        "similiar_music_info": {}, "tts_benefit_info": {"benefit_type": "none"},
    }


def seg(material_id, start_us, dur_us, volume, fade=None, render=0):
    refs = []
    s = {
        "id": str(uuid.uuid4()).upper(),
        "source_timerange": {"start": 0, "duration": int(dur_us)},
        "target_timerange": {"start": int(start_us), "duration": int(dur_us)},
        "render_timerange": {}, "volume": volume,
        "material_id": material_id, "extra_material_refs": refs,
        "enable_lut": False, "enable_adjust": False, "enable_hsl": False,
        "track_render_index": render, "responsive_layout": {},
        "enable_adjust_mask": False, "source": "segmentsourcenormal",
    }
    return s


def main():
    draft = sys.argv[1]
    shift = float(arg("--shift", "8.6"))
    vscale = float(arg("--vol-scale", "1.0"))
    p = os.path.join(DRAFTS, draft, "draft_content.json")
    if not open(p, "rb").read(1).startswith(b"{"):
        raise SystemExit(f"{p} 不是明文")
    # ===== 幂等护栏（事故：同一草稿跑了两次 add_music）=====
    # 症状：配乐/音效/片尾版权卡/片尾黑底 全成双份（音乐叠两层、音效双响、两张版权卡）
    _c0 = json.load(open(p, encoding="utf-8"))
    _names0 = [str(t.get("name")) for t in _c0.get("tracks", [])]
    _dup0 = [n for n in ("配乐", "音效", "片尾版权卡", "片尾黑底") if _names0.count(n) >= 1]
    if _dup0 and "--force" not in sys.argv:
        raise SystemExit(
            "✗ 目标草稿已存在这些轨：%s\n"
            "  add_music.py 会在已有成片上重复叠加——已拒绝运行。\n"
            "  正确做法：从 build 重走完整链；确实要重复添加时加 --force。" % _dup0)
    c = json.load(open(p, encoding="utf-8"))
    audios = c["materials"].setdefault("audios", [])
    fades = c["materials"].setdefault("audio_fades", [])

    def add_audio(path, start_s, dur_s, vol, fi=0.0, fo=0.0):
        if not os.path.exists(path):
            print(f"  跳过（文件不存在）: {path}")
            return None
        dur_us = int(dur_s * US)
        mat = audio_material(path, max(dur_us, 1000))
        audios.append(mat)
        s = seg(mat["id"], int((start_s + shift) * US), dur_us,
                round(vol * vscale, 4))
        if fi or fo:
            fid = str(uuid.uuid4()).upper()
            fades.append({"id": fid, "type": "audio_fade",
                          "fade_in_duration": int(fi * US),
                          "fade_out_duration": int(fo * US)})
            s["extra_material_refs"].append(fid)
        return s

    # 板块标题时间（从草稿实读，已含片头偏移）
    title_times = []
    for tr in c["tracks"]:
        if tr.get("name") == "板块标题":
            for sg in tr["segments"]:
                tt = sg.get("target_timerange") or {}
                title_times.append((tt.get("start") or 0) / US)
    title_times.sort()
    end = c.get("duration", 0) / US
    # 每个板块的结束时间 = 下一个板块开始（最后一个用片尾）
    bounds = [0.0] + title_times + [end]
    print(f"  板块 {len(title_times)} 个，时间 {[round(x,1) for x in title_times]}")

    # --- BGM 轨：按板块边界分配曲目 ---
    # 板块标题紧跟在片头之后时，不要让它把开场音乐切成十几秒——
    # 把出现过早的板块并入开场段（「呼」音效仍与所有标题同步）。
    eff_times = [t for t in title_times if t >= 20.0] or list(title_times)
    if len(eff_times) != len(title_times):
        print(f"  首个板块 @{title_times[0]:.1f}s 过早，并入开场音乐段")
    bounds = [0.0] + eff_times + [end]

    # 5 段配乐按板块数量自适应分配（不要写死索引，板块数会变）
    n_t = len(eff_times)
    LB = len(bounds) - 1
    pick = [0, 1, max(1, round(n_t * 0.35)), max(1, round(n_t * 0.65)),
            n_t, LB]
    seg_bounds = [bounds[min(i, LB)] for i in pick]
    print(f"  配乐分段点: {[round(b, 1) for b in seg_bounds]}")
    bgm_track = {"id": str(uuid.uuid4()).upper(), "type": "audio",
                 "attribute": 0, "flag": 0, "is_default_name": False,
                 "name": "配乐", "segments": []}
    _order = _pick_music()
    for i, name in enumerate(_order):
        s0, s1 = seg_bounds[i], seg_bounds[i + 1]
        if s1 - s0 < 3:
            continue
        sg = add_audio(f"{DOWN}/{name}", s0, s1 - s0, BGM_VOL[i],
                       fi=0.3, fo=0.6)
        if sg:
            bgm_track["segments"].append(sg)
            print(f"  BGM {name[:16]:<18} {s0:6.1f}-{s1:6.1f}s  音量 {BGM_VOL[i]}")

    # --- 音效轨 ---
    sfx_track = {"id": str(uuid.uuid4()).upper(), "type": "audio",
                 "attribute": 0, "flag": 0, "is_default_name": False,
                 "name": "音效", "segments": []}
    for t in title_times:
        sg = add_audio(SFX_HU, t, HU_DUR, HU_VOL)
        if sg:
            sfx_track["segments"].append(sg)
    print(f"  「呼」转场音效 {len(title_times)} 个（与板块标题同步）")


    for tr in (bgm_track, sfx_track):
        if tr["segments"]:
            c["tracks"].append(tr)
            idx = len(c["tracks"]) - 1
            for sg in tr["segments"]:
                sg["track_render_index"] = idx

    # --- 片尾版权卡 ---
    # 图形/文字相交修法：版权卡原先取 [总时长-5.4, 总时长]，等于**吃掉视频最后的
    # 5.4 秒**，压住秦观对仗卡/译文卡与「九.片尾」标题（几何关口报了 4 对相交）。
    # 正确做法：版权卡**排在所有内容之后**，并延长视频时长，让它独占几秒纯黑。
    CREDIT_TAIL_GAP = 0.4
    total = c.get("duration", 0) / US
    st = max(0.0, total + CREDIT_TAIL_GAP)
    CREDIT = _credit_text(_order)
    tm = {
        "id": str(uuid.uuid4()).upper(), "type": "text",
        "content": json.dumps({
            "text": CREDIT,
            "styles": [{"fill": {"content": {"render_type": "solid",
                                             "solid": {"color": [1, 1, 1]}}},
                        "font": {"path": FONT_CARD, "id": ""},
                        "size": 15, "useLetterColor": True,
                        "range": [0, len(CREDIT)]}],
        }, ensure_ascii=False, separators=(",", ":")),
        "words": {}, "current_words": {}, "combo_info": {},
        "caption_template_info": {"resource_id": "", "path": ""},
        "layer_weight": 1, "line_spacing": 0.02,
        "text_color": "#ffffff", "font_path": FONT_CARD,
        "background_style": 0, "bold_width": 0.008, "check_flag": 15,
    }
    c["materials"]["texts"].append(tm)
    tt = {"id": str(uuid.uuid4()).upper(), "type": "text", "attribute": 0,
          "flag": 0, "is_default_name": False, "name": "片尾版权卡",
          "segments": [{
              "id": str(uuid.uuid4()).upper(),
              "target_timerange": {"start": int(st * US),
                                   "duration": int(CREDIT_DUR * US)},
              "render_timerange": {}, "clip": None,
              "uniform_scale": {}, "material_id": tm["id"],
              "extra_material_refs": [], "render_index": 15000,
              "enable_lut": False, "enable_adjust": False,
              "enable_hsl": False, "track_render_index": 0,
              "responsive_layout": {}, "enable_adjust_mask": False,
              "source": "segmentsourcenormal",
          }]}
    tt["segments"][0]["clip"] = {
        "scale": {"x": 0.56, "y": 0.56}, "transform": {"x": 0.0, "y": 0.0},
        "flip": {}, "rotation": 0.0, "alpha": 1.0}
    c["tracks"].append(tt)
    tt["segments"][0]["track_render_index"] = len(c["tracks"]) - 1

    # --- 片尾纯黑底（规范 2.5：播侵删时背景纯黑）---
    try:
        from PIL import Image as _Im
        _black = os.path.join(ROOT, "bg", "black.png")
        if not os.path.exists(_black):
            _Im.new("RGB", (1920, 1077), (0, 0, 0)).save(_black)
        _vids = c["materials"].get("videos") or []
        _src = next((m for m in _vids
                     if str(m.get("path", "")).endswith("main.jpg")), None)
        _seg = None
        if _src:
            for _tr in c["tracks"]:
                for _sg in _tr.get("segments", []):
                    if _sg.get("material_id") == _src["id"]:
                        _seg = _sg
                        break
                if _seg:
                    break
        if _src and _seg:
            _bm = json.loads(json.dumps(_src))
            _bm["id"] = str(uuid.uuid4()).upper()
            _bm["path"] = _black
            c["materials"]["videos"].append(_bm)
            _bs = json.loads(json.dumps(_seg))
            _bs["id"] = str(uuid.uuid4()).upper()
            _bs["material_id"] = _bm["id"]
            _bs["target_timerange"] = {"start": int(st * US),
                                       "duration": int(CREDIT_DUR * US)}
            _bt = {"id": str(uuid.uuid4()).upper(), "type": "video",
                   "attribute": 0, "flag": 0, "is_default_name": True,
                   "name": "片尾黑底", "segments": [_bs]}
            c["tracks"].append(_bt)
            _bs["track_render_index"] = len(c["tracks"]) - 1
            print(f"  片尾黑底 {st:.1f}s +{CREDIT_DUR}s（纯黑）")
        else:
            print("  ⚠ 未找到背景素材，跳过片尾黑底")
    except Exception as _e:
        print(f"  ⚠ 片尾黑底失败：{type(_e).__name__}: {_e}")

    print(f"  片尾版权卡 {st:.1f}s +{CREDIT_DUR}s（{len(CREDIT)} 字）")

    c["duration"] = max(c.get("duration", 0), int((st + CREDIT_DUR) * US))

    # 清理悬空引用
    known = set()
    for arr in c["materials"].values():
        if isinstance(arr, list):
            for m in arr:
                if isinstance(m, dict) and m.get("id"):
                    known.add(m["id"])
    stripped = 0
    for tr in c["tracks"]:
        for s in tr.get("segments", []):
            refs = s.get("extra_material_refs")
            if refs:
                keep = [r for r in refs if r in known]
                stripped += len(refs) - len(keep)
                s["extra_material_refs"] = keep

    # 延长到版权卡之后（图形/文字相交修法）

    c["duration"] = max(c.get("duration", 0), int((st + CREDIT_DUR) * US))


    json.dump(c, open(p, "w", encoding="utf-8"), ensure_ascii=False,
              separators=(",", ":"))
    print(f"\n草稿 {draft}: 轨道 {len(c['tracks'])} 条，"
          f"时长 {c['duration'] / US:.1f}s，清理悬空引用 {stripped} 个")


if __name__ == "__main__":
    main()
