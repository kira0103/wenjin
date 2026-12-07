"""以图像连通域检出双行小字中独占一个字位的竖划，保留图块和顺序。"""
import json
from pathlib import Path
import cv2
import numpy as np
from 版框 import FRAMES,crop_column,regions,zones

root=Path(__file__).resolve().parent
jobs=root/"运行缓存/重文分段"


def marks(region):
    gray=cv2.cvtColor(region,cv2.COLOR_BGR2GRAY)
    h,w=gray.shape
    binary=(gray<145).astype(np.uint8)
    _,_,stats,_=cv2.connectedComponentsWithStats(binary)
    boxes=[]
    for x,y,ww,hh,area in stats[1:]:
        if not (17<=hh<=55 and 2<=ww<=15 and hh>=ww*2.8 and abs(x+ww/2-w/2)<w*.29):
            continue
        # 测量字幅中心的其他墨迹，排除恰好竖直的部首。
        band=binary[max(0,y-4):min(h,y+hh+4),6:w-6]
        if abs(int(band.sum())-area)>max(12,area*.12):continue
        boxes.append((int(x),int(y),int(ww),int(hh)))
    return sorted(boxes,key=lambda b:b[1])


def prepare():
    jobs.mkdir(parents=True,exist_ok=True)
    records=[]
    heading=""
    for p,halves in enumerate(FRAMES,1):
        page=cv2.imdecode(np.fromfile(root/f"运行缓存/ocr-vl16/pages/{p}.png",np.uint8),cv2.IMREAD_COLOR)
        for col in range(1,15):
            src=root/f"结果/细分分栏/p{p:02d}-c{col:02d}.json"
            if not src.exists():continue
            parts=json.loads(src.read_bytes())["parts"]
            crop=crop_column(page,halves[(col-1)//7],(col-1)%7,117,1455)
            current=[]
            for region in regions(crop,zones[p].get(col,[(60,726)])):
                gray=cv2.cvtColor(region,cv2.COLOR_BGR2GRAY)
                if (gray[3:-3,6:-6]<120).mean()<.012:continue
                idx=len(current)
                text=parts[idx]
                if region.shape[1]>85:
                    lines=[s.strip() for s in text.splitlines() if s.strip()]
                    if lines: heading=lines[-1]
                    labelpath=jobs/f"h{p}-c{col:02d}-r{idx:02d}.png"
                    cv2.imencode(".png",region)[1].tofile(labelpath)
                boxes=marks(region) if region.shape[1]<85 else []
                rec=dict(page=p,col=col,region=idx,raw=text,heading=heading,wide=region.shape[1]>85,
                         boxes=boxes,pieces=[])
                if boxes:
                    start=0
                    for k,box in enumerate(boxes+[None]):
                        stop=box[1] if box else region.shape[0]
                        strip=region[start:stop]
                        if len(strip)>=10 and (gray[start:stop,7:-7]<135).sum()>40:
                            name=f"p{p}-c{col:02d}-r{idx:02d}-s{k}.png"
                            buf=cv2.copyMakeBorder(strip,5,5,10,10,cv2.BORDER_CONSTANT,value=(245,245,245))
                            cv2.imencode(".png",buf)[1].tofile(jobs/name)
                            rec["pieces"].append(name)
                        if box:rec["pieces"].append("丨");start=box[1]+box[3]
                current.append(rec)
            assert len(current)==len(parts)
            records.extend(current)
    (jobs/"分段.json").write_text(json.dumps(records,ensure_ascii=False,indent=1),encoding="utf-8")
    print("detected",sum(len(r["boxes"]) for r in records),"marks")
    for r in records:
        if r["boxes"]: print(r["page"],r["col"],r["heading"],r["raw"].replace("\n",""),len(r["boxes"]))


if __name__=="__main__":prepare()
