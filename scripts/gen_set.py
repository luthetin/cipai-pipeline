"""通用批量出图：读任意 prompts spec，指定模型与输出目录。

用法:
  python gen_set.py --spec bg/gufeng_oil.json --model play --outdir bg/gufeng_raw [--size 1344x768] [--only key ...]
"""
import json
import os
import sys

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import comfy_gen  # noqa: E402


def arg(name, default=None):
    if name in sys.argv:
        return sys.argv[sys.argv.index(name) + 1]
    return default


def main():
    spec_path = arg("--spec")
    model = arg("--model", "play")
    outdir = arg("--outdir", os.path.join(ROOT, "bg", "gen_raw"))
    size = arg("--size", "1344x768")
    only = []
    if "--only" in sys.argv:
        only = sys.argv[sys.argv.index("--only") + 1:]
        only = [x for x in only if not x.startswith("--")]

    spec = json.load(open(spec_path, encoding="utf-8"))
    os.makedirs(outdir, exist_ok=True)
    made = []
    for it in spec["items"]:
        if only and it["key"] not in only:
            continue
        prompt = spec["style_prefix"] + it["prompt"] + spec["style_suffix"]
        out = os.path.join(outdir, it["key"] + ".png")
        print(f"\n=== {it['key']}  {it.get('label', '')} ===", flush=True)
        old = sys.argv
        try:
            sys.argv = ["comfy_gen", "--prompt", prompt, "--negative", spec["negative"],
                        "--out", out, "--size", size, "--model", model]
            rc = comfy_gen.main()
        finally:
            sys.argv = old
        if rc == 0:
            made.append((it["key"], it.get("label", ""), out))

    if made:
        cols = 2
        tw, th = 880, 495
        rows = (len(made) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * tw, rows * (th + 26)), (14, 14, 16))
        d = ImageDraw.Draw(sheet)
        for i, (k, label, p) in enumerate(made):
            r, c = divmod(i, cols)
            sheet.paste(Image.open(p).convert("RGB").resize((tw, th), Image.LANCZOS),
                        (c * tw, r * (th + 26)))
            d.text((c * tw + 10, r * (th + 26) + th + 6), f"{k}  {label}",
                   fill=(235, 225, 195))
        sp = os.path.join(ROOT, "bg", f"sheet_{model}.jpg")
        sheet.save(sp, quality=93)
        print(f"\n联系表 -> {sp}")


if __name__ == "__main__":
    main()
