"""用 Windows 本地 Transformers CUDA 后端读取重文号两侧的短字串和大字词头。"""
from pathlib import Path
import json
import torch
from PIL import Image
from transformers import AutoModelForImageTextToText,AutoProcessor

root=Path(__file__).resolve().parent
jobs=root/"运行缓存/重文分段"
dest=root/"结果/卷三十三复验/重文分段读数"
dest.mkdir(parents=True,exist_ok=True)


def main():
    modeldir=root.parent/"中华再造善本_合璧事类备要/_analysis/ocr_pilot/models/PaddleOCR-VL-1.6"
    model=AutoModelForImageTextToText.from_pretrained(str(modeldir),dtype=torch.bfloat16,
                  local_files_only=True).eval().to("cuda")
    processor=AutoProcessor.from_pretrained(str(modeldir),local_files_only=True)
    for f in sorted(jobs.glob("*.png")):
        path=dest/f"{f.stem}.json"
        if path.exists():continue
        image=Image.open(f).convert("RGB")
        msg=[dict(role="user",content=[dict(type="image",image=image),dict(type="text",text="OCR:")])]
        inputs=processor.apply_chat_template(msg,add_generation_prompt=True,tokenize=True,
                 return_tensors="pt",return_dict=True).to(model.device)
        with torch.inference_mode():output=model.generate(**inputs,do_sample=False,max_new_tokens=96)
        text=processor.decode(output[0][inputs["input_ids"].shape[-1]:],skip_special_tokens=True)
        tmp=path.with_suffix(".tmp")
        tmp.write_text(json.dumps(dict(image=f.name,text=text),ensure_ascii=False),encoding="utf-8")
        tmp.replace(path)
        print(f.stem,flush=True)


if __name__=="__main__":main()
