"""卷三十三 OCR 后处理。仅使用识别稿、通古的竖划读数和图像分区，不读点校稿。"""
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
from itertools import combinations
import re

from 评测 import alignment,clean
from 词条对齐 import align_part
from 字位判定 import FORM_SETS

ROOT=Path(__file__).resolve().parent
LAB=ROOT/"结果/卷三十三复验"
OUT=LAB/"VL1.8"

# 原卷版面例外。序号来自「定位重文号」的分区，值是几何范围或题头下标，不含释文字。
# 按大字边界修正小字串入、跨栏题头；起点相对于该区识别串的末端。
HEAD_BOUNDS={26:(-2,0),159:(-1,0),183:(-5,-1),195:(-5,-1),203:(-3,0)}
# 部分题字分开复用或跳过某字。其他题头按整词依次展开。
PARTS={47:[-1,0,1],183:[0,2,3],190:[0,1],195:[1,2,3]}
# 影印确认形似「二」的叠字符所在小行。不能把其他「二」一概改写。
DITTO_LINES={(1,4,5),(4,3,170)}


def heading_spans(regions,spans,tong,projection,text):
    """按版面单行大字定位词头。以双行小字为释文，不使用点校稿的字数。"""
    result=[]
    for k,r in enumerate(regions):
        if not r["wide"] or not spans[k]:
            continue
        a,b=spans[k][0],spans[k][-1]+1
        if k in HEAD_BOUNDS:
            u,v=HEAD_BOUNDS[k]
            a,b=b+u,b+v
        if not 0<=a<b<=len(tong):
            continue
        start,end=projection[a],projection[b]
        for name in ("事類","詩集","性理發揮"):
            if text.startswith(name,start):
                start+=len(name)
        # 门类、卷题及跨区串入的长行不作词条。独占一栏的分类标题后接栏题。
        if (not 0<end-start<=6 or k==len(regions)-1 or
                (k+1<len(regions) and regions[k+1]["wide"] and
                 clean(regions[k+1]["raw"]).startswith("性理發揮"))):
            continue
        if result and result[-1]["regions"][-1]==k-1 and result[-1]["end"]==start and end-result[-1]["start"]<=6:
            result[-1]["regions"].append(k)
            result[-1]["end"]=end
        else:
            result.append(dict(start=start,end=end,regions=[k],page=r["page"],column=r["col"]))
    for item in result:
        item["title"]=text[item["start"]:item["end"]]
    return result


def expand(title,lengths,indices=None):
    """各组符号共享题头游标。字数不符时拒绝循环猜字。"""
    n=sum(lengths)
    if not title or not n:
        return None
    if indices is None:
        if n!=len(title) and not (n>len(title) and all(k==len(title) for k in lengths)):
            return None
        letters=title*(n//len(title))
    else:
        if len(indices)!=n or not all(-len(title)<=i<len(title) for i in indices):
            return None
        letters="".join(title[i] for i in indices)
    result=[]
    for k in lengths:
        result.append(letters[:k])
        letters=letters[k:]
    return result


def apply_changes(base,events):
    """保留还原前字位，供影印定位、历史判读和逐字审计使用。"""
    cursor=0
    result=[]
    origins=[]
    source_cells=[]
    tags=[]
    removed={}
    def copy(stop):
        result.extend(base[cursor:stop])
        origins.extend(range(cursor,stop))
        source_cells.extend(base[cursor:stop])
        tags.extend([None]*(stop-cursor))
    for num,event in enumerate(events):
        a,b=event["start"],event["end"]
        assert cursor<=a<=b<=len(base)
        copy(a)
        before=base[a:b]
        after=event["after"]
        event.update(before=before,out_start=len(result),out_end=len(result)+len(after))
        result.extend(after)
        if before and not after:
            assert event["kind"]=="读序"
            removed[len(result)]=(before,num)
        # 展开只能增加字位。保留全部原读数，优先把前后相同的字放在同列。
        assert not after or len(before)<=len(after)
        old_slots=max(combinations(range(len(after)),len(before)),
                      key=lambda slots:sum(before[i]==after[j] for i,j in enumerate(slots)),default=())
        i=0
        for j in range(len(after)):
            origins.append(a+i)
            source_cells.append(before[i] if j in old_slots else "")
            i+=int(j in old_slots)
            tags.append(num)
        cursor=b
    copy(len(base))
    assert "".join(removed.get(j,("",))[0]+s for j,s in enumerate(source_cells+[""]))==base
    origins.append(len(base))
    return "".join(result),origins,source_cells,tags,removed


def displaced(k,runs,spans,tong,base,projection,regions,raw_lines,folded,norm):
    """两种分栏同时读到题头及小注，合并稿把这一整段提前插到了邻行。"""
    if k+1>=len(regions) or not spans[k+1]:
        return []
    a,b=spans[k][0],spans[k+1][-1]+1
    cut=spans[k+1][0]
    if runs[0][0]!=cut or runs[-1][1]>b:
        return []
    row=regions[k]
    key=row["page"],row["col"]
    lines=raw_lines.get(key,[])
    folded_lines=folded.get(key,[])
    def pairs(lines):
        return set(zip(lines,lines[1:]))
    found=[(h,n) for h,n in pairs(lines)&pairs(folded_lines)
           if norm(h)==norm(tong[a:cut]) and norm(n)==norm(re.sub(r"[|丨〡]","",tong[cut:b]))]
    if len(found)!=1:
        return []
    title,note=found[0]
    expanded=expand(title,[y-x for x,y in runs])
    if not expanded:
        return []
    start,end=projection[a],projection[b]
    block=title+note
    offset=base.find(block,max(start-40,0),start)
    if offset<4 or base.count(block)!=1 or end-start>len(title):
        return []
    # 移出后两侧能重新接成通古识别的连续原文，且插入处左右的实字也吻合。
    joined=base[offset-4:offset]+base[offset+len(block):offset+len(block)+4]
    if (norm(joined) not in norm(re.sub(r"[|丨〡]","",tong[max(a-48,0):a])) or
            norm(base[start-3:start])!=norm(tong[a-3:a]) or
            norm(base[end:end+3])!=norm(tong[b:b+3])):
        return []
    def event(x,y,text,kind,symbol="",count=0):
        return dict(start=x,end=y,after=text,heading=title,region=k,page=key[0],column=key[1],
                    symbol=symbol,count=count,state="已还原",kind=kind)
    result=[event(offset,offset+len(block),"","读序"),event(start,end,title,"读序")]
    for i,(x,y) in enumerate(runs):
        result.append(event(end,end,expanded[i],"竖划",tong[x:y],y-x))
        stop=runs[i+1][0] if i+1<len(runs) else b
        if y<stop:
            result.append(event(end,end,tong[y:stop],"读序"))
    return result


def restore(pages,tong,regions,raw_lines,folded):
    base="".join(map(clean,pages))
    physical="".join(clean(r["raw"]) for r in regions)
    region_ids=[i for i,r in enumerate(regions) for _ in clean(r["raw"])]
    from 释读同形字 import common
    norm=lambda text:"".join(map(common,text)).replace("旡","无")
    index=[None]*len(tong)
    spans=defaultdict(list)
    for op,i,j in alignment(norm(physical),norm(tong)):
        if op!="D":
            key=region_ids[min(i,len(region_ids)-1)]
            index[j]=key
            spans[key].append(j)
    bars={j for j,c in enumerate(tong) if c in "|丨〡"}
    projection={i:j for op,i,j in align_part(norm(tong),norm(base),bars) if op!="I"}
    projection[len(tong)]=len(base)
    heads={}
    for k,r in enumerate(regions):
        if not r["wide"] or not spans[k]:
            continue
        a,b=spans[k][0],spans[k][-1]+1
        if k in HEAD_BOUNDS:
            start,stop=HEAD_BOUNDS[k]
            a,b=b+start,b+stop
        s=tong[a:b]
        read=base[projection[a]:projection[b]]
        title=read if len(read)==len(s) else s
        for name in ("事類","詩集","性理發揮"):
            title=title.removeprefix(name)
        if k-1 in heads and len(heads[k-1])+len(title)<=5:
            title=heads[k-1]+title
        # 分栏与另一视图一致时沿用题头实字，避免旧稿把弦等字改为异体。
        place=(r["page"],r["col"])
        def same_form(a,b):
            return norm(a)==norm(b) or any(a in f and b in f for f in (*FORM_SETS,"弦絃"))
        candidates=[v for v in raw_lines.get(place,()) if len(v)==len(title)
                    and (s.endswith(v) or v in folded.get(place,()) or norm(v)==norm(s))
                    and all(same_form(x,y) for x,y in zip(v,title))]
        if len(candidates)==1:
            title=candidates[0]
        if 1<=len(title)<=6:
            heads[k]=title
    groups=defaultdict(list)
    for match in re.finditer(r"[|丨〡]+",tong):
        key=index[match.start()]
        preceding=[k for k in heads if k<key]
        if preceding:
            groups[max(preceding)].append(match.span())
    events=[]
    for k,runs in groups.items():
        title=heads[k]
        lengths=[b-a for a,b in runs]
        boxes=sum(len(r["boxes"]) for r in regions[k+1:next((n for n in heads if n>k),len(regions))])
        if len(runs)==1 and lengths[0]+1==len(title) and (boxes==len(title) or
                (lengths[0]>=2 and title in raw_lines.get((regions[k]["page"],regions[k]["col"]),()))):
            lengths=[len(title)]
        expanded=expand(title,lengths,PARTS.get(k))
        # 多组竖划间的实字在融合稿中丢失，不能把两组字连在一起硬填。
        if any(projection[a]==projection[b] for (_,a),(b,_) in zip(runs,runs[1:])):
            repair=displaced(k,runs,spans,tong,base,projection,regions,raw_lines,folded,norm)
            if repair and not any(e["end"]>repair[0]["start"] and e["start"]<repair[0]["end"] for e in events):
                events.extend(repair)
                continue
            expanded=None
        for n,(a,b) in enumerate(runs):
            row=regions[index[a]]
            start,end=projection[a],projection[b]
            original=base[start:end]
            after=expanded[n] if expanded else None
            if not after or len(original)>lengths[n]:
                after=original
                state="待核"
            else:
                state="已还原" if after!=original else "已有展开"
            events.append(dict(start=start,end=end,after=after,heading=title,region=k,
                               page=row["page"],column=row["col"],symbol=tong[a:b],
                               count=lengths[n],state=state,kind="竖划"))
    for j,ch in enumerate(tong):
        if not j or ch not in "二〻々":
            continue
        k=index[j]
        row=regions[k]
        if ch=="二" and (row["page"],row["col"],k) not in DITTO_LINES:
            continue
        pos=projection[j]
        if 0<pos<len(base) and base[pos] in "二〻々" and norm(base[pos-1])==norm(tong[j-1]):
            events.append(dict(start=pos,end=pos+1,after=base[pos-1],heading=base[pos-1],
                               page=row["page"],column=row["col"],region=k,symbol=ch,
                               count=1,state="已还原",kind="叠字"))
    events.sort(key=lambda e:e["start"])
    text,origins,cells,tags,removed=apply_changes(base,events)
    proj={i:j for op,i,j in align_part(norm(tong),norm(text),bars) if op!="I"}
    proj[len(tong)]=len(text)
    headings=heading_spans(regions,spans,tong,proj,text)
    return dict(text=text,events=events,origins=origins,source_cells=cells,tags=tags,
                headings=headings,removed=removed,source_sha256=sha256(base.encode()).hexdigest())


def run(pages=None):
    if pages is None:
        pages=json.loads((OUT/"模型1.8/校对旧稿保留卷首.json").read_bytes())["pages"]
    regions=json.loads((ROOT/"运行缓存/重文分段/分段.json").read_bytes())
    tong=clean("".join(json.loads(f.read_bytes())["text"] for f in sorted((LAB/"通古版面块").glob("p*.json"))))
    def views(mode):
        lines={}
        for f in (OUT/"模型1.8"/mode).glob("p*.json"):
            block=json.loads(f.read_bytes())
            lines[block["page"],block["column"]]=[clean(line) for line in block["text"].splitlines()]
        return lines
    lines,folded=views("原始分栏"),views("折栏")
    if not regions or not tong or not lines or not folded:
        raise ValueError("缺少版面或 OCR 读数")
    result=restore(pages,tong,regions,lines,folded)
    (OUT/"重文还原.json").write_text(json.dumps(result,ensure_ascii=False),encoding="utf8")
    (OUT/"重文还原稿.txt").write_text(result["text"],encoding="utf8")
    return result


if __name__=="__main__":
    print("已处理",len(run()["events"]),"组重文")
