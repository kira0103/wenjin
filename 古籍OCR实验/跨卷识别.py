"""跨卷 CUDA 推理，仅读图和本地模型，按图像摘要断点续跑。"""
from pathlib import Path
import json,hashlib,time,sys,re
from PIL import Image,ImageOps
from 新版识别 import WEIGHTS,CACHE as WEIGHT_ROOT,torch,AutoProcessor,AutoModelForImageTextToText
from 评测 import clean

ROOT=Path(__file__).resolve().parent
OUT=ROOT/"结果/跨卷复测"
CACHE=ROOT/"运行缓存/跨卷"


def read(p):
    return json.loads(p.read_bytes())


def jobs(view):
    for v in read(OUT/"抽样.json")["volumes"]:
        k=Path(v["pdf"]).stem
        if view=="大字":
            for code in read(CACHE/k/"大字目录.json"):
                yield k,code,CACHE/k/view/(code+".png")
            continue
        for row in read(CACHE/k/"版框.json"):
            for c in (sorted({(i-1)//7+1 for i in row["columns"]}) if view.endswith("半叶") else row["columns"]):
                f=f'p{row["page"]:02d}-c{c:02d}'
                source={"原栏":OUT/k/"原图","校栏":OUT/k/"通用P0/原图"}.get(view,CACHE/k/view)
                im=source/(f+".png")
                yield k,f,im


def run(version,views):
    tong=version=="通古"
    path=WEIGHT_ROOT/"TongGuOCR" if tong else WEIGHTS[version]
    print(version,torch.cuda.get_device_name(),flush=True)
    model=AutoModelForImageTextToText.from_pretrained(str(path),dtype=torch.bfloat16,local_files_only=True,use_kernels=False).eval().to("cuda")
    processor=AutoProcessor.from_pretrained(str(path),local_files_only=True)
    processor.tokenizer.padding_side="left"
    chat=[dict(role="user",content=[dict(type="image"),dict(type="text",text="Text Recognition:" if tong else "OCR:")])]
    prompt=processor.apply_chat_template(chat,tokenize=False,add_generation_prompt=True)
    def generate(images,limit):
        kw={} if tong else dict(size=dict(shortest_edge=processor.image_processor.size["shortest_edge"],longest_edge=1003520))
        inputs=processor(text=[prompt]*len(images),images=images,padding=True,return_tensors="pt",**kw).to(model.device)
        with torch.inference_mode():
            ids=model.generate(**inputs,max_new_tokens=limit,do_sample=False,use_cache=True)
        rows=ids[:,inputs["input_ids"].shape[1]:].tolist()
        return [re.sub(r"<[a-z_]+(?:\|[a-z_]+)?>","\n",processor.tokenizer.decode(row,skip_special_tokens=True)) for row in rows]
    for view in views:
        work=[]
        for k,f,im in jobs(view):
            dest=CACHE/k/(version+view)/(f+".json")
            sha=hashlib.sha256(im.read_bytes()).hexdigest()
            if dest.is_file():
                cached=read(dest)
                if cached["sha"]==sha and cached["model"]==version and cached["view"]==view:continue
            work.append((im,dest,sha))
        begin=time.time()
        size=6 if view.endswith("半叶") else 24
        i=0
        while i<len(work):
            batch=work[i:i+size]
            images=[]
            for p,d,sha in batch:
                im=Image.open(p).convert("RGB")
                if tong:
                    im=ImageOps.expand(im,border=8,fill=(247,244,231))
                    if im.width*im.height>1048576:
                        scale=(1048576/(im.width*im.height))**.5
                        im=im.resize((int(im.width*scale),int(im.height*scale)),Image.Resampling.LANCZOS)
                images.append(im)
            try:
                lines=generate(images,600 if view.endswith("半叶") else 27 if view=="大字" else 145)
            except Exception as exc:
                if size<=1:raise
                print(type(exc),str(exc)[:330],flush=True)
                size//=2
                torch.cuda.empty_cache()
                continue
            for (p,d,sha),s in zip(batch,lines):
                d.parent.mkdir(exist_ok=True)
                tmp=d.with_suffix(".tmp")
                tmp.write_text(json.dumps(dict(text=s,sha=sha,model=version,view=view),ensure_ascii=False),encoding="utf8")
                tmp.replace(d)
            i+=len(batch)
            print(version,view,i,len(work),round(time.time()-begin,1),[len(clean(s)) for s in lines],lines[0][:18],flush=True)


if __name__=="__main__":
    run(sys.argv[1],sys.argv[2:])
