"""把某张原图做成最终底图：裁到画布尺寸 + 轻处理（保留粗犷笔触，不压暗）。

用法: python finalize_bg.py <原图> <输出.jpg> [--contrast 1.04] [--sat 1.03] [--vig 0.15]
"""
import os
import sys

import numpy as np
from PIL import Image, ImageEnhance

W, H = 1920, 1077


def arg(name, default):
    if name in sys.argv:
        return float(sys.argv[sys.argv.index(name) + 1])
    return default


def cover_resize(im, w, h):
    r = max(w / im.width, h / im.height)
    im2 = im.resize((int(im.width * r + .5), int(im.height * r + .5)), Image.LANCZOS)
    l, t = (im2.width - w) // 2, (im2.height - h) // 2
    return im2.crop((l, t, l + w, t + h))


def canvas_grain(w, h, amt):
    rng = np.random.default_rng(11)
    g = rng.normal(0, amt, (h, w, 1))
    weave = rng.normal(0, amt * 0.6, (h, w, 1))
    weave = np.repeat(weave[:, ::5, :], 5, axis=1)[:, :w, :]
    return g + weave


def vignette_mask(w, h, strength):
    yy, xx = np.mgrid[0:h, 0:w]
    dx = (xx - w / 2) / (w / 2)
    dy = (yy - h / 2) / (h / 2)
    r = np.sqrt(dx * dx + dy * dy) / np.sqrt(2.0)
    a = np.clip((r - 0.58) / 0.42, 0, 1) ** 1.6 * strength
    return Image.fromarray((a * 255).astype("uint8"))


def main():
    src, dst = sys.argv[1], sys.argv[2]
    contrast = arg("--contrast", 1.04)
    sat = arg("--sat", 1.03)
    vig = arg("--vig", 0.15)

    im = cover_resize(Image.open(src).convert("RGB"), W, H)
    im = ImageEnhance.Contrast(im).enhance(contrast)
    im = ImageEnhance.Color(im).enhance(sat)
    arr = np.asarray(im).astype(np.float32) + canvas_grain(W, H, 1.4)
    im = Image.fromarray(np.clip(arr, 0, 255).astype("uint8"))
    if vig > 0:
        im = Image.composite(Image.new("RGB", (W, H), (18, 16, 14)), im,
                             vignette_mask(W, H, vig))
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    im.save(dst, quality=95)
    print(f"{dst}  {im.size}  {os.path.getsize(dst) // 1024} KB")


if __name__ == "__main__":
    main()
