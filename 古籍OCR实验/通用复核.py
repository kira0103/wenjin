"""通用 P0 第二次版面复核。不读取工作台、目标卷点校文字或人工判读。"""
import hashlib
import re
from collections import Counter,defaultdict
from 跨卷合并 import OUT,CACHE,key,samples,read,save,clean,clean_reading,norm,digest,fast,Levenshtein
from 重文还原 import expand

def reading(s):
    # 通古遇到细竖划还会输出点画。只作为候选，先保留数量和位置。
    return clean_reading(s.translate(str.maketrans({"丶":"|","〡":"|","⺀":"||","⼁":"|"})))


def load_views(k):
    directory=CACHE/k
    geometry=read(directory/"校栏分区.json")
    fresh=OUT/k/"通用P0"
    data={}
    hashes={}
    def get(kind,name):
        src={"1.8校栏":fresh/"原图","通古校栏":fresh/"原图","1.8大字":directory/"大字",
             "通古校半叶":directory/"校半叶","通古半叶":directory/"半叶"}[kind]
        path=directory/kind/(name+".json")
        row=read(path)
        sig=hashlib.sha256((src/(name+".png")).read_bytes()).hexdigest()
        if sig!=row["sha"]:raise ValueError("需重读 "+str(path))
        hashes[kind+"/"+name]=digest(sig+row["text"])
        return row["text"]
    for kind in ("1.8校栏","通古校栏","1.8大字","通古校半叶","通古半叶"):
        if kind.endswith("半叶"):
            names=list(dict.fromkeys(n[:5]+f'{(int(n[-2:])-1)//7+1:02d}' for n in geometry))
        elif kind.endswith("大字"):names=read(directory/"大字目录.json")
        else:names=geometry
        data[kind]={n:get(kind,n) for n in names}
    return data,geometry,hashes


def positions(a,b):
    mapper={i:j for op,i,j in fast(norm(a),norm(b)) if op!="I"}
    mapper[len(a)]=len(b)
    return mapper


def evidence(base,s):
    chars=[""]*len(base)
    insert=[""]*(len(base)+1)
    for op,i,j in fast(norm(base),norm(s)):
        if op=="I":insert[i]+=s[j]
        elif op!="D":chars[i]=s[j]
    return chars,insert


def rescue(original,sources,full_titles):
    """校栏后交叉补回实字，失败的还原暂回到原始符号。每步保留证据。"""
    base=list(original["text"])
    prior={}
    for op,i,j in fast(original["before"],original["text"]):
        if op in ("=","S") and original["combined"][i]=="|":
            prior[j]=base[j]
            base[j]="|"
    base="".join(base)
    columns=[evidence(base,s) for s in sources]
    audit=[]
    parts=[]
    legacy={}
    for i in range(len(base)+1):
        p,t,h,old=(gaps[i] for _,gaps in columns)
        # 重新裁出的原栏与通古至少一份一致，才引入融合稿漏掉的正文。
        add=""
        if p and len(p)<=18 and all(ch.isalpha() for ch in p):
            for candidate in (h,t):
                txt=candidate.replace("|","")
                if norm(p)==norm(txt) or (len(p)>=4 and Levenshtein.distance(norm(p),norm(txt))<=len(p)//4):
                    add=p
                    break
        if not add and len(p)==1 and p.isalpha() and 0<i<len(base):
            trio=base[i-1]+p+base[i]
            if trio in full_titles and trio in sources[0] and "|" not in trio:
                add=p
        if add:
            audit.append(dict(pos=i,before="",after=add,reason="校栏实字补入",evidence=[p,t,h]))
            parts.extend(add)
        if i==len(base):break
        ch=base[i]
        # 只在两版图像有明显缺段且三份新读数都同意时改实字。
        p,t,h,_=(chars[i] for chars,_ in columns)
        if p and p.isalpha() and p==t==h and ch!="|" and norm(ch)!=norm(p) and any(
                abs(len(x)-len(y))>=3 for x,y in zip(columns[0][1][max(0,i-8):i+9],columns[3][1][max(0,i-8):i+9])):
            audit.append(dict(pos=i,before=ch,after=p,reason="邻近缺段三读相同",evidence=[p,t,h]))
            ch=p
        if i in prior:legacy[len(parts)]=prior[i]
        parts.append(ch)
    # 实字紧挨竖划时，符号数量不同会把缺文拆散。去符号后再次核验边界。
    recovered="".join(parts)
    bare=recovered.replace("|","")
    (_,t),(_,h)=[evidence(bare,s.replace("|","")) for s in sources[1:3]]
    real=[i for i,x in enumerate(recovered) if x!="|"]
    extra={}
    for i,(x,y) in enumerate(zip(t,h)):
        if not (4<=i<len(bare)-4 and x==y and 3<=len(x)<=9 and x.isalpha()):continue
        if x in bare[i-10:i+10]:continue
        left,right=real[i-1]+1,real[i]
        if left!=right:
            if all("|"+x in s for s in sources[1:3]):loc=right
            elif all(x+"|" in s for s in sources[1:3]):loc=left
            else:continue
        else:loc=left
        extra[loc]=x
        audit.append(dict(pos=loc,before="",after=x,reason="校栏与半叶共同补段",evidence=[x,y]))
    result=[]
    prior={}
    for i,ch in enumerate(recovered):
        result.extend(extra.get(i,""))
        if i in legacy:prior[len(result)]=legacy[i]
        result.append(ch)
    return "".join(result),audit,prior


def pick_runs(base,views):
    """将半叶、整栏的符号投影到同一读序。已读的组不因另一幅图漏划而缩短。"""
    def runs(s):
        q=0
        result={}
        for match in re.finditer(r"[|]+",s):
            n=len(match[0])
            result[match.start()-q]=n
            q+=n
        return result
    bare=base.replace("|","")
    votes=defaultdict(lambda:[0]*4)
    for which,s in enumerate([base,*views]):
        plain=s.replace("|","")
        offsets=positions(plain,bare)
        for j,n in runs(s).items():
            if n>10:continue
            i=offsets[j]
            if j and offsets[j-1]+1<i:
                # 右侧的实字被略去时，优先依靠另一视图已有的符号边界。
                x=offsets[j-1]+1
                if x in votes and i not in votes:i=x
            votes[i][which]=max(n,votes[i][which])
    return bare,votes


def separate(head):
    for prefix in ("事類","詩集","文集","歷代沿革","格物總論","格物緫論","性理發揮"):
        head=head.removeprefix(prefix)
    return head


def get_heads(text,geometry,views,votes=None):
    """先按行界和大字独立读数交叉定位，再跨栏连接相邻的大字块。"""
    raw=views["1.8校栏"]
    s="".join(reading(r).replace("|","") for r in raw.values())
    idx=positions(s,text)
    starts=set()
    offset=0
    cols=[]
    candidates=[]
    for name,row in raw.items():
        page,col=int(name[1:3]),int(name[5:])
        zones=geometry[name]
        size=sum((b-t)/(r-l) for l,t,r,b,_ in zones)
        n=len(reading(row).replace("|",""))
        begin,end=idx[offset],idx[offset+n]
        cols.append(dict(page=page,column=col,start=begin,end=end))
        z=offset
        cuts={begin,end}
        for line in row.splitlines():
            z+=len(reading(line).replace("|",""))
            if z<=offset+n:cuts.add(idx[z])
        starts.update(cuts)
        seen=0
        for j,(l,t,r,b,wide) in enumerate(zones):
            mass=(b-t)/(r-l)
            start=begin+seen/size*(end-begin)
            seen+=mass
            if not wide:continue
            crop=separate(reading(views["1.8大字"][name+f"-z{j:02d}"]).replace("|",""))
            if not crop or len(crop)>11:continue
            choices=[]
            for a in range(max(0,int(start)-6),min(end,int(start)+10,len(text))):
                for length in range(max(1,len(crop)-1),min(11,len(crop)+2)):
                    title=text[a:a+length]
                    if len(title)!=length or a+length>end+2:continue
                    d=Levenshtein.distance(norm(title),norm(crop))
                    if d>max(1,len(crop)//2):continue
                    if d and (length==1 or a not in cuts or a+length not in cuts):continue
                    value=3*d+abs(start-a)*.29+1.1*(a not in cuts)+1.15*(a+length not in cuts)
                    choices.append((value,a,a+length))
            if not choices:continue
            cost,a,b=min(choices)
            if cost>6:continue
            if a not in cuts and a-1 in cuts and a>begin:a-=1
            if b not in cuts and b+1 in cuts and b<end and not (votes and b in votes):b+=1
            candidates.append(dict(start=a,end=b,title=text[a:b],page=page,column=col,source=crop,cost=cost))
        offset+=n
    cols[0]["start"]=0
    heads=[]
    for h in sorted(candidates,key=lambda x:(x["start"],x["cost"])):
        if heads and heads[-1]["end"]>h["start"]:continue
        if heads and heads[-1]["end"]==h["start"] and heads[-1]["column"]!=h["column"] and h["end"]-heads[-1]["start"]<=9:
            prev=heads[-1]
            prev.update(end=h["end"],title=prev["title"]+h["title"],source=prev["source"]+h["source"])
        else:heads.append(h)
    return heads,cols,starts

import cv2
import numpy as np
from 跨卷折栏 import load
def bars(im):
    h,w=im.shape[:2]
    ink=(cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)<139).astype('uint8')
    mask=ink
    found=[]
    for x,y,a,b,n in cv2.connectedComponentsWithStats(mask,8)[2][1:]:
        cx=(x+a/2)/w
        if not .177<=b/w<=.59 or a>.106*w or a>b*.375 or n/b<1.45:continue
        if min(abs(cx-.25),abs(cx-.75))>.131:continue
        l=int(max(0,x+a/2-w*.16));r=int(x+a/2+w*.16)
        other=ink[y:y+b,l:r].sum()-float(n)
        if other>b*.89:continue
        found.append((int(x+a/2),int(y+b/2)))
    return found

def marks(k,cols,geometry):
    found=[]
    percol=Counter()
    for col,(name,zones) in zip(cols,geometry.items()):
        im=load(OUT/k/"通用P0/原图"/(name+".png"))
        locs=bars(im)
        total=sum((b-a)/(r-l) for l,a,r,b,_ in zones)
        height=0
        for l,a,r,b,wide in zones:
            for x,y in locs:
                if l<=x<r and a<=y<b:
                    at=col["start"]+(height+(y-a)/(r-l))/total*(col["end"]-col["start"])
                    found.append(at)
                    percol[name]+=1
            height+=(b-a)/(r-l)
    return found

def plan_groups(text,votes,heads,starts,visual):
    """按题头分组，保留组与组之间的原文。用独立题头和影印竖笔校验长度。"""
    import bisect
    ends=[h["end"] for h in heads]
    groups=defaultdict(list)
    for i,counts in sorted(votes.items()):
        b,t,h,u=counts
        ink=sum(abs(x-i)<5 for x in visual)
        if not b and sum(bool(x) for x in counts)<2 and ink<2:continue
        # 新读数附近若已有竖划，降低对齐歧义造成的重复插入。
        if not b and any(votes.get(j,[0])[0] for j in (i-1,i+1)) and max(counts)<=1:continue
        if not b and not h and not t:continue
        n=bisect.bisect_right(ends,i)-1
        groups[n].append((i,counts,ink))
    planned={}
    for n,group in groups.items():
        head=heads[n] if n>=0 else {}
        title=head.get("title","")
        if not title or len(title)>9:continue
        a=head["start"]
        if group[0][0]-head["end"]>125:continue
        # 影印有一串长竖划，异读把尾部错挪到下一实字之后时，不能把实字插入题头中间。
        if len(group)==2:
            (i,first,seen),(j,second,_)=group
            if (j==i+1 and first[0] and not second[0] and seen>=3 and
                    max(first)>=len(title)>max(second) and len(title)>=4):
                group=group[:1]
        # 一条内完整引文后又出现很远的符号时，防止把前题套到未定位的新条上。
        if len(group)>1 and group[1][0]-group[0][0]>28 and (group[0][1][0]==len(title) or
                (group[0][2]>=2 and max(group[0][1])>=len(title))):
            group=group[:1]
        # 每组候选允许影印支持的少量漏识。优先采用能精确覆盖题头的组合。
        paths={0:(0,[])}
        for i,counts,ink in group:
            b,t,h,u=counts
            opts=set(counts)
            if b:opts.discard(0)
            if b and ink>=2 and max(counts)>=len(title) and len(group)>1 and len(title)>1:
                opts.add(len(title))
            if len(group)==1 and ink>=2 and max(counts)>=len(title)-1 and 2<=len(title)<=7:
                opts.add(len(title))
            if ink>=2 and max(counts)>0:
                opts.update(range(max(counts)+1,min(len(title),max(counts)+2,ink+1)+1))
            new={}
            for r in opts:
                score=sum(w for x,w in zip(counts,(3,1.3,1.6,1)) if x==r and x)
                if not r:score=.2
                if r and not b and not ink and r<2:score-=1.2
                if r and r not in counts:score-=.4
                if r==len(title) and ink>=2 and max(counts)>r and b:score+=2
                if not b and sum(bool(x) for x in counts)==1 and r>max(counts):continue
                if b and r<b:continue
                for used,(cost,path) in paths.items():
                    if used+r>max(12,sum(x[1][0] for x in group)):continue
                    trial=cost+score
                    if used+r not in new or trial>new[used+r][0]:new[used+r]=trial,path+[r]
            paths=new
        options=[]
        for count,(strength,lengths) in paths.items():
            if not count:continue
            real_runs=[x for x in lengths if x]
            chosen=title
            weight=0
            if not expand(title,real_runs) or count>len(title) and any(
                    r<len(title) for r in [c[0] for _,c,_ in group] if r):
                # 单字跨栏常未被分区器单独切出，要求分栏换行读数支持边界。
                if abs(count-len(title))>2 or count>8 or count<2:continue
                if a+count in starts and a+count<=group[0][0]:chosen=text[a:a+count]
                elif head["end"]-count in starts and head["end"]>=count:
                    chosen=text[head["end"]-count:head["end"]]
                else:continue
                weight=-2
            if "|" in chosen or not chosen.isalpha():continue
            if count==len(title):weight+=3
            if not expand(chosen,real_runs):continue
            if strength+weight<=0:continue
            options.append((strength+weight,chosen,lengths))
        if not options:continue
        best,chosen,lengths=max(options)
        pieces=expand(chosen,[x for x in lengths if x])
        cursor=iter(pieces)
        for (i,counts,ink),length in zip(group,lengths):
            if not length:continue
            planned[i]=(next(cursor),chosen,counts,ink)
    return planned


def process(v,views,geometry,hashes,original):
    k=key(v)
    sources=["".join(reading(r) for r in views[t].values()) for t in ("1.8校栏","通古校栏","通古校半叶","通古半叶")]
    full_titles={separate(reading(r)) for r in views["1.8大字"].values()}
    recovered,log,legacy=rescue(original,sources,full_titles)
    bare,votes=pick_runs(recovered,sources[1:])
    heads,cols,starts=get_heads(bare,geometry,views,votes)
    visual=marks(k,cols,geometry)
    planned=plan_groups(bare,votes,heads,starts,visual)
    # 新分区误并标题时，保留确实出现在最近几行内的旧题，避免被更远的误判覆盖。
    prior_titles={ev["heading"] for ev in original["events"] if ev["state"]!="待核" and ev["heading"]}
    raw=[]
    text=[]
    events=[]
    before={}
    after={}
    old_runs={match.start():match[0] for match in re.finditer(r"[|]+",recovered)}
    pos=0
    for i in range(len(bare)+1):
        before[i]=len(text)
        orig=old_runs.get(pos,"")
        prior="".join(legacy.get(j,"|") for j in range(pos,pos+len(orig)))
        val,heading,counts,ink=planned.get(i,(prior,"",votes.get(i,[]),0))
        if prior and "|" not in prior and val!=prior and prior in prior_titles:
            near=bare[max(0,i-60):i]
            if near.rfind(prior)>near.rfind(heading) and near.rfind(prior)>=0:
                val,heading=prior,prior
        # 栏题紧随的第一组符号有时与标题同栏折行，分区会把标题切成两半。
        if not heading and orig and 2<=len(orig)<=7 and i>=len(orig)+2:
            prefix=bare[i-len(orig)-2:i-len(orig)]
            if prefix in ("詩集","事類","文集") and min(counts)>=len(orig):
                val=heading=bare[i-len(orig):i]
        if val:
            tag="待核" if "|" in val else "已还原" if heading else "已有展开"
            events.append(dict(out_start=len(text),out_end=len(text)+len(val),kind="竖划",heading=heading,
                  count=len(val),symbol="|"*len(val),before="|"*len(val),after=val,state=tag,
                  support=counts,ink=ink,prior=prior,context=bare[max(0,i-6):i]+"·"+bare[i:i+6]))
            text.extend(val)
            raw.extend("|"*len(val))
        after[i]=len(text)
        if i<len(bare):
            text.append(bare[i])
            raw.append(bare[i])
        pos+=len(orig)+1
    for item in heads:
        item["start"],item["end"]=after[item["start"]],before[item["end"]]
    for item in cols:
        item["start"],item["end"]=before[item["start"]],before[item["end"]]
    final="".join(text)
    cols[-1]["end"]=len(final)
    for item in heads:item["title"]=final[item["start"]:item["end"]]
    assert "".join(recovered.split("|"))==bare and len(final)==len(raw)
    assert all(x["end"]==y["start"] for x,y in zip(cols,cols[1:]))
    return dict(volume=v,sha256=digest(final),source=original["sha256"],inputs=hashes,changes=log,columns=cols,
          text=final,before=final,combined="".join(raw),events=events,headings=heads,zones=geometry)


def run(v):
    k=key(v)
    src=OUT/k
    original=read(src/"冻结识别.json")
    if original["volume"]!=v or digest(original["text"])!=original["sha256"]:raise ValueError("原 OCR 摘要校验失败")
    views,zones,hashes=load_views(k)
    p=process(v,views,zones,hashes,original)
    target=src/"通用P0"
    save(target/"冻结识别.json",p)
    (target/"OCR.txt").write_text(p["text"],encoding="utf8")
    print(k,len(p["text"]),len(p["headings"]),len(p["changes"]),p["text"].count("|"),flush=True)


if __name__=="__main__":
    for v in samples():run(v)
