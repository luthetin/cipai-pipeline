"""渲染草稿关键画面成联络表（用于版式评审）。

用法: python render_contact.py <草稿名> [输出.jpg]
选取原则：每个「板块标题」+ 每类卡片各取一个代表时刻。
"""
import json
import os
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

DRAFTS = os.environ.get("JY_DRAFTS") or r"C:\cipai\drafts"
TOOLS = os.path.dirname(os.path.abspath(__file__))
HERE = os.path.dirname(TOOLS)
US = 1_000_000
W, H = 1920, 1077
COLS, ROWS = 2, 5
TW, TH = W // COLS, H // ROWS          # 每格 960x215? 不对，见下

name = sys.argv[1]
out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
    HERE, "review", "contact.jpg")
os.makedirs(os.path.dirname(out), exist_ok=True)

raw = open(os.path.join(DRAFTS, name, "draft_content.json"), "rb").read()
if not raw.lstrip()[:1] == b"{":
    raise SystemExit("草稿是密文，请先解密")
c = json.loads(raw.decode("utf-8"))
T = {t["id"]: t for t in c["materials"]["texts"]}

# 收集：板块标题 + 各 y 层卡片各一个
moments = []
for tr in c["tracks"]:
    nm = tr.get("name") or ""
    for s in tr["segments"]:
        m = T.get(s.get("material_id"))
        if not m:
            continue
        tt = s.get("target_timerange") or {}
        st = (tt.get("start") or 0) / US
        du = (tt.get("duration") or 0) / US
        txt = json.loads(m["content"]).get("text", "")
        if nm == "板块标题":
            moments.append((st + du * 0.5, f"标题 {txt}", "title"))
        elif nm.startswith("卡片"):
            moments.append((st + min(du * 0.5, 3.0), f"[{nm}] {txt[:18]}", nm))

# 按**时间聚类**取样：同一时段只取一格，不同时段才各取一格。
# 教训：原来"每个卡片轨取一个" → 别名板块 8 条轨、10 格里 5 格同一时刻，
# 看画面等于自欺。
CLUSTER = 6.0
picked = []
for t, label, kind in sorted(moments):
    if any(abs(t - pt) < CLUSTER for pt, _ in picked):
        continue
    picked.append((t, label))
    if len(picked) >= COLS * ROWS:
        break

# 最多 10 格
picked = picked[:COLS * ROWS]
print(f"选取 {len(picked)} 个时刻")

frames = []
for i, (t, label) in enumerate(picked):
    fp = os.path.join(HERE, "review", f"_f{i:02d}.jpg")
    subprocess.run([sys.executable, os.path.join(TOOLS, "mock_layout.py"),
                    name, f"{t:.2f}", fp], capture_output=True)
    if os.path.exists(fp):
        im = Image.open(fp).convert("RGB").resize((W // COLS, H // ROWS))
        frames.append((im, round(t, 1), label))

if not frames:
    raise SystemExit("没有渲染出画面")

CW, CH = W // COLS, H // ROWS
sheet = Image.new("RGB", (CW * COLS, CH * len(frames) // COLS + CH), (18, 18, 20))
d = ImageDraw.Draw(sheet)
try:
    f = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 20)
except Exception:
    f = ImageFont.load_default()
for i, (im, t, label) in enumerate(frames):
    x, y = (i % COLS) * CW, (i // COLS) * CH
    sheet.paste(im, (x, y))
    d.rectangle([x, y, x + CW - 1, y + CH - 1], outline=(90, 90, 95))
    d.rectangle([x, y, x + CW - 1, y + 30], fill=(0, 0, 0))
    d.text((x + 8, y + 5), f"{t:>6.1f}s  {label[:38]}", font=f,
           fill=(255, 235, 130))
sheet.save(out, quality=93)
for i in range(len(frames)):
    p = os.path.join(HERE, "review", f"_f{i:02d}.jpg")
    if os.path.exists(p):
        os.remove(p)
print("联络表:", out, sheet.size)
