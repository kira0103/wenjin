"""从九组影印读数生成冻结的跨卷 OCR。点校稿在独立的核验程序中读取。"""
import sys,re,hashlib
from collections import Counter,defaultdict
from 跨卷分栏 import ROOT,OUT,CACHE,read,save,key,samples
sys.path.append(str(ROOT/"运行缓存/分区依赖"))
from rapidfuzz.distance import Levenshtein
from 评测 import clean
from 多视图优化 import norm,digest,optimize,apply,NAMES
from 融合 import corpus,language_counts,decode
from 外卷复核 import house_forms
from 重文还原 import expand

MODES=("1.8原栏","1.8折栏","1.8半叶","通古半叶","千问","通古折栏","1.6原栏","1.6折栏","1.6半叶")
WEIGHTS=(1.25,.82,1.55,1.7,.85,.91,.75,.56,.85)
BARS="|丨〡"
def fast(a,b):
    for op,i,end,j,stop in Levenshtein.opcodes(a,b):
        if op=="insert":
            for n in range(j,stop):yield "I",i,n
        elif op=="delete":
            for n in range(i,end):yield "D",n,j
        else:
            assert end-i==stop-j
            for n in range(end-i):yield ("=" if op=="equal" else "S"),i+n,j+n


def exclusions():
    skip={v["title"] for v in samples()}
    # 早期导出目录中这卷只有卷次，没有集名。
    aliases={"古今合璧事類備要卷六十八":"别集第六十八卷"}
    files={aliases.get(f.name.split("_")[1],f.name.split("_")[1]):f.name for f in corpus()}
    blocked=[files[title] for title in sorted(skip)]
    assert len(set(blocked))==len(skip)
    return blocked


def clean_reading(s):
    s=clean(s).replace("丨","|").replace("〡","|")
    return re.sub(r"([^|]{2,14}?)\1{4,}",r"\1",s)


def blocks(v):
    k=key(v)
    folder=CACHE/k
    for row in read(folder/"版框.json"):
        page=row["page"]
        for half in (1,2):
            cols=[f'p{page:02d}-c{c:02d}' for c in row["columns"] if (c-1)//7==half-1]
            if not cols:continue
            raw={}
            texts=[]
            inputs={}
            for mode in MODES:
                pieces=[]
                for name in ([f'p{page:02d}-c{half:02d}'] if mode.endswith("半叶") else cols):
                    f=folder/mode/(name+".json")
                    r=read(f)
                    imdir=folder/("半叶" if mode.endswith("半叶") else "折栏") if mode.endswith(("半叶","折栏")) else OUT/k/"原图"
                    sig=hashlib.sha256((imdir/(name+".png")).read_bytes()).hexdigest()
                    if sig!=r["sha"]:raise ValueError(f"需要重读 {f}")
                    if mode=="1.8原栏":raw[name]=r["text"]
                    inputs[mode+"/"+name]=digest(sig+r["text"])
                    txt=clean_reading(r["text"])
                    if not mode.endswith("半叶") and len(txt)>72:
                        txt=txt[:55]
                    pieces.append(txt)
                texts.append("".join(pieces))
            yield page,half,raw,texts,inputs


def lattice(texts):
    order=[3,2,0,5,4,8,1,6,7]
    slots=[[c] for c in texts[order[0]]]
    for step,idx in enumerate(order[1:],1):
        source="".join(Counter(c for c in row if c).most_common(1)[0][0] for row in slots)
        new=[]
        s=texts[idx]
        for tag,i,j in fast(norm(source),norm(s)):
            if tag=="I":
                new.append([""]*step+[s[j]])
            else:
                new.append(slots[i]+["" if tag=="D" else s[j]])
        slots=new
    return [[row[order.index(i)] for i in range(9)] for row in slots]


def fuse(texts,counts):
    slots=lattice(texts)
    # 对几个独立版面有依据的竖划留位，其余字位走外卷语言模型择读。
    seq=[]
    for row in slots:
        marks=sum(c=="|" for c in row)
        if marks>=2 or (marks and row[3]=="|" and sum(c in ("","一","丨","|") for c in row)>=6):
            seq.append(["|"]*len(row))
        else:
            seq.append(["" if c=="|" else c for c in row])
    seq=[r for r in seq if any(r)]
    return house_forms(decode(seq,counts,weights=WEIGHTS,order=3,lm=.37,variant=.15,missing=.75,cap=2.0,beam=10),counts)


def boundaries(a,b):
    proj={i:j for op,i,j in fast(norm(a),norm(b)) if op!="I"}
    # 半叶开头若有原栏漏读的字，归入首栏，不能令首栏起点后移。
    proj[0]=0
    proj[len(a)]=len(b)
    return proj


def lines(raw,geometry,text):
    """影印中大字区与分栏换行交叉定位。返回暂定题头和原栏索引。"""
    columns=[]
    heads=[]
    source="".join(clean(s) for s in raw.values())
    mapping=boundaries(source,text)
    offset=0
    for col,s in raw.items():
        zones=geometry[col]
        p,c=int(col[1:3]),int(col[5:])
        a=mapping[offset]
        b=mapping[offset+len(clean(s))]
        columns.append(dict(page=p,column=c,start=a,end=b))
        width=max(r[2] for r in zones)
        total=sum((y2-y1)/(x2-x1) for x1,y1,x2,y2,_ in zones)
        seen=0
        line_ranges=[]
        z=0
        for line in s.splitlines():
            size=len(clean(line))
            if size:line_ranges.append((z,z+size))
            z+=size
        for x1,y1,x2,y2,wide in zones:
            size=(y2-y1)/(x2-x1)
            predicted=seen/total*z
            seen+=size
            if not wide or not z:continue
            possible=[(i,j) for i,j in line_ranges if abs(i-predicted)<4 and j-i<=10]
            if not possible:continue
            i,j=min(possible,key=lambda pair:abs(pair[0]-predicted)+.3*abs(pair[1]-pair[0]-size))
            u,w=mapping[offset+i],mapping[offset+j]
            title=text[u:w]
            for h in ("事類","詩集","文集","格物緫論","格物總論","歷代沿革"):
                if title.startswith(h):u+=len(h);title=text[u:w]
            if not 1<=len(title)<=9 or "|" in title:continue
            if heads and heads[-1]["end"]>u:continue
            if heads and heads[-1]["end"]==u and len(title)+len(heads[-1]["title"])<=7 and c!=heads[-1]["column"]:
                heads[-1].update(end=w,title=text[heads[-1]["start"]:w])
            else:heads.append(dict(start=u,end=w,title=title,page=p,column=c))
        offset+=z
    return columns,heads


def unfold(text,heads,columns):
    """按题头顺序展开，字数不能对应的符号保留待核。"""
    groups=defaultdict(list)
    for match in re.finditer(r"[|]+",text):
        key=next((n for n in reversed(range(len(heads))) if heads[n]["end"]<=match.start()),None)
        groups[key].append(match.span())
    events=[]
    result=list(text)
    tags=[None]*len(text)
    for k,runs in groups.items():
        title=heads[k]["title"] if k is not None else ""
        lengths=[b-a for a,b in runs]
        pieces=expand(title,lengths)
        for i,(a,b) in enumerate(runs):
            after=pieces[i] if pieces else text[a:b]
            tags[a:b]=[len(events)]*(b-a)
            result[a:b]=after
            events.append(dict(out_start=a,out_end=b,heading=title,kind="竖划",symbol=text[a:b],after=after,
                               before=text[a:b],count=b-a,state="已还原" if pieces else "待核"))
    return dict(text="".join(result),headings=heads,tags=tags,events=events,columns=columns)


def assemble(v,counts,exclude):
    k=key(v)
    geometry=read(CACHE/k/"分区.json")
    combined=""
    views=[""]*len(MODES)
    columns=[]
    heads=[]
    hashes={}
    for page,half,raw,texts,inputs in blocks(v):
        hashes.update(inputs)
        merged=fuse(texts,counts)
        # 末叶附版题记与卷尾重叠。只保留卷尾可见的卷名，不拼入附版正文。
        if page==v["pages"] and half==2:
            prefix=re.search(r"古今合[璧壁]事類備要卷之",merged)
            if prefix:
                tail=re.match("[一二三四五六七八九十百零後前别別續外集]*",merged[prefix.end():])
                merged=merged[:prefix.end()+len(tail[0])]
        cols,titles=lines(raw,geometry,merged)
        for item in cols+titles:
            item["start"]+=len(combined)
            item["end"]+=len(combined)
        columns.extend(cols)
        heads.extend(titles)
        views=[a+b for a,b in zip(views,texts)]
        combined+=merged
    restored=unfold(combined,heads,columns)
    changes=optimize(restored,views,counts[1])
    final=apply(restored["text"],changes)
    owner=boundaries(restored["text"],final)
    for item in columns+heads:
        item["start"],item["end"]=owner[item["start"]],owner[item["end"]]
        if "title" in item:item["title"]=final[item["start"]:item["end"]]
    assert columns[0]["start"]==0 and columns[-1]["end"]==len(final)
    assert all(a["end"]==b["start"] for a,b in zip(columns,columns[1:]))
    out=OUT/k
    product=dict(volume=v,zones=geometry,views=list(NAMES),exclude=exclude,inputs=hashes,raw=views[0],combined=combined,
                 before=restored["text"],text=final,sha256=digest(final),headings=heads,columns=columns,
                 events=restored["events"],changes=changes)
    save(out/"冻结识别.json",product)
    (out/"OCR.txt").write_text(final,encoding="utf8")
    print(k,len(final),len(heads),len(changes),len(product["events"]),final.count("|"),flush=True)


if __name__=="__main__":
    blocked=exclusions()
    counts=language_counts(exclude=blocked)
    for v in samples():assemble(v,counts,blocked)
