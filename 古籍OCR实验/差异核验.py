"""用原图栏位和固定 OCR 生成复核包。归并三份读数的全部非占位差异。"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import cv2
import numpy as np

from 占位符验收 import reference, mask_reference, measure
from 同字误差 import LAB, OUT, ROOT
from 版框 import FRAMES, crop_column, zones
from 评测 import alignment, clean, columns, source_lines
from 用户勘误 import reviewed
from 三读复核 import edit_format

DEST=LAB/"人工核验"
NAMES=("自动冻结稿","留页冻结稿","已有参照校读稿")
PDF=ROOT.parent/"中华再造善本_合璧事类备要/02_影印/按卷_v6/xj-033.pdf"


def digest(s):
    return sha256(s.encode("utf-8")).hexdigest()


def write(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=1),encoding="utf-8")


def prepare():
    for src,dst in [("脱稿古文择读",NAMES[0]),("留页古文择读",NAMES[1])]:
        pages=edit_format(json.loads((LAB/f"{src}.json").read_bytes())["pages"],keep_scan_headings=True)
        write(LAB/f"{dst}.json",dict(pages=pages))


def witnesses():
    return [[clean(s) for s in json.loads((LAB/f"{name}.json").read_bytes())["pages"]] for name in NAMES]


def mapped_slots(ref,hyp,mask):
    result=list("".join(" "+c for c in ref)+" ")
    result=[c if i%2 else "" for i,c in enumerate(result)]
    edits=Counter()
    for tag,i,j in alignment(ref,hyp):
        if tag=="=":continue
        if tag=="I":
            if (i in mask or i-1 in mask) and hyp[j] in "|丨〡":continue
            result[2*i]+=hyp[j]
            edits[2*i]+=1
        elif i not in mask:
            result[2*i+1]=hyp[j] if tag=="S" else ""
            edits[2*i+1]+=1
    return result,edits


def chunks(crop,subzones):
    cursor=0
    rows=[]
    for a,b in subzones:
        start=max(0,2*a-117);stop=min(crop.shape[0],2*b-117)
        if start-cursor>22:rows.append((0,cursor,crop.shape[1],start))
        mid=crop.shape[1]//2
        rows.extend(((mid+1,start,crop.shape[1]-1,stop),(1,start,mid,stop)))
        cursor=stop
    if crop.shape[0]-cursor>22:rows.append((0,cursor,crop.shape[1],crop.shape[0]))
    good=[]
    for x,y,r,b in rows:
        g=cv2.cvtColor(crop[y:b,x:r],cv2.COLOR_BGR2GRAY)
        if (g[3:-3,6:-6]<120).mean()>=.012:good.append((x,y,r,b))
    return good


def media_and_locations(ref):
    folder=DEST/"原图"
    folder.mkdir(parents=True,exist_ok=True)
    page_images={p:cv2.imdecode(np.fromfile(ROOT/f"运行缓存/ocr-vl16/pages/{p}.png",np.uint8),cv2.IMREAD_COLOR)
                 for p in range(1,6)}
    reviewed_lines=source_lines("影印校读稿")
    positions=[]
    imgs={}
    for (p,c),raw in zip(columns,reviewed_lines):
        s=clean(raw);h,n=divmod(c-1,7)
        crop=crop_column(page_images[p],FRAMES[p-1][h],n,117,1455)
        fname=f"p{p:02d}-c{c:02d}"
        cv2.imencode(".png",crop)[1].tofile(folder/f"{fname}.png")
        imgs[p,c]=crop
        boxes=chunks(crop,zones[p].get(c,[(60,726)]))
        parts=json.loads((OUT/f"细分分栏/{fname}.json").read_bytes())["parts"]
        coords=[]
        if len(parts)==len(boxes):
            for part,box in zip(parts,boxes):
                x,y,r,b=box
                n=len(clean(part))
                for j in range(n):
                    coords.append((x,y+int((b-y)*j/n),r,y+int((b-y)*(j+1)/n)))
        loc=[None]*len(s)
        if coords:
            hyp="".join(map(clean,parts))
            for tag,i,j in alignment(s,hyp):
                if tag!="I":loc[i]=coords[min(j,len(coords)-1)]
        positions.extend((p,c,xy) for xy in loc)
    photo="".join(map(clean,reviewed_lines))
    refpos=[None]*len(ref)
    for tag,i,j in alignment(photo,ref):
        if tag!="D":refpos[j]=positions[min(i,len(positions)-1)]
    assert all(refpos)
    return refpos,imgs


def make():
    DEST.mkdir(exist_ok=True)
    prepare()
    orig=reference()
    ref,accepted=reviewed(orig)
    mask=mask_reference(orig)
    assert all(a["reference_position"]-1 not in mask for a in accepted)
    hyps=witnesses()
    mapped=[mapped_slots(ref,"".join(p),mask) for p in hyps]
    summary={}
    for label,h in zip(NAMES,hyps):
        summary[label]={}
        for key,s in [("原版",orig),("已勘误",ref)]:
            score=measure(h,s,mask)
            write(DEST/f"{label}_{key}_逐字.json",score)
            summary[label][key]={k:v for k,v in score.items() if k!="groups"}
        (DEST/f"{label}.txt").write_text("\n\n".join(f"〔影印第{p}页〕\n{s}" for p,s in enumerate(h,1)),encoding="utf-8")
    pos,imgs=media_and_locations(ref)
    differences=sorted(set.union(*(set(e) for _,e in mapped)))
    blocks=[]
    for k in differences:
        pc=pos[min(k//2,len(pos)-1)][:2]
        if blocks:
            last=blocks[-1][-1]
            if pc==pos[min(last//2,len(pos)-1)][:2] and not any(j%2 for j in range(last+1,k)):
                blocks[-1].append(k);continue
        blocks.append([k])
    cases=[]
    for seq,keys in enumerate(blocks,1):
        lo=keys[0]//2;hi=(keys[-1]+1)//2
        p,c,_=pos[min(lo,len(pos)-1)]
        box=[z for pp,cc,z in pos[max(0,lo-1):min(len(pos),max(hi,lo+1)+1)] if (pp,cc)==(p,c) and z]
        name=f"p{p:02d}-c{c:02d}"
        full=f"原图/{name}.png"
        snippet=full
        if box:
            image=imgs[p,c]
            y1=max(0,min(b[1] for b in box)-105)
            y2=min(len(image),max(b[3] for b in box)+105)
            if y2-y1<len(image)*.90:
                snippet=f"原图/D{seq:03d}.png"
                cv2.imencode(".png",image[y1:y2])[1].tofile(DEST/snippet)
        options=["".join(s[keys[0]:keys[-1]+1]) for s,_ in mapped]
        cases.append(dict(id=f"D{seq:03d}",start=lo,end=hi,page=p,column=c,old=ref[lo:hi],
                    left=ref[max(0,lo-12):lo],right=ref[hi:hi+12],options=options,
                    errors=[sum(edits[k] for k in keys) for _,edits in mapped],full=full,crop=snippet))
    for n,label in enumerate(NAMES):
        assert sum(c["errors"][n] for c in cases)==summary[label]["已勘误"]["edits"]
    import os
    meta=dict(reference_hash=digest(ref),revision=15,unit="4b850137c0efe2e844d244f2",
              raw_sha256=sha256((OUT/"第15版点校稿.txt").read_bytes()).hexdigest(),
              outputs=[digest("".join(h)) for h in hyps],names=NAMES,scores=summary,
              accepted=accepted,mask=sorted(mask),reference=ref,cases=cases,pdf=os.path.relpath(PDF,DEST).replace("\\","/"))
    meta["pack"]=digest(json.dumps(meta,ensure_ascii=False,sort_keys=True))
    write(DEST/"核验清单.json",meta)
    html=(ROOT/"核验界面.html").read_text(encoding="utf-8")
    (DEST/"逐条核验.html").write_text(html.replace("__PAYLOAD__",json.dumps(meta,ensure_ascii=False).replace("<","\\u003c")),encoding="utf-8")
    print(len(cases),[s["已勘误"]["edits"] for s in summary.values()])


if __name__=="__main__":make()
