"""把所有轮次出过的图汇编成带标题的画廊表，便于一次性检视。

用法: python build_gallery.py
"""
import glob
import os

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BG = os.path.join(ROOT, "bg")

TITLE_FONT = "C:/Windows/Fonts/msyh.ttc"
LABEL_FONT = "C:/Windows/Fonts/msyh.ttc"

GROUPS = [
    ("A", "第一批：古风场景 9 张（最早，偏亮、无高级感）",
     sorted(glob.glob(os.path.join(BG, "final", "*.jpg")))
     + sorted(glob.glob(os.path.join(BG, "premium_final", "*.jpg")))),
    ("B", "第二批：厚涂色彩 6 张 + 油画向 4 张",
     sorted(glob.glob(os.path.join(BG, "impasto_final", "*.jpg")))
     + sorted(glob.glob(os.path.join(BG, "oilref_raw", "*.png")))),
    ("C", "第三批：古风厚涂 6 张 + 粗犷笔触 6 张（★b3 已选用）",
     sorted(glob.glob(os.path.join(BG, "gufeng_raw", "*.png")))
     + sorted(glob.glob(os.path.join(BG, "bold_raw", "*.png")))),
]

COLS = 4
CELL_W, CELL_H = 430, 242
PAD = 8
HEADER = 46


def main():
    ft = ImageFont.truetype(TITLE_FONT, 26)
    fl = ImageFont.truetype(LABEL_FONT, 17)
    for tag, title, files in GROUPS:
        files = [f for f in files if os.path.exists(f)]
        if not files:
            continue
        rows = (len(files) + COLS - 1) // COLS
        W = COLS * (CELL_W + PAD) + PAD
        H = HEADER + rows * (CELL_H + 26 + PAD) + PAD
        sheet = Image.new("RGB", (W, H), (16, 16, 18))
        d = ImageDraw.Draw(sheet)
        d.text((PAD + 4, 12), f"[{tag}] {title}", font=ft, fill=(240, 228, 196))
        for i, f in enumerate(files):
            r, c = divmod(i, COLS)
            x = PAD + c * (CELL_W + PAD)
            y = HEADER + r * (CELL_H + 26 + PAD)
            im = Image.open(f).convert("RGB").resize((CELL_W, CELL_H), Image.LANCZOS)
            sheet.paste(im, (x, y))
            name = os.path.splitext(os.path.basename(f))[0]
            mark = " ★" if "b3_jiangnan" in name else ""
            d.text((x + 2, y + CELL_H + 3), name + mark, font=fl,
                   fill=(235, 225, 195))
        out = os.path.join(BG, f"gallery_{tag}.jpg")
        sheet.save(out, quality=92)
        print(f"{out}  {len(files)} 张  {sheet.size}")


if __name__ == "__main__":
    main()
