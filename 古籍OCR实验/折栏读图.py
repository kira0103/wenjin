"""将双行夹注依顺序展为几条短竖行，用同一张清晰方幅分别送入 Paddle 和通古。"""
import argparse
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parent
CACHE=ROOT/"运行缓存/折栏"
LAB=ROOT/"结果/卷三十三复验"


def render():
    import cv2
    import numpy as np
    from 版框 import FRAMES,crop_column,regions,zones
    from 评测 import columns
    from 重排 import trim_edges
    CACHE.mkdir(exist_ok=True)
    for p,c in columns:
        img=cv2.imdecode(np.fromfile(ROOT/f"运行缓存/ocr-vl16/pages/{p}.png",np.uint8),cv2.IMREAD_COLOR)
        h,index=divmod(c-1,7)
        strip=crop_column(img,FRAMES[p-1][h],index,117,1455)
        lanes=[]
        for region in regions(strip,zones[p].get(c,[(60,726)])):
            piece=trim_edges(region)
            gray=cv2.cvtColor(piece,cv2.COLOR_BGR2GRAY)
            profile=(gray[:,4:-4]<160).sum(axis=1)
            if np.count_nonzero(profile>3)<8:continue
            # 宽标题与窄小字分别按实际字宽缩放，再在墨量低谷处分段。
            width=66
            scaled=cv2.resize(piece,(width,max(1,round(len(piece)*width/piece.shape[1]))),
                              interpolation=cv2.INTER_CUBIC)
            prof=(cv2.cvtColor(scaled,cv2.COLOR_BGR2GRAY)[:,4:-4]<145).sum(axis=1)
            ix=np.flatnonzero(prof>2)
            if not len(ix):continue
            a=max(0,ix[0]-4);b=min(len(prof),ix[-1]+5)
            while b-a>540:
                lo=a+380;hi=a+510
                target=lo+int(np.argmin(prof[lo:hi]))
                lanes.append(scaled[a:target]);a=target
            lanes.append(scaled[a:b])
        canvas=np.full((max(len(v) for v in lanes)+24, len(lanes)*82+20,3),247,np.uint8)
        for n,lane in enumerate(reversed(lanes)):
            canvas[12:12+len(lane),10+n*82:76+n*82]=lane
        cv2.imencode(".png",canvas)[1].tofile(CACHE/f"p{p:02d}-c{c:02d}.png")


def read(engine):
    import torch
    from PIL import Image
    from transformers import AutoModelForImageTextToText,AutoProcessor
    out=LAB/("折栏"+engine)
    out.mkdir(exist_ok=True)
    modeldir=(ROOT/"运行缓存/TongGuOCR" if engine=="通古" else
              ROOT.parent/"中华再造善本_合璧事类备要/_analysis/ocr_pilot/models/PaddleOCR-VL-1.6")
    model=AutoModelForImageTextToText.from_pretrained(str(modeldir),dtype=torch.bfloat16,local_files_only=True).eval().to("cuda")
    processor=AutoProcessor.from_pretrained(str(modeldir),local_files_only=True)
    for f in sorted(CACHE.glob("*.png")):
        path=out/f.with_suffix(".json").name
        if path.exists():continue
        image=Image.open(f).convert("RGB")
        instruction="Text Recognition:" if engine=="通古" else "OCR:"
        msg=[dict(role="user",content=[dict(type="image",image=image),dict(type="text",text=instruction)])]
        if engine=="通古":
            prompt=processor.apply_chat_template(msg,tokenize=False,add_generation_prompt=True)
            inputs=processor(text=prompt,images=[image],return_tensors="pt").to(model.device)
        else:
            inputs=processor.apply_chat_template(msg,add_generation_prompt=True,tokenize=True,
                        return_tensors="pt",return_dict=True).to(model.device)
        with torch.inference_mode():pred=model.generate(**inputs,max_new_tokens=180,do_sample=False)
        text=processor.tokenizer.decode(pred[0,inputs["input_ids"].shape[1]:],skip_special_tokens=True)
        tmp=path.with_suffix(".tmp")
        tmp.write_text(json.dumps(dict(text=text,image=f.name),ensure_ascii=False),encoding="utf-8")
        tmp.replace(path)
    print(engine,len(list(out.glob("*.json"))))


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("action",choices=["制图","通古","Paddle"])
    action=ap.parse_args().action
    if action=="制图":render()
    else:read(action)
