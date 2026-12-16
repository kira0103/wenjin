"""基于整版栏线与栏间留白二次校正。仅依赖影印和初切坐标。"""
import cv2
import numpy as np
import pymupdf
from 跨卷分栏 import OUT,CACHE,PDF,read,save,key,samples,write_image,crop_column
from 跨卷折栏 import layout,train,load,trim_edges

def frame(ink,rough):
    # 栏线可能断裂。看窄竖线两侧是否留白，同时用七栏等距约束抑制字中竖笔。
    profile=ink.mean(axis=0)
    smooth=lambda n:np.convolve(profile,np.ones(n)/n,"same")
    line=smooth(2)
    score=np.maximum(0,line-.14)*1.25 - .85*smooth(11)-.45*smooth(17)
    score+=np.maximum(0,.095-smooth(5))
    score=np.convolve(score,[.15,.7,.15],"same")
    w=(rough[1]-rough[0])/7
    limit=round(.36*w)
    step=np.arange(-limit,limit+1)
    l,r=step[:,None],step[None,:]
    centers=np.linspace(rough[0],rough[1],8)
    total=0
    for i,c in enumerate(centers):
        u=np.rint(c+l*(7-i)/7+r*i/7).astype(int)
        s=np.maximum.reduce([score[(u+d).clip(0,len(score)-1)]-.025*abs(d) for d in (-2,-1,0,1,2)])
        total+=np.clip(s,-.22,.27)
    total-=.23*(abs(l)+abs(r)+abs(l-r))/w
    a,b=np.unravel_index(np.argmax(total),total.shape)
    return np.array(rough)+[step[a],step[b]]


def refine(img,guess,top,bottom):
    mid=(bottom-top)//2
    a,b,c,d=guess
    u=frame(img[top:top+mid],[(3*a+c)/4,(3*b+d)/4])
    v=frame(img[bottom-mid:bottom],[(a+3*c)/4,(b+3*d)/4])
    shift=np.clip(v-u,-6,6)
    return np.rint(np.r_[.5*(u+v)-shift,.5*(u+v)+shift]).astype(int).tolist()


def prepare():
    clf=train()
    for v in samples():
        k=key(v)
        folder=CACHE/k
        zones={}
        meta=[]
        with pymupdf.open(PDF/v["pdf"]) as doc:
            for r in read(folder/"版框.json"):
                page=r["page"]
                obj=doc[page-1].get_images()[0]
                src=cv2.imdecode(np.frombuffer(doc.extract_image(obj[0])["image"],np.uint8),1)
                img=cv2.cvtColor(src,cv2.COLOR_BGR2GRAY)<143
                top,bottom=r["top"]+5,r["bottom"]-5
                frames=[refine(img,f,top,bottom) for f in r["frames"]]
                meta.append(dict(r,initial=r["frames"],frames=frames))
                for side,f in enumerate(frames):
                    half=[]
                    for n in range(7):
                        c=side*7+n+1
                        if c not in r["columns"]:continue
                        name=f"p{page:02d}-c{c:02d}"
                        col=crop_column(src,f,n,top,bottom)
                        write_image(OUT/k/"通用P0/原图"/(name+".png"),col)
                        zones[name]=layout(col,clf)
                        half.append(col)
                    if half:
                        write_image(folder/"校半叶"/f"p{page:02d}-c{side+1:02d}.png",np.hstack(half[::-1]))
        save(folder/"校栏版框.json",meta)
        save(folder/"校栏分区.json",zones)
        print(k,len(zones),flush=True)


def headings():
    for v in samples():
        folder=CACHE/key(v)
        index=[]
        for name,zones in read(folder/"校栏分区.json").items():
            im=load(OUT/key(v)/"通用P0/原图"/(name+".png"))
            for i,(l,t,r,b,wide) in enumerate(zones):
                if not wide:continue
                code=f"{name}-z{i:02d}"
                cropped=trim_edges(im[t:b,l:r])
                crop=cv2.copyMakeBorder(cropped,6,6,12,12,cv2.BORDER_CONSTANT,value=(244,244,244))
                write_image(folder/"大字"/(code+".png"),crop)
                index.append(code)
        save(folder/"大字目录.json",index)


if __name__=="__main__":
    prepare()
    headings()
