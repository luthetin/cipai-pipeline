"""会员（VIP）资源自查 —— 出片前必跑（关口 G16）。

背景：本项目在同一个坑里栽过两回——
  ① 用了剪映动画库的文字动效（渐显/渐隐/弹入/描边填充/星光闪闪/复古打字机/闪动）
  ② 又**过度删除**，把片头模板的花字/贴纸/音效全删了（它们其实**不是**会员）
所以需要一道能自动拦的关口，并且**必须把片头与正片分开报**——
片头模板自带 13 条动画是作者确认过的，不是会员。

判定依据（三条都用）：
  A. 本地黑名单：已知的剪映资源 ID（实测所得，可追加）
  B. 路径启发式：材质 path 指向 `JianyingPro\\User Data\\Cache`
  C. 非空 resource_id / effect_id，且形态不像"我自己的素材"
     （我自己的素材是 UUID 或 para_xxxx；剪映资源是 19 位纯数字）

用法:
    python tools/check_vip_resources.py <草稿名> [--intro-sec 10] [--json]
例:
    python tools/check_vip_resources.py 浣溪沙-y1含片头
"""
import argparse
import json
import os
import re
import sys

DRAFTS = r"C:\cipai\drafts"
US = 1_000_000

# A. 本地黑名单（实测到的剪映资源 ID → 名称）
BLACKLIST = {
    "6852190785740214791": "字体·方正启功行楷",
    "6807743192671195655": "字体·思源中宋",
    "6740499052644798984": "字体·毛笔体",
    "6724916044072227332": "动画·渐显",
    "6724919382104871427": "动画·渐隐",
    "7426691527147146536": "动画·(片头模板内)",
    "6896137924853730568": "花字·粉蓝渐变综艺感花字",
    "7002603916688919821": "贴纸·线条正方形方框",
    "7399492338592140559": "特效·水波纹",
    "6906429234009378055": "音效·上发条的声音",
    "6974688834588036388": "音效·一滴水滴声",
}
# 已知"属于我自己的"资源形态：UUID / para_xxxx / 纯本地路径
RE_UUID = re.compile(r"^[0-9a-fA-F\-]{32,36}$")
RE_PARA = re.compile(r"^para_\w+$")
RE_NUM19 = re.compile(r"^\d{19}$")


def looks_like_jianying_rid(v):
    return bool(v) and isinstance(v, str) and RE_NUM19.match(v) and \
        v not in BLACKLIST


def scan_material(m, cat):
    """返回该材质命中的证据列表。"""
    hits = []
    blob = json.dumps(m, ensure_ascii=False)
    for rid, label in BLACKLIST.items():
        if rid in blob:
            hits.append(("黑名单", f"{label} ({rid})"))
    for k in ("path", "font_path", "resource_path"):
        v = m.get(k)
        if isinstance(v, str) and "JianyingPro" in v and "Cache" in v:
            hits.append(("Cache路径", f"{k}={v[-60:]}"))
    for k in ("resource_id", "effect_id", "font_resource_id"):
        v = m.get(k)
        if looks_like_jianying_rid(v):
            hits.append(("19位资源ID", f"{k}={v}"))
        elif isinstance(v, str) and RE_NUM19.match(v or "") and v in BLACKLIST:
            hits.append(("黑名单", f"{k}={v} {BLACKLIST[v]}"))
    return hits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--intro-sec", type=float, default=10.0,
                    help="片头时长（秒），此前的片段归为片头段")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--drafts", default=DRAFTS)
    ap.add_argument("--file", default=None,
                    help="直接指定 draft_content.json（用于检查解密出来的副本）")
    a = ap.parse_args()

    p = a.file or os.path.join(a.drafts, a.name, "draft_content.json")
    if not os.path.exists(p):
        print(f"✗ 草稿不存在: {p}")
        sys.exit(2)
    if open(p, "rb").read(1) != b"{":
        print("✗ 草稿是密文（被剪映打开过）。先解密再跑：")
        print(f'   把草稿转成明文后重试（本仓库不含解密工具）')
        sys.exit(3)
    c = json.load(open(p, encoding="utf-8"))

    # 1) 材质层：先找出所有"疑似剪映"的材质 id
    mat_index = {}
    for cat, arr in (c.get("materials") or {}).items():
        if not isinstance(arr, list):
            continue
        for m in arr:
            if not isinstance(m, dict):
                continue
            mid = m.get("id")
            hits = scan_material(m, cat)
            if hits and mid:
                mat_index[mid] = (cat, m, hits)

    # 2) 片段层：归属到片头段 / 正片段
    head, body = [], []
    for tr in c.get("tracks", []):
        tname = str(tr.get("name") or tr.get("type") or "")
        for sg in tr.get("segments", []):
            refs = list(sg.get("extra_material_refs") or [])
            for r in refs:
                if r in mat_index:
                    cat, m, hits = mat_index[r]
                    tt = sg.get("target_timerange") or {}
                    st = (tt.get("start") or 0) / US
                    rec = dict(track=tname, start=round(st, 2),
                               cat=cat, name=str(m.get("name")
                                                 or m.get("title") or ""),
                               hits=hits)
                    (head if st < a.intro_sec else body).append(rec)

    # 3) 兜底：没被任何片段引用的疑似材质（也算隐患）
    used = set()
    for tr in c.get("tracks", []):
        for sg in tr.get("segments", []):
            used.update(sg.get("extra_material_refs") or [])
    orphan = [dict(cat=v[0], name=str(v[1].get("name") or ""), hits=v[2])
              for k, v in mat_index.items() if k not in used]

    if a.json:
        print(json.dumps(dict(head=head, body=body, orphan=orphan),
                         ensure_ascii=False, indent=1))
        return

    print(f"===== 会员资源自查：{a.name} =====")
    print(f"草稿：{p}")
    print(f"片头界定：< {a.intro_sec}s")
    print()
    print(f"【正片段】疑似 {len(body)} 条"
          + ("   ← ✗ 需要处理" if body else "   ✓ 干净"))
    for r in body[:40]:
        print(f"   {r['start']:8.2f}s [{r['track']}] {r['cat']} "
              f"{r['name'][:20]} | " + "; ".join(f"{t}:{d}" for t, d in r["hits"]))
    print()
    print(f"【片头段】疑似 {len(head)} 条"
          + ("（片头模板自带，作者已确认非会员 → 可接受）" if head else ""))
    for r in head[:20]:
        print(f"   {r['start']:8.2f}s [{r['track']}] {r['cat']} "
              f"{r['name'][:20]} | " + "; ".join(f"{t}:{d}" for t, d in r["hits"]))
    if orphan:
        print()
        print(f"【未被引用】疑似 {len(orphan)} 条（未上时间轴，但仍是隐患）")
        for r in orphan[:20]:
            print(f"   {r['cat']} {r['name'][:24]} | "
                  + "; ".join(f"{t}:{d}" for t, d in r["hits"]))
    print()
    verdict = ("✓ 本稿【正片】无会员疑似资源" if not body
               else f"✗ 本稿【正片】有 {len(body)} 条会员疑似资源，需处理")
    print("结论：" + verdict)


if __name__ == "__main__":
    main()
