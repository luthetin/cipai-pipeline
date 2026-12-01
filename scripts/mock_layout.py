"""按草稿真实数据渲染某一时刻的画面（用于校验版式与高亮框位置）。

渲染规则与生成器一致：字号 5 -> 8*5 像素/字，行高 1.5 倍。
注意：这是"按我的模型"渲染；与剪映实际渲染的绝对对齐仍需在剪映里目视确认。

用法: python mock_layout.py <草稿名> <秒> [输出.jpg]
"""
import json
import os
import sys

from PIL import Image, ImageDraw, ImageFont

DRAFTS = os.environ.get("JY_DRAFTS") or r"C:\cipai\drafts"
W, H = 1920, 1077
US = 1_000_000
FONT_PX_PER_SIZE = 5.5      # 范例反推：缩放1.0 时 字号5 -> 27.5px
LINE_FACTOR = 2.0           # 范例反推：行距 = 2.0 × 字高
F_SUB = (r"C:\Users\user\AppData\Local\Microsoft\Windows\Fonts"
         r"\SourceHanSerifCN-SemiBold-7.otf")
F_CARD = r"C:\Windows\Fonts\STKAITI.TTF"
BG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bg", "final", "main.jpg")


def load_font_file(path, size_px):
    """按素材记录的字体文件渲染，失败则退回楷体/宋体"""
    for p in (path, F_CARD, F_SUB):
        if not p:
            continue
        try:
            return ImageFont.truetype(p, int(size_px))
        except Exception:
            continue
    return ImageFont.load_default()


def load_font(size_px, is_sub):
    return load_font_file(F_SUB if is_sub else F_CARD, size_px)


def y_to_px(y):
    return int(H * (0.5 - y / 2))


def seg_active(seg, t_us):
    tt = seg.get("target_timerange") or {}
    return tt.get("start", 0) <= t_us < tt.get("start", 0) + tt.get("duration", 0)


def draw_shapes(c, base, t_us, shapes):
    """形状层（高亮框）后画，等同荧光笔压在字上。
    注意：形状素材放在 type='sticker' 的轨上，所以按素材类型判定而非轨类型。"""
    for tr in c["tracks"]:
        for seg in tr["segments"]:
            if seg.get("material_id") not in shapes:
                continue
            if not seg_active(seg, t_us):
                continue
            sm = shapes.get(seg["material_id"])
            if not sm:
                continue
            wpx, hpx = sm["shape_size"][:2]
            tf = (seg.get("clip") or {}).get("transform") or {}
            cy = y_to_px(tf.get("y", 0.0))
            cx = int(W * (0.5 + tf.get("x", 0.0) / 2))
            fill = sm["fill_render_style"]["color"]["solid"]["color"].lstrip("#")
            rgb = tuple(int(fill[i:i + 2], 16) for i in (0, 2, 4))
            alpha = int(255 * sm["fill_render_style"]["alpha"])
            ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(ov).rounded_rectangle(
                [cx - wpx / 2, cy - hpx / 2, cx + wpx / 2, cy + hpx / 2],
                radius=8, fill=rgb + (alpha,))
            base.alpha_composite(ov)


def draw_text(c, base, t_us, texts):
    for tr in c["tracks"]:
        if tr.get("type") != "text":
            continue
        for seg in tr["segments"]:
            if not seg_active(seg, t_us):
                continue
            m = texts.get(seg["material_id"])
            if not m:
                continue
            ct = json.loads(m["content"])
            txt = ct.get("text", "")
            styles = ct.get("styles") or [{}]
            base_size = float(styles[0].get("size") or 5.0)
            cl = seg.get("clip") or {}
            scale = float((cl.get("scale") or {}).get("x") or 1.0)
            y = float((cl.get("transform") or {}).get("y") or 0.0)
            is_sub = tr.get("name") == "口播字幕"
            is_title = tr.get("name") == "板块标题"

            # 逐字区间样式：range=[起,止] 的段有自己的字号与颜色
            spans = []
            for st_ in styles:
                r = st_.get("range")
                if not r:
                    continue
                col = (((st_.get("fill") or {}).get("content") or {})
                       .get("solid") or {}).get("color")
                rgb = None
                if isinstance(col, (list, tuple)) and len(col) == 3:
                    rgb = tuple(int(round(float(v) * 255)) for v in col)
                spans.append((int(r[0]), int(r[1]),
                              float(st_.get("size") or base_size), rgb))

            def cs(idx):
                for a, b, sz, rgb in spans:
                    if a <= idx < b:
                        return sz, rgb
                return base_size, None

            lines = txt.split("\n")
            offset = 0
            rendered = []          # [(runs, line_height_px)]
            for ln in lines:
                runs, cur, cur_style = [], "", None
                for k, ch in enumerate(ln):
                    stl = cs(offset + k)
                    if stl != cur_style and cur:
                        runs.append((cur, cur_style))
                        cur = ""
                    cur_style = stl
                    cur += ch
                if cur:
                    runs.append((cur, cur_style))
                mx = max([base_size] + [cs(offset + k)[0] for k in range(len(ln))])
                rendered.append((runs, mx))
                offset += len(ln) + 1

            def font_of(sz, style=None):
                if is_title:
                    f = load_font_file(m.get("font_path"),
                                       FONT_PX_PER_SIZE * sz * scale)
                else:
                    f = load_font(FONT_PX_PER_SIZE * sz * scale, is_sub)
                return f

            heights = [int(FONT_PX_PER_SIZE * mx * scale * LINE_FACTOR)
                       for _, mx in rendered]
            total = sum(heights)
            top = y_to_px(y) - total // 2

            # 每行各段的宽度（用于居中与黑底框宽度）
            widths, maxw = [], 0
            for runs, mx in rendered:
                w = 0
                for t, (sz, rgb) in runs:
                    f = font_of(sz)
                    bb = f.getbbox(t)
                    w += bb[2] - bb[0]
                widths.append(w)
                maxw = max(maxw, w)

            if (m.get("background_style") or 0) >= 1:
                bw = maxw + 52
                ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                ImageDraw.Draw(ov).rounded_rectangle(
                    [(W - bw) / 2, top - 14, (W + bw) / 2, top - 14 + total + 28],
                    radius=24, fill=(0, 0, 0, int(255 * 0.40)))
                base.alpha_composite(ov)

            d = ImageDraw.Draw(base)
            yy = top
            for li, (runs, mx) in enumerate(rendered):
                x = (W - widths[li]) / 2
                for t, (sz, rgb) in runs:
                    f = font_of(sz)
                    color = rgb if rgb else (255, 255, 255)
                    d.text((x, yy), t, font=f, fill=color)
                    bb = f.getbbox(t)
                    x += bb[2] - bb[0]
                yy += heights[li]


def main():
    name, t = sys.argv[1], float(sys.argv[2])
    out = (sys.argv[3] if len(sys.argv) > 3
           else os.path.join(os.path.dirname(BG), f"mock_{int(t)}s.jpg"))
    c = json.load(open(os.path.join(DRAFTS, name, "draft_content.json"),
                       encoding="utf-8"))
    base = Image.open(BG).convert("RGBA")
    if base.size != (W, H):
        base = base.resize((W, H), Image.LANCZOS)

    texts = {m["id"]: m for m in c["materials"].get("texts", [])}
    shapes = {m["id"]: m for m in c["materials"].get("shapes", [])}
    t_us = int(t * US)

    draw_text(c, base, t_us, texts)
    draw_shapes(c, base, t_us, shapes)
    base.convert("RGB").save(out, quality=94)
    print(f"{out}  时刻 {t}s")


if __name__ == "__main__":
    main()
