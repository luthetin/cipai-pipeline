"""把配音音频注入剪映草稿（新建"配音"音频轨）。

清单格式（JSON 数组）：
  [{"path": "C:/.../para_001.wav", "start": 12.30, "duration": 22.10,
    "name": "para_001"}, ...]

用法:
  python inject_audio.py <草稿名> <清单.json> [--track 配音] [--volume 1.0]
"""
import json
import os
import sys
import uuid

DRAFTS = os.environ.get("JY_DRAFTS") or r"C:\cipai\drafts"
US = 1_000_000


def hex32():
    return uuid.uuid4().hex


def make_audio_material(path, name, duration_us):
    rid = str(uuid.uuid4())
    return {
        "id": str(uuid.uuid4()).upper(),
        "unique_id": hex32(),
        "type": "extract_music",
        "name": name or os.path.basename(path),
        "duration": int(duration_us),
        "path": path.replace("\\", "/"),
        "category_name": "local",
        "music_id": rid,
        "resource_id": rid,
        "local_material_id": str(uuid.uuid4()),
        "similiar_music_info": {},
        "tts_benefit_info": {"benefit_type": "none"},
    }


def main():
    draft = sys.argv[1]
    manifest = json.load(open(sys.argv[2], encoding="utf-8"))
    track_name = "配音"
    if "--track" in sys.argv:
        track_name = sys.argv[sys.argv.index("--track") + 1]
    volume = 1.0
    if "--volume" in sys.argv:
        volume = float(sys.argv[sys.argv.index("--volume") + 1])

    p = os.path.join(DRAFTS, draft, "draft_content.json")
    if not open(p, "rb").read(1).startswith(b"{"):
        raise SystemExit(f"{p} 不是明文（被剪映重写过），请先生成新草稿再注入")
    c = json.load(open(p, encoding="utf-8"))

    audios = c["materials"].setdefault("audios", [])
    speeds = c["materials"].setdefault("speeds", [])
    track = {"id": str(uuid.uuid4()).upper(), "type": "audio",
             "attribute": 0, "flag": 0, "is_default_name": False,
             "name": track_name, "segments": []}

    end_us = 0
    for it in manifest:
        path = it["path"]
        if not os.path.exists(path):
            print(f"  跳过（文件不存在）: {path}")
            continue
        st = int(it["start"] * US)
        du = int(it["duration"] * US)
        mat = make_audio_material(path, it.get("name"), du)
        audios.append(mat)
        sp = {"id": str(uuid.uuid4()).upper(), "type": "speed"}
        speeds.append(sp)
        track["segments"].append({
            "id": str(uuid.uuid4()).upper(),
            "source_timerange": {"start": 0, "duration": du},
            "target_timerange": {"start": st, "duration": du},
            "render_timerange": {},
            "volume": volume,
            "material_id": mat["id"],
            "extra_material_refs": [sp["id"]],
            "enable_lut": False,
            "enable_adjust": False,
            "enable_hsl": False,
            "track_render_index": 0,
            "responsive_layout": {},
            "enable_adjust_mask": False,
            "source": "segmentsourcenormal",
        })
        end_us = max(end_us, st + du)

    if not track["segments"]:
        raise SystemExit("清单里没有可用音频")

    c["tracks"].append(track)
    idx = len(c["tracks"]) - 1
    for s in track["segments"]:
        s["track_render_index"] = idx
    if end_us > c.get("duration", 0):
        c["duration"] = end_us

    # 清理悬空引用
    known = set()
    for arr in c["materials"].values():
        if isinstance(arr, list):
            for m in arr:
                if isinstance(m, dict) and m.get("id"):
                    known.add(m["id"])
    stripped = 0
    for tr in c["tracks"]:
        for seg in tr.get("segments", []):
            refs = seg.get("extra_material_refs")
            if refs:
                keep = [r for r in refs if r in known]
                stripped += len(refs) - len(keep)
                seg["extra_material_refs"] = keep

    json.dump(c, open(p, "w", encoding="utf-8"), ensure_ascii=False,
              separators=(",", ":"))
    print(f"注入 {len(track['segments'])} 段配音 -> 轨「{track_name}」（轨{idx}）")
    print(f"草稿时长 {c['duration'] / US:.1f}s   清理悬空引用 {stripped} 个")
    print(f"文件 {os.path.getsize(p)} 字节")


if __name__ == "__main__":
    main()
