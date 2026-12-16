"""在重文还原稿上复查多视图候选。仅使用 OCR 证据及剔除本卷的外卷字频。"""
from collections import Counter
from difflib import SequenceMatcher
from hashlib import sha256
import json
from pathlib import Path

from 三读复核 import load_columns
from 字位判定 import FORM_SETS
from 词条对齐 import align_part
from 评测 import clean
from 释读同形字 import common
from 融合 import language_counts,variants

ROOT=Path(__file__).resolve().parent
LAB=ROOT/"结果/卷三十三复验"
SOURCE=LAB/"VL1.8"
OUT=LAB/"P0优化"
VIEWS=("原始分栏","折栏","版面块")
NAMES=(*VIEWS,"通古版面块","千问分栏","折栏通古",*("1.6"+n for n in VIEWS))
BARS="|丨〡〻々"


def read(path):
    return json.loads(path.read_bytes())


def digest(text):
    return sha256(text.encode()).hexdigest()


def inputs():
    def paddle(ver):
        return ["".join(map(clean,read(SOURCE/f"模型{ver}/{n}.json")["pages"])) for n in VIEWS]
    tong=clean("".join(read(p)["text"] for p in sorted((LAB/"通古版面块").glob("p*.json"))))
    others=["".join(load_columns(n,p) for p in range(1,6)) for n in ("千问分栏","折栏通古")]
    return paddle("1.8")+[tong]+others+paddle("1.6")


def norm(s):
    return "".join(map(common,s)).replace("旡","无")


def same_form(a,b):
    return a==b or (bool(a and b) and (norm(a)==norm(b) or any(a in group and b in group for group in FORM_SETS)))


def project(base,s,signs):
    """先按连续长串定位，锚点间带权对齐。字位和字间插入串分别存储。"""
    x,y=norm(base),norm(s)
    cells=[""]*len(x)
    ins=[""]*(len(x)+1)
    a=b=0
    for i,j,n in SequenceMatcher(None,x,y,autojunk=False).get_matching_blocks():
        if 0<n<7:
            continue
        local={t-a for t in signs if a<=t<i}
        for op,k,l in align_part(x[a:i],y[b:j],local):
            if op=="I":
                ins[k+a]+=s[l+b]
            elif op!="D":
                cells[k+a]=s[l+b]
        cells[i:i+n]=s[j:j+n]
        a,b=i+n,j+n
    assert "".join(u+v for u,v in zip(ins,cells+[""]))==s
    return cells,ins


def real(s):
    return bool(s) and all(ch not in BARS and ch.isalpha() for ch in s)


def confirmed_deletion(base,a,b,views,end):
    """两侧都须有锚点。原始分栏与另一模型须读成同一短串。"""
    if a<4 or end+2>len(base):
        return False
    left,right=norm(base[a-4:a]),norm(base[b:end+2])
    short=left+right
    long=norm(base[a-4:end+2])
    supports=[v.count(short)==1 and long not in v for v in views]
    return supports[0] and any(supports[3:6])


def duplicates(base,views,protected):
    """只去除存在较完整相邻副本、且其他视图证实只出现一次的短串。"""
    for i in range(4,len(base)-8):
        for length in range(4,min(20,(len(base)-i)//2)+1):
            j=i+length
            if base[j]!=base[i] or any(k in protected for k in range(i,j)):
                continue
            for stop in range(j+length,min(j+length+5,len(base)-3)):
                original=base[j:stop]
                if norm(original+original) not in views[2]:
                    continue
                ratio=SequenceMatcher(None,base[i:j],original,autojunk=False).ratio()
                if ratio>=.55 and confirmed_deletion(base,i,j,views,stop):
                    yield i,j
                    break


def pick(x,t,freq,repeat,heading,local_title,backed):
    """同模型的不同视角相互关联，须检查另一模型或卷内重复证据。"""
    # 按 NAMES 分别是 1.8 三视图、通古/千问/折栏通古、1.6 三视图。
    a,b,c,g,q,h,u,v,w=t
    if heading and a==b==c and real(a) and a!=x and a in backed and a==u==v:
        return a,"题头三视图与辅助读数一致"
    if a==b==c==g==h and real(a) and a!=x and a in local_title:
        return a,"题头实字与通古、三视图相符"
    if real(g) and g==h and g!=x and g in backed and len(set((a,b,c)))==3:
        return g,"三视图有分歧，采用本卷重复验证的通古读法"
    if real(g) and g!=x and g==h==w and g not in (a,b,c) and x not in (a,b,c):
        return g,"两份通古与旧版版面块一致"
    if real(a) and x!=a and a==b==u==v and any(a in f and x in f for f in FORM_SETS):
        if freq[a]>=freq[x] or (a==c==g and repeat[x,a]>1 and freq[a]*6>=freq[x]):
            return a,"跨版本分栏一致且字形有旁证"
    if not real(g) or g==x:
        return None
    if any(x in f and g in f for f in FORM_SETS):
        if g==c and (g==h or g==a) and freq[g]*3>=freq[x] and (a!=g or b!=g):
            return g,"版面块与通古交叉确认字形"
        return None
    if g==c and g==q and g not in (a,b) and x not in (a,b) and freq[g]:
        return g,"版面块、千问和通古一致"
    if g==h and g in (a,b) and real(q) and same_form(g,q) and x!=q and g!=c and freq[g] and not same_form(x,g):
        return g,"分栏与通古一致，千问字形相符"
    if g==a==c and b!=x and g.isnumeric() and x.isnumeric() and b.isnumeric():
        return g,"分栏、版面块与通古同时支持数字"
    if a==b==c==g and w==g and not same_form(x,g) and g not in variants().get(x,()) and freq[g] and freq[g]*10>=freq[x]:
        if g not in "已己巳" and (u==g or v==g):
            return g,"三视图与通古、旧版一致"
    return None


def optimize(r,views,freq):
    base=r["text"]
    assert len(views)==len(NAMES) and all(len(base)*.75<len(s)<len(base)*1.25 for s in views)
    tags=r["tags"]
    events=r["events"]
    headings=r["headings"]
    signs={i for i,n in enumerate(tags) if n is not None and events[n]["kind"]=="竖划"}
    protected=signs|{i for i,n in enumerate(tags) if n is not None and events[n]["kind"]=="叠字"}
    titles={i for h in headings for i in range(h["start"],h["end"])}
    starts={h["start"]:h for h in headings}
    vectors=[project(base,s,signs) for s in views]
    cells=list(zip(*(p[0] for p in vectors)))
    gaps=list(zip(*(p[1] for p in vectors)))
    repeat=Counter((x,row[0]) for x,row in zip(base,cells) if row[0]==row[1]==row[2])
    corroborated={t[3] for t in cells if t[3]==t[5]==t[8] and real(t[3]) and t[3] not in t[:3]}
    local={}
    for k,h in enumerate(headings):
        limit=headings[k+1]["start"] if k+1<len(headings) else len(base)
        nearby=[e["heading"] for e in events if h["end"]<=e["out_start"]<limit and e["kind"]=="竖划" and e["state"]!="待核"]
        for i in range(h["start"],limit):
            local[i]=(h,nearby)
    changes=[]
    blocked=set()
    def add(i,j,new,reason,stage="候选"):
        if base[i:j]==new:
            return
        assert not blocked.intersection(range(i,j))
        changes.append(dict(start=i,end=j,before=base[i:j],after=new,reason=reason,stage=stage,
                            left=base[max(0,i-7):i],right=base[j:j+7],
                            gaps=dict(zip(NAMES,gaps[i])),
                            views=dict(zip(NAMES,gaps[i] if i==j else ["".join(p[0][i:j]) for p in vectors]))))
        blocked.update(range(i,j))
    normal=[norm(s) for s in views]
    for i,j in duplicates(base,normal,protected|titles):
        if not blocked.intersection(range(i,j)):
            add(i,j,"","版面块重复，分栏及独立视图只读一遍","去重")
    for ev in events:
        if ev["kind"]!="竖划" or ev["state"]=="待核":
            continue
        j=ev["out_start"]
        i=j
        while i>0 and j-i<6 and i-1 not in protected and i-1 not in titles:
            row=cells[i-1]
            if row[0] or row[2] or any(x and x not in BARS for x in row[3:6]):
                break
            i-=1
        # 符号已被展开到后面，原位置的残余读数在两种模型中仍为竖划。
        if i>0 and ev["out_end"]<len(base) and j-i>=2 and not blocked.intersection(range(i,j)):
            evidence=sum(sum(bool(cells[k][v]) and cells[k][v] in BARS for k in range(i,j))>=ev["count"] for v in (3,4,5))
            if evidence>=2 and cells[i-1][0]==base[i-1] and cells[ev["out_end"]][0]==base[ev["out_end"]]:
                add(i,j,"","竖划已展开，清除原位符号残读","去重")
    for i in range(5,len(base)-5):
        row=cells[i]
        if i in blocked or i in titles or i in protected:
            continue
        if not any(row[:4]+row[5:]) and base[i] in base[i-3:i] and base[i]!=base[i-1]:
            if cells[i-1][0]==base[i-1] and norm(cells[i+1][0])==norm(base[i+1]):
                add(i,i+1,"","相邻单字重复，Paddle 与通古均无此字","去重")
    boundaries={h["end"] for h in headings}
    # 卷首尾保留既有的卷名、卷次编辑格式。
    for i in range(5,len(base)-6):
        if i in blocked or i-1 in blocked:
            continue
        header,nearby=local.get(i,({},[]))
        title=header.get("title","")
        if i in starts and gaps[i][3]==gaps[i][8] and real(gaps[i][3]) and len(gaps[i][3])==1:
            if gaps[i][3]+title in nearby:
                add(i,i,gaps[i][3],"跨栏题头与后续重文证据一致")
        prefix=gaps[i][1]
        if (i in boundaries and real(prefix) and 2<=len(prefix)<=3 and prefix==gaps[i][7]
                and (gaps[i][3]+cells[i][3]).endswith(prefix) and prefix in views[0]
                and base[i] not in prefix and prefix+base[i+1:i+3] in views[3]):
            add(i,i+1,prefix,"两版折栏与通古共同定位释文开头")
            continue
        inserted=gaps[i][3]
        if (real(inserted) and len(inserted)<=3 and not inserted.isnumeric()
                and (inserted==gaps[i][2]==gaps[i][8] or gaps[i][:3].count(inserted)>=2)
                and i not in protected and not any(c["start"]==i and c["end"]==i for c in changes)):
            add(i,i,inserted,"通古与多个版面读数共同支持补字")
        if i in protected:
            continue
        # 小注末尾「甲與乙同」中，甲与上一字相同时可能印作叠字符。
        if (title and title[-1]==base[i-1] and base[i+1]=="同" and base[i-1]!=base[i]
                and i+2 in starts and gaps[i][:4]==("二",)*4 and gaps[i][5]=="二"):
            add(i,i,base[i-1],"词尾重见于异名注，五个读数均见叠字符")
        backed=corroborated
        if i in titles:
            backed={s[i-header["start"]] for s in nearby if len(s)==len(title)}
        chosen=pick(base[i],cells[i],freq,repeat,i in titles,title,backed)
        if chosen:
            add(i,i+1,*chosen)
    # 只传递同一词条内的等价字形，不用邻近正文推测缺失的题头。
    for k,h in enumerate(headings):
        start,end=h["start"],h["end"]
        title=apply(base,[c for c in changes if start<=c["start"]<end and c["start"]!=c["end"]],start,end)
        limit=headings[k+1]["start"] if k+1<len(headings) else len(base)
        for e in events:
            if not (e["kind"]=="竖划" and e["state"]!="待核" and end<=e["out_start"]<limit):
                continue
            old=e["after"]
            if len(title)!=len(e["heading"]) or not all(same_form(a,b) for a,b in zip(title,e["heading"])):
                continue
            if e["heading"].count(old)==1:
                p=e["heading"].index(old)
                add(e["out_start"],e["out_end"],title[p:p+len(old)],"重文沿用本条大字题头字形")
    return sorted(changes,key=lambda c:(c["start"],c["end"]))


def apply(base,changes,start=0,end=None):
    parts=[]
    for c in sorted(changes,key=lambda c:(c["start"],c["end"])):
        i,j=c["start"],c["end"]
        assert start<=i<=j and base[i:j]==c["before"]
        parts.extend((base[start:i],c["after"]))
        start=j
    return "".join(parts)+base[start:end]


def run():
    r=read(SOURCE/"重文还原.json")
    base=r["text"]
    assert base==(SOURCE/"重文还原稿.txt").read_text(encoding="utf8")
    views=inputs()
    changes=optimize(r,views,language_counts()[1])
    OUT.mkdir(exist_ok=True)
    all_stages={"原稿":[], "仅去重":[c for c in changes if c["stage"]=="去重"],
                "仅候选":[c for c in changes if c["stage"]=="候选"], "合并优化":changes}
    products={k:apply(base,v) for k,v in all_stages.items()}
    for name,text in products.items():
        (OUT/f"{name}.txt").write_text(text,encoding="utf8")
    audit=dict(source=digest(base),inputs={n:digest(s) for n,s in zip(NAMES,views)},
               changes=changes,hashes={k:digest(v) for k,v in products.items()})
    (OUT/"改动依据.json").write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding="utf8")
    print(f"共 {len(changes)} 项改动，输出到 {OUT}")
    return audit


if __name__=="__main__":
    run()
