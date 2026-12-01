"""背景图后处理：裁到画布尺寸、压暗、底部渐变，让白色字幕压得住。
并生成一张"叠了真实字幕与卡片"的效果预览图，用于验证可读性。

用法: python prep_backgrounds.py
"""
import json
import os

from PIL import Image, ImageDraw, ImageEnhance, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RAW = os.path.join(ROOT, "bg", "raw")
FINAL = os.path.join(ROOT, "bg", "final")
SPEC = os.path.join(ROOT, "bg", "prompts.json")
MOCK = os.path.join(ROOT, "bg", "mock_preview.png")

W, H = 1920, 1077
FONT = "C:/Windows/Fonts/STKAITI.TTF"
BRIGHTNESS = 0.62          # 整体压暗
TOP_DARK = 0.35            # 上区（卡片）额外压暗强度
BOTTOM_DARK = 0.55         # 底部（字幕）额外压暗强度


def cover_resize(im, w, h):
    r = max(w / im.width, h / im.height)
    im2 = im.resize((int(im.width * r + 0.5), int(im.height * r + 0.5)), Image.LANCZOS)
    l = (im2.width - w) // 2
    t = (im2.height - h) // 2
    return im2.crop((l, t, l + w, t + h))


def vertical_gradient(w, h, top_a, bottom_a):
    """返回一张 RGBA 黑色渐变：顶部与底部更暗，中部最轻"""
    grad = Image.new("L", (1, h))
    px = grad.load()
    for y in range(h):
        t = y / (h - 1)
        # 中部最轻（t=0.45 处最低），两端按 top_a / bottom_a
        if t < 0.45:
            a = top_a * (1 - t / 0.45)
        else:
            a = bottom_a * ((t - 0.45) / 0.55)
        px[0, y] = int(max(0, min(255, a * 255)))
    grad = grad.resize((w, h))
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 255))
    layer.putalpha(grad)
    return layer


def process(path, out_path):
    im = Image.open(path).convert("RGB")
    im = cover_resize(im, W, H)
    im = ImageEnhance.Brightness(im).enhance(BRIGHTNESS)
    im = ImageEnhance.Color(im).enhance(0.92)
    im = Image.alpha_composite(im.convert("RGBA"),
                               vertical_gradient(W, H, TOP_DARK, BOTTOM_DARK))
    im = im.convert("RGB")
    im.save(out_path, quality=92)
    return im


def make_mock(bg_path, out_path):
    """把真实的字幕与卡片文字叠上去，检查可读性"""
    im = Image.open(bg_path).convert("RGB")
    d = ImageDraw.Draw(im)

    def draw_center(text, y_ratio, size, fill=(255, 255, 255)):
        """y_ratio 与剪映一致：0 = 画面正中，正值向上，1.0 = 半屏高"""
        f = ImageFont.truetype(FONT, size)
        lines = text.split("\n")
        lh = int(size * 1.35)
        total = lh * len(lines)
        cy = int(H * (0.5 - y_ratio / 2))       # 剪映 y：1.0 = 半个画布高，正值向上
        y = cy - total // 2
        for i, ln in enumerate(lines):
            bbox = d.textbbox((0, 0), ln, font=f)
            x = (W - (bbox[2] - bbox[0])) // 2
            d.text((x, y + i * lh), ln, font=f, fill=fill)

    draw_center("鹧鸪天·彩袖殷勤捧玉钟\n晏几道\n\n彩袖殷勤捧玉钟，当年拚却醉颜红。\n"
                "舞低杨柳楼心月，歌尽桃花扇底风。\n\n"
                "从别后，忆相逢，几回魂梦与君同。\n今宵剩把银釭照，犹恐相逢是梦中。",
                0.12, 40, (250, 248, 242))
    draw_center("703 首　使用频率第三　辛弃疾 63 首", -0.24, 46, (232, 200, 122))
    draw_center("最后两句是全词最狠的反转：我怕这是梦。", -0.801, 44, (255, 255, 255))
    im.save(out_path)
    return out_path


def main():
    os.makedirs(FINAL, exist_ok=True)
    spec = json.load(open(SPEC, encoding="utf-8"))
    processed = []
    for it in spec["items"]:
        src = os.path.join(RAW, it["key"] + ".png")
        if not os.path.exists(src):
            print(f"跳过（缺原图）: {it['key']}")
            continue
        dst = os.path.join(FINAL, it["key"] + ".jpg")
        process(src, dst)
        processed.append(dst)
        print(f"{it['key']:<16} -> {dst}  ({os.path.getsize(dst) // 1024} KB)")

    if processed:
        mock_src = os.path.join(FINAL, "bg6_yan.jpg")
        if not os.path.exists(mock_src):
            mock_src = processed[0]
        make_mock(mock_src, MOCK)
        print(f"\n效果预览（叠了真实字幕+卡片）-> {MOCK}")

        # 联系表
        from PIL import ImageDraw as D2
        cols, rows = 3, (len(processed) + 2) // 3
        tw, th = 640, 359
        sheet = Image.new("RGB", (cols * tw, rows * (th + 24)), (18, 18, 20))
        dd = D2.Draw(sheet)
        for i, p in enumerate(processed):
            r, c = divmod(i, cols)
            sheet.paste(Image.open(p).resize((tw, th), Image.LANCZOS),
                        (c * tw, r * (th + 24)))
            dd.text((c * tw + 8, r * (th + 24) + th + 4),
                    os.path.splitext(os.path.basename(p))[0], fill=(230, 220, 190))
        sheet_path = os.path.join(ROOT, "bg", "contact_sheet_final.png")
        sheet.save(sheet_path)
        print(f"成图联系表 -> {sheet_path}")


if __name__ == "__main__":
    main()
