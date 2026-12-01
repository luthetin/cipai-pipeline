"""调用本地 ComfyUI 的 HTTP API 生成图片（无需任何在线 API/账号）。

用法:
  python comfy_gen.py --prompt "..." --out bg1.png [--size 1344x768] [--model key] [--seed N]

可选 --model:
  oil    -> juggernautXL_v9Rdphoto2Lightning（写实/油画向，Lightning 快速采样）
  anime  -> waiIllustriousSDXL_v170（二次元/插画向）

生成后会把图片复制/下载到 --out 指定路径。
"""
import argparse
import json
import os
import random
import sys
import time
import urllib.request
import uuid

HOST = "http://127.0.0.1:8188"

MODELS = {
    "oil": "juggernautXL_v9Rdphoto2Lightning.safetensors",
    "anime": "waiIllustriousSDXL_v170.safetensors",
    "paint": "juggernautXL_v9Rdphoto2Lightning.safetensors",
    "play": "playground-v2.5-1024px-aesthetic.fp16.safetensors",
    "ds": "DreamShaperXL_Turbo_v2_1.safetensors",
}

# Lightning/LCM 系用极少步数 + 低 CFG；普通 SDXL 用 25 步 / CFG 6
PRESETS = {
    "oil": {"steps": 8, "cfg": 2.0, "sampler": "dpmpp_sde", "scheduler": "karras"},
    "anime": {"steps": 28, "cfg": 6.0, "sampler": "dpmpp_2m", "scheduler": "karras"},
    # 绘画向：同为 Lightning 底模，但步数略提、CFG 压低，减少"数字光泽"
    "paint": {"steps": 12, "cfg": 1.8, "sampler": "dpmpp_2m", "scheduler": "karras"},
    # Playground v2.5：常规 SDXL 采样，审美优先
    "play": {"steps": 30, "cfg": 3.0, "sampler": "dpmpp_2m", "scheduler": "karras"},
    # DreamShaper XL v2 Turbo：少步数
    "ds": {"steps": 8, "cfg": 2.0, "sampler": "dpmpp_sde", "scheduler": "karras"},
}


def build_workflow(prompt, negative, ckpt, w, h, seed, preset):
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": ckpt}},
        "2": {"class_type": "CLIPTextEncode",
              "inputs": {"text": prompt, "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode",
              "inputs": {"text": negative, "clip": ["1", 1]}},
        "4": {"class_type": "EmptyLatentImage",
              "inputs": {"width": w, "height": h, "batch_size": 1}},
        "5": {"class_type": "KSampler",
              "inputs": {"seed": seed, "steps": preset["steps"], "cfg": preset["cfg"],
                         "sampler_name": preset["sampler"],
                         "scheduler": preset["scheduler"],
                         "denoise": 1.0, "model": ["1", 0],
                         "positive": ["2", 0], "negative": ["3", 0],
                         "latent_image": ["4", 0]}},
        "6": {"class_type": "VAEDecode",
              "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "SaveImage",
              "inputs": {"filename_prefix": "dsd", "images": ["6", 0]}},
    }


def post(path, payload):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(HOST + path, data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def get(path):
    with urllib.request.urlopen(HOST + path, timeout=30) as r:
        return json.loads(r.read())


def wait_ready(timeout=600):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            get("/system_stats")
            return True
        except Exception:
            time.sleep(3)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--negative", default=(
        "文字, 水印, 署名, 低质量, 模糊, 畸变, 多余的手指, 现代物品, 杂乱, "
        "text, watermark, signature, worst quality, low quality, blurry, "
        "deformed, extra limbs, modern objects, cluttered"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--size", default="1344x768")
    ap.add_argument("--model", default="oil", choices=list(MODELS))
    ap.add_argument("--seed", type=int, default=-1)
    args = ap.parse_args()

    w, h = (int(x) for x in args.size.lower().split("x"))
    seed = args.seed if args.seed >= 0 else random.randint(0, 2**31 - 1)
    ckpt = MODELS[args.model]
    preset = PRESETS[args.model]

    if not wait_ready():
        print("ComfyUI 未就绪（超时）")
        return 2

    wf = build_workflow(args.prompt, args.negative, ckpt, w, h, seed, preset)
    client_id = uuid.uuid4().hex
    res = post("/prompt", {"prompt": wf, "client_id": client_id})
    pid = res.get("prompt_id")
    print(f"已提交 prompt_id={pid}  模型={ckpt}  {w}x{h}  seed={seed}")

    t0 = time.time()
    images = None
    while time.time() - t0 < 900:
        hist = get(f"/history/{pid}")
        if pid in hist:
            outputs = hist[pid].get("outputs", {})
            for node in outputs.values():
                if node.get("images"):
                    images = node["images"]
                    break
            if images:
                break
        time.sleep(2)

    if not images:
        print("未拿到图片（超时或失败）")
        return 3

    img = images[0]
    url = (f"{HOST}/view?filename={urllib.parse.quote(img['filename'])}"
           f"&subfolder={urllib.parse.quote(img.get('subfolder', ''))}&type={img.get('type', 'output')}")
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with urllib.request.urlopen(url, timeout=120) as r, open(args.out, "wb") as f:
        f.write(r.read())
    print(f"已保存 {args.out}  ({os.path.getsize(args.out)} bytes)  用时 {time.time() - t0:.1f}s")
    print(f"SEED={seed}")
    return 0


if __name__ == "__main__":
    import urllib.parse  # noqa: E402
    sys.exit(main())
