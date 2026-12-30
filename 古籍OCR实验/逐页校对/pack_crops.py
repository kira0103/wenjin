"""在制包机将这轮已核过的 PNG 局部转成可移交的 WebP，不改书影、字位或判读。"""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json, zipfile
from PIL import Image
from source import CACHE, OUT, image, read, write

RUN = CACHE/"GPT逐条核图"
BASE = OUT/"跨机资料"
# 这四处跨页题头还需看上一页末栏。
PREVIOUS = {2503:2544,2792:2929,3349:3681,3563:3917}

def compress(img):
    b=BytesIO()
    img.save(b,format="WEBP",quality=75,method=3)
    return b.getvalue()

def encode(row):
    ident=row["id"]
    first=read(RUN/"结果"/(ident+".json"))
    png=RUN/"原图局部"/first["picture"]
    if (first["id"]!=ident or first["g"]!=row["g"] or
            sha256(png.read_bytes()).hexdigest()!=first["sha256"]):
        raise ValueError(ident)
    rect=first["rect"]
    x,y,w,h=rect
    if any(a<x or b<y or a+u>x+w or b+v>y+h for a,b,u,v in row["boxes"]):
        raise ValueError(("字框越界",ident))
    with Image.open(png) as img:
        if img.size!=(w,h):raise ValueError(("图片尺寸不符",ident))
        content=compress(img)
    info={"g":row["g"], "rect":rect, "sha256":sha256(content).hexdigest()}
    items={ident+".webp":content}
    if row["index"] in PREVIOUS:
        g=PREVIOUS[row["index"]]
        assert g==row["g"]-1
        with Image.open(image(g)) as img:
            items[ident+"-prev.webp"]=compress(img.crop((0,0,485,img.height)))
        info["prev"]=g
    return ident,info,items

def run():
    rows=read(RUN/"清单.json")
    assert len({r["id"] for r in rows})==len(rows)==4524
    BASE.mkdir(exist_ok=True,parents=True)
    sources={}
    for r in rows:
        sources[str(r["g"])]=r["sourceSha"]
    data={"schema":1,"sources":sources,"images":{}}
    total=0
    with ThreadPoolExecutor(6) as pool:
        for j in range(0,len(rows),128):
            name=f"局部{j//128+1:02}.zip"
            dest=BASE/name
            tmp=dest.with_suffix(".tmp")
            with zipfile.ZipFile(tmp,"w") as z:
                for ident,info,items in pool.map(encode,rows[j:j+128]):
                    data["images"][ident]=dict(info,pack=name)
                    for key,buf in items.items():
                        z.writestr(zipfile.ZipInfo(key),buf)
            with zipfile.ZipFile(tmp) as z:
                if z.testzip():raise ValueError(name)
            tmp.replace(dest)
            total+=dest.stat().st_size
            print(name,len(data["images"]),total,flush=True)
    write(BASE/"图录.json",data)

if __name__=="__main__":
    run()
