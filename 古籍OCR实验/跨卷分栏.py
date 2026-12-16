"""跨卷实验。按扫描版框估计每半叶七栏的上下边界。"""
import json
from pathlib import Path
import cv2
import numpy as np
import pymupdf
from 版框 import crop_column

ROOT=Path(__file__).resolve().parent
OUT=ROOT/"结果/跨卷复测"
CACHE=ROOT/"运行缓存/跨卷"
PDF=ROOT.parent/"中华再造善本_合璧事类备要/02_影印/按卷_v6"


def read(p):
    return json.loads(p.read_bytes())


def save(p,x):
    p.parent.mkdir(exist_ok=True,parents=True)
    tmp=p.with_suffix(".tmp")
    tmp.write_text(json.dumps(x,ensure_ascii=False,indent=1),encoding="utf8")
    tmp.replace(p)


def samples():
    return read(OUT/"抽样.json")["volumes"]


def key(v):
    return Path(v["pdf"]).stem


def line(proj,expected,tol):
    l=max(0,int(expected-tol))
    return l+int(proj[l:int(expected+tol)].argmax())


def edges(mask,top,bottom,side):
    h=bottom-top
    w=mask.shape[1]
    rows=(mask[top-10:top+11].sum(0)>=2)|(mask[bottom-10:bottom+11].sum(0)>=2)
    span=np.where(np.convolve(rows*1.,np.ones(42),"same")>29)[0]
    a,b=span.min()-8,span.max()+8
    if b-a<h*1.28:
        a=b-round(h*1.33)
    pitch=(b-a)/14.4
    s=a+pitch*.045 if side else b-pitch*7.045
    q=mask[top+5:bottom-5].mean(0)
    q=np.convolve(q,np.ones(5)/5,"same")
    left=np.arange(round(s-.215*pitch),round(s+.215*pitch))[:,None]
    width=np.arange(round(pitch*6.73),round(pitch*7.27))[None,:]
    scores=sum(q[np.round(left+i*width/7).astype(int)] for i in range(8))
    scores-=1.3*(abs(left-s)+abs(left+width-s-7*pitch))/pitch
    scores[(abs(left-s)>.15*pitch)|(abs(left+width-s-7*pitch)>.15*pitch)]=-100
    a,b=np.unravel_index(scores.argmax(),scores.shape)
    l=int(left[a,0]);r=l+int(width[0,b])
    ends=[]
    for y in (top,bottom-h//3):
        x=mask[y+4:y+h//3-4].mean(0)
        x=np.convolve(x,np.ones(4)/4,"same")
        centers=np.linspace(l,r,8)
        found=np.array([line(x,c,11) for c in centers])
        ok=x[found]>.28
        if ok.sum()>=4:
            t,m=np.polyfit(np.arange(8)[ok],found[ok],1)
            ends.extend([round(m),round(m+7*t)])
        else:
            ends.extend([l,r])
    if any(abs(x-s-(i%2)*pitch*7)>.19*pitch for i,x in enumerate(ends)):
        return [round(s),round(s+7*pitch)]*2
    return ends


def write_image(p,im):
    p.parent.mkdir(exist_ok=True,parents=True)
    cv2.imencode(".png",im)[1].tofile(p)


def prepare():
    for v in samples():
        folder=CACHE/key(v)
        meta=[]
        with pymupdf.open(PDF/v["pdf"]) as doc:
            assert len(doc)==v["pages"]
            for p,page in enumerate(doc,1):
                (obj,)=page.get_images()
                src=cv2.imdecode(np.frombuffer(doc.extract_image(obj[0])["image"],np.uint8),1)
                gray=cv2.cvtColor(src,cv2.COLOR_BGR2GRAY)
                mask=gray<143
                y=mask.sum(1)
                top=line(y,180,130)
                bottom=line(y,1390,120)
                frames=[edges(mask,top,bottom,k) for k in range(2)]
                print(key(v),p,top,bottom,frames)
                cols=[]
                for k,f in enumerate(frames):
                    half=[]
                    for n in range(7):
                        c=k*7+n+1
                        im=crop_column(src,f,n,top+5,bottom-5)
                        g=cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)
                        ink=(g[4:-4,10:-10]<128).mean()
                        # 卷末另版藏书题记从中下部起，不与正文混读。
                        if ink<.021 or (p==len(doc) and (g[:len(g)//3,9:-9]<136).mean()<.055):continue
                        cols.append(c)
                        half.append(im)
                        write_image(OUT/key(v)/"原图"/f"p{p:02d}-c{c:02d}.png",im)
                    if half:
                        write_image(folder/"半叶"/f"p{p:02d}-c{k+1:02d}.png",np.hstack(half[::-1]))
                meta.append(dict(page=p,frames=frames,top=top,bottom=bottom,columns=cols))
        save(folder/"版框.json",meta)


if __name__=="__main__":
    prepare()
