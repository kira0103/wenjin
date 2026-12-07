"""在 Paddle 的版面块上用本地通古模型重读，输入仅为影印像素和检测框。"""
import json
from pathlib import Path
import re
from PIL import Image,ImageOps
import torch
from transformers import AutoModelForImageTextToText,AutoProcessor

root=Path(__file__).resolve().parent
model_dir=root/"运行缓存/TongGuOCR"
dest=root/"结果/卷三十三复验/通古版面块"


def main():
    assert torch.cuda.is_available()
    model=AutoModelForImageTextToText.from_pretrained(str(model_dir),dtype=torch.bfloat16,
              local_files_only=True).eval().to("cuda")
    processor=AutoProcessor.from_pretrained(str(model_dir),local_files_only=True)
    chat=[dict(role="user",content=[dict(type="image"),dict(type="text",text="Text Recognition:")])]
    prompt=processor.apply_chat_template(chat,tokenize=False,add_generation_prompt=True)
    dest.mkdir(parents=True,exist_ok=True)
    for p in range(1,6):
        page=Image.open(root/f"运行缓存/ocr-vl16/pages/{p}.png").convert("RGB")
        blocks=json.loads((root/f"结果/原始整页/p{p:02d}.json").read_bytes())["raw"]["res"]["parsing_res_list"]
        for i,b in enumerate(blocks,1):
            path=dest/f"p{p:02d}-{i:02d}.json"
            if path.exists():continue
            box=b["block_bbox"]
            img=ImageOps.expand(page.crop(box),border=8,fill=(247,244,231))
            if img.width*img.height>1048576:
                scale=(1048576/(img.width*img.height))**.5
                img=img.resize((int(img.width*scale),int(img.height*scale)),Image.Resampling.LANCZOS)
            inputs=processor(text=prompt,images=[img],return_tensors="pt").to(model.device)
            with torch.inference_mode():
                pred=model.generate(**inputs,max_new_tokens=700,do_sample=False)
            ids=pred[0,inputs["input_ids"].shape[1]:]
            text=processor.tokenizer.decode(ids,skip_special_tokens=True)
            text=re.sub(r"<[a-z_]+(?:\|[a-z_]+)?>","\n",text)
            tmp=path.with_suffix(".tmp")
            tmp.write_text(json.dumps(dict(page=p,block=i,box=box,text=text,generated_tokens=len(ids)),
                                      ensure_ascii=False),encoding="utf-8")
            tmp.replace(path)
            print(p,i,len(text),text[:24],flush=True)


if __name__=="__main__":main()
