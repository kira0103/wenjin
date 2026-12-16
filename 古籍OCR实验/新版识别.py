"""本机 CUDA 上的 PaddleOCR-VL 1.8 识别入口。--compare 用完全相同的输入复跑 1.6。"""
import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image
import torch
import transformers
from transformers import AutoModelForImageTextToText, AutoProcessor
from 评测 import columns

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "运行缓存"
LAB = ROOT / "结果/卷三十三复验"
OUT = LAB / "VL1.8"
WEIGHTS = {
    "1.8": CACHE / "PaddleOCR-VL-1.8",
    "1.6": ROOT.parent / "中华再造善本_合璧事类备要/_analysis/ocr_pilot/models/PaddleOCR-VL-1.6",
}


def recognize(image, model, processor, limit, use_cache):
    conversation = [dict(role="user", content=[
        dict(type="image", image=image), dict(type="text", text="OCR:")])]
    size = dict(shortest_edge=processor.image_processor.size["shortest_edge"], longest_edge=1003520)
    inputs = processor.apply_chat_template(
        conversation, add_generation_prompt=True, tokenize=True, return_tensors="pt", return_dict=True,
        processor_kwargs={"images_kwargs": {"size": size}}).to(model.device)
    with torch.inference_mode():
        ids = model.generate(**inputs, max_new_tokens=limit, do_sample=False, use_cache=use_cache)
    generated = ids[0, inputs["input_ids"].shape[-1]:].tolist()
    if generated[-1:] == [processor.tokenizer.eos_token_id]:
        generated.pop()
    return processor.decode(generated), len(generated)


def regions(mode):
    if mode == "版面块":
        # 冻结旧版检测框，只比较识别器。仅读取坐标，不给模型传入旧读数。
        for p in range(1,6):
            page = Image.open(CACHE / f"ocr-vl16/pages/{p}.png").convert("RGB")
            layout = json.loads((ROOT / f"结果/原始整页/p{p:02d}.json").read_bytes())
            for n,block in enumerate(layout["raw"]["res"]["parsing_res_list"],1):
                yield p,n,page.crop(block["block_bbox"])
        return
    source = {"原始分栏": LAB / "人工核验/原图", "折栏": CACHE / "折栏"}[mode]
    for p,c in columns:
        yield p,c,Image.open(source / f"p{p:02d}-c{c:02d}.png").convert("RGB")


def run(version, modes):
    path = str(WEIGHTS[version])
    print(version, transformers.__version__, torch.cuda.get_device_name(), flush=True)
    model = AutoModelForImageTextToText.from_pretrained(
        path, dtype=torch.bfloat16, local_files_only=True, use_kernels=False).eval().to("cuda")
    processor = AutoProcessor.from_pretrained(path, local_files_only=True)
    for mode in modes:
        folder = OUT / f"模型{version}" / mode
        folder.mkdir(parents=True, exist_ok=True)
        limit = 1024 if mode=="版面块" else 512
        for p,c,image in regions(mode):
            name = f"p{p:02d}-c{c:02d}"
            dest = folder / f"{name}.json"
            info = dict(page=p, column=c, model=version, transformers=transformers.__version__,
                        pixels_sha256=hashlib.sha256(image.tobytes()).hexdigest())
            if mode == "版面块":
                info["use_cache"] = True
            if dest.exists():
                saved = json.loads(dest.read_bytes())
                if all(saved.get(k) == v for k,v in info.items()):
                    continue
            text, tokens = recognize(image, model, processor, limit, mode == "版面块")
            tmp = dest.with_suffix(".tmp")
            tmp.write_text(json.dumps(dict(**info, text=text, tokens=tokens), ensure_ascii=False), encoding="utf-8")
            tmp.replace(dest)
            if c==1 or tokens>=limit:
                print(version, mode, p, c, tokens, text[:18], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--compare", action="store_true")
    parser.add_argument("--views", nargs="+", choices=["原始分栏","折栏","版面块"], default=["原始分栏","折栏","版面块"])
    args = parser.parse_args()
    run("1.8", args.views)
    if args.compare:
        torch.cuda.empty_cache()
        run("1.6", args.views)
