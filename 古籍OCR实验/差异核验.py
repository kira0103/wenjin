"""用最新工作台正文生成单份 OCR 的逐字差异及对应影印。"""
from hashlib import sha256
import json
from pathlib import Path
import cv2
import numpy as np

from 占位符验收 import mask_reference
from 导出对照 import export_current
from 同字误差 import LAB, OUT, ROOT
from 版框 import FRAMES, crop_column, zones
from 评测 import alignment, clean, columns, source_lines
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


def media_and_locations(ref,folder):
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
        if not (folder/f"{fname}.png").exists():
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


def review_history(meta,folder=DEST):
    """保存历次直比清单，以冻结的 OCR 字位寻找同一条差异，拒绝有歧义的重复项。"""
    from collections import Counter
    archive=folder/"直比归档"
    archive.mkdir(exist_ok=True)
    current=folder/"直比清单.json"
    if current.exists():
        prior=json.loads(current.read_bytes())
        if prior["pack"]!=meta["pack"]:
            path=archive/f'第{prior["revision"]}版-{prior["pack"][:16]}.json'
            if not path.exists():
                path.write_bytes(current.read_bytes())

    def key(c):
        return (c["page"],c["column"],c["out_pos"],c["old"],c["options"][0])
    counts=Counter(map(key,meta["cases"]))
    lookup={key(c):c["id"] for c in meta["cases"] if counts[key(c)]==1}
    history=[]
    # 同一版本可能因 OCR 或版面更新生成多份清单，后归档的判读优先。
    for path in sorted(archive.glob("*.json"),key=lambda p:(p.stat().st_mtime_ns,p.name)):
        old=json.loads(path.read_bytes())
        tag=old.pop("pack")
        if old["unit"]!=meta["unit"] or tag==meta["pack"] or old["revision"]>meta["revision"]:
            continue
        if tag!=digest(json.dumps(old,ensure_ascii=False,sort_keys=True)):
            raise ValueError(f"旧版清单校验失败 {path}")
        counts=Counter(map(key,old["cases"]))
        ids={c["id"]:lookup[key(c)] for c in old["cases"]
             if old["ocr_sha256"]==meta["ocr_sha256"] and counts[key(c)]==1 and key(c) in lookup}
        retired={c["id"]:{k:c[k] for k in ("page","column","out_pos","old","options","left","right","full")}
                 for c in old["cases"] if c["id"] not in ids}
        history.append(dict(pack=tag,revision=old["revision"],ids=ids,retired=retired))
    return sorted(history,key=lambda h:h["revision"])


def make():
    """只比较工作台正文和同一份 OCR。判读文件不参与生成和计分。"""
    import os
    from datetime import datetime, timedelta, timezone
    from 字位判定 import evaluate
    from 污损定位 import locate
    from 词条对齐 import align_entries
    from 重文还原 import run as restore

    DEST.mkdir(exist_ok=True)
    ocr=LAB/"VL1.8/模型1.8/校对旧稿保留卷首.json"
    pages=json.loads(ocr.read_bytes())["pages"]
    assert len(pages)==5 and all(pages)
    before="".join(map(clean,pages))
    restored=restore(pages)
    hyp=restored["text"]
    origins=restored["origins"]
    assert restored["source_sha256"]==digest(before)
    # 只有还原工作完成后才取工作台正文。符号位用于解释差异，不免计。
    raw,source=export_current()
    ref=clean(raw)
    mask=set(mask_reference(ref))
    _,old_trace=align_entries(raw,before,mask)
    old_score=evaluate(pages,ref,set(),trace=old_trace)
    entries,trace=align_entries(raw,hyp,mask,restored["headings"])
    score=evaluate([hyp],ref,mask,trace=trace,require_restored=True)
    positions,images=media_and_locations(ref,DEST/"原图")
    entry_at={}
    for index,entry in enumerate(entries):
        for _,i,j in trace[entry["first"]:entry["last"]]:
            entry_at[i,j]=index
    edits=sorted((row for rows in score["groups"].values() for row in rows),
                 key=lambda row:(row["ref_pos"],row["out_pos"]))
    cases=[]
    for seq,row in enumerate(edits,1):
        i,j=row["ref_pos"]-1,row["out_pos"]-1
        index=entry_at[i,j]
        entry=entries[index]
        start=entry["start"]
        limit=start+len(entry["text"])
        end=i+len(row["ref"])
        assert ref[i:end]==row["ref"] and hyp[j:j+len(row["out"])]==row["out"]
        assert row["ref"]!=row["out"]
        page,column,box=positions[min(i,limit-1)]
        full=f"原图/p{page:02d}-c{column:02d}.png"
        crop=full
        if box:
            image=images[page,column]
            # 原图估位，保留前后几字；无法定位时显示整栏。
            y1=max(0,box[1]-175)
            y2=min(len(image),box[3]+175)
            if y2>y1:
                data=cv2.imencode(".png",image[y1:y2])[1].tobytes()
                crop=f"原图/直比-{sha256(data).hexdigest()[:16]}.png"
                if not (DEST/crop).exists():
                    (DEST/crop).write_bytes(data)
        char=row["ref"] or row["out"]
        cases.append(dict(id=f"A{seq:03d}",page=page,column=column,full=full,crop=crop,
                     start=i,end=end,old=row["ref"],options=[row["out"]],out_pos=origins[j]+1,restored_pos=j+1,
                     entry=index,left=ref[max(start,i-12):i],right=ref[end:min(limit,end+12)],
                     ocr_left=hyp[max(entry["out_start"],j-12):j],
                     ocr_right=hyp[j+len(row["out"]):min(entry["out_end"],j+len(row["out"])+12)],
                     char=char,count=len(score["groups"][char]),category=row["category"]))
    assert len(cases)==score["edits"] and len({r["char"] for r in cases})==score["types"]
    ids={(c["start"],c["restored_pos"]-1):c["id"] for c in cases}
    ignored={(r["ref_pos"]-1,r["out_pos"]-1):r["reason"] for r in score["ignored"]}
    previews=[]
    for entry in entries:
        start=entry["start"]
        locs=positions[start:start+len(entry["text"])]
        entry["columns"]=list(dict.fromkeys((p,c) for p,c,_ in locs))
        # 无差异的词条也能点开。跨栏的条目依原书顺序从右向左并排展示。
        slices=[]
        for page,col in entry["columns"]:
            rects=[box for p,c,box in locs if (p,c)==(page,col) and box]
            height,width=images[page,col].shape[:2]
            top=max(0,min(r[1] for r in rects)-30) if rects else 0
            bottom=min(height,max(r[3] for r in rects)+30) if rects else height
            slices.append([width,top,bottom])
        previews.append(slices)
        cells=[]
        for op,i,j in trace[entry["first"]:entry["last"]]:
            if op!="D" and j in restored["removed"]:
                moved,event_id=restored["removed"][j]
                cells.extend([["","","","读序",ch,event_id] for ch in moved])
            display=ignored.get((i,j),"")
            if i in mask and op!="I":
                display="竖划占位"
            case_id=ids.get((i,j),"")
            tag=restored["tags"][j] if op!="D" else None
            if tag is not None:
                display=restored["events"][tag]["kind"]
            assert (op=="=")==(not case_id)
            cells.append([ref[i] if op!="I" else "",hyp[j] if op!="D" else "",case_id,display,
                          restored["source_cells"][j] if op!="D" else "",tag])
        entry["cells"]=cells
        if "heading" in entry:
            head=cells[:entry["title_cells"]]
            assert "".join(c[0] for c in head)==clean(entry["name"])
            assert "".join(c[1] for c in head)==entry["heading"]["title"]
            entry["title_ids"]=[c[2] for c in head if c[2]]
        entry["ids"]=[cell[2] for cell in cells if cell[2]]
        assert "".join(v[0] for v in cells)==entry["text"]
        assert "".join(v[1] for v in cells)==hyp[entry["out_start"]:entry["out_end"]]
    assert [k for entry in entries for k in entry["ids"]]==[c["id"] for c in cases]
    assert "".join(c[4] for e in entries for c in e["cells"])==before
    created=datetime.fromisoformat(source["created_at"]).astimezone(timezone(timedelta(hours=8)))
    summary={k:v for k,v in score.items() if k not in ("groups","ignored")}
    meta=dict(kind="direct-v1",revision=source["revision"],unit=source["unit_id"],
              saved=created.strftime("%Y-%m-%d %H:%M:%S"),raw_sha256=source["sha256"],
              model="PaddleOCR-VL 1.8 · 词条重文还原",ocr_sha256=digest(before),
              restored_sha256=digest(hyp),events=restored["events"],
              baseline={k:old_score[k] for k in ("N","edits","types","cer_percent","type_percent")},
              ocr=os.path.relpath(ocr,DEST).replace(os.sep,"/"),score=summary,
              reference=ref,mask=sorted(mask),cases=cases,entries=entries,
              pdf=os.path.relpath(PDF,DEST).replace(os.sep,"/"))
    meta["pack"]=digest(json.dumps(meta,ensure_ascii=False,sort_keys=True))
    # 污损提示在直比结果之外，调整标框不会重置本版的判读或改变分数。
    damage=locate(meta,images)
    history=review_history(meta)
    write(DEST/"疑似污损.json",dict(revision=meta["revision"],pack=meta["pack"],
          cases=[dict(c,**damage[c["id"]]) for c in cases if c["id"] in damage]))
    html=(ROOT/"核验界面.html").read_text(encoding="utf-8")
    html=html.replace("__SLICES__",json.dumps(previews))
    payload=json.dumps(meta,ensure_ascii=False).replace("<","\\u003c")
    html=html.replace("__DAMAGE__",json.dumps(damage,ensure_ascii=False))
    html=html.replace("__HISTORY__",json.dumps(history).replace("<","\\u003c")).replace("__PAYLOAD__",payload)
    target=DEST/"逐条核验.html"
    from 卷导航 import attach
    html=attach(html,target)
    write(DEST/"直比清单.json",meta)
    repeat_report(meta)
    temp=target.with_suffix(".html.tmp")
    temp.write_text(html,encoding="utf-8")
    temp.replace(target)
    print(f'工作台第 {meta["revision"]} 版 · {score["edits"]} 处差异 · {score["types"]} 种 · {target}')
    return target


def repeat_report(meta):
    from collections import Counter
    events=[e for e in meta["events"] if e["kind"]!="读序"]
    counts=Counter(e["state"] for e in events)
    rows=[f'# 续集第三十三卷重文核验 · 工作台第 {meta["revision"]} 版','',
          '两轮使用同一份 PaddleOCR-VL 1.8 合并稿和同一版点校稿。忽略标点与空白。差异包括字形差别和点校稿待核处。','',
          '|阶段|计分字数|逐字差异|逐字准确率|差异字种|去重差异率|','|---|---:|---:|---:|---:|---:|']
    for name,s in [('还原前，已确认的叠字符按等价计',meta["baseline"]),('校正读序并还原，所有符号位按实字计',meta["score"])]:
        rows.append(f'|{name}|{s["N"]}|{s["edits"]}|{100-s["cer_percent"]:.2f}%|{s["types"]}|{s["type_percent"]:.2f}%|')
    rows+=['',f'共定位 {len(events)} 组符号，改写 {counts["已还原"]} 组，已有展开 {counts["已有展开"]} 组，保留待核 {counts["待核"]} 组。改写和已有展开只描述操作，是否正确要看对照结果。','',
           '竖划依大字题头还原，叠字符重复前字。部分题头边界、分段复用顺序及两处形似「二」的叠字符按本卷版面标定。读序调整单列，∅ 表示该处无字。','',
           '|页·右起栏|题头或前字|符号|还原前|还原后|处理|与点校稿对照|','|---|---|---|---|---|---|---|']
    for n,e in enumerate(meta["events"]):
        cells=[c for entry in meta["entries"] for c in entry["cells"] if c[5]==n]
        check="".join(c[0] for c in cells)
        status="一致" if check==e["after"] else f'点校稿作「{check or "∅"}」'
        if e["kind"]=="读序" or not cells:
            status="见词条对照"
        rows.append("|"+"|".join([f'{e["page"]}·{e["column"]}',e["heading"],e["symbol"].replace("|","丨") or "读序",
                                  e["before"] or "∅",e["after"] or "∅",e["state"],status])+"|")
    words=[e for e in meta["entries"] if e["kind"]=="词条"]
    paired=[e for e in words if "heading" in e]
    different=[e for e in paired if e["title_ids"]]
    rows+=["","## 词条题头与释文","",
           f'点校稿按缩进、换行及题名后的空格分出 {len(words)} 个词条。影印按本卷分区区分单行大字和双行小字，配对 {len(paired)} 条。题头有差异的共 {len(different)} 条，涉及 {sum(len(e["title_ids"]) for e in different)} 个字位。', "",
           "|点校稿题头|OCR 大字|题头差异|释文差异|","|---|---|---:|---:|"]
    for e in paired:
        n=len(e["title_ids"])
        rows.append(f'|{e["name"]}|{e["heading"]["title"]}|{n}|{len(e["ids"])-n}|')
    (DEST/"重文核验报告.md").write_text("\n".join(rows)+"\n",encoding="utf8")


if __name__=="__main__":
    import sys
    target=make()
    if "--open" in sys.argv:
        import webbrowser
        webbrowser.open(target.as_uri())
