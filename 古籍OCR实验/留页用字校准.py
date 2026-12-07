"""从其他四页学用字体例。训练输入为固定的无本卷答案 OCR，防止折间传递答案。"""
from collections import Counter,defaultdict
import json
import math
import zipfile
import re
from 留页择字 import page_references
from 同字误差 import LAB,ROOT
from 融合 import variants
from 评测 import alignment


def families():
    table=defaultdict(set)
    for c,alts in variants().items():
        table[c].update(alts)
    with zipfile.ZipFile(ROOT/"运行缓存/Unihan.zip") as z:
        for line in z.read("Unihan_Variants.txt").decode().splitlines():
            f=line.split("\t")
            if len(f)!=3 or f[1] not in ("kSimplifiedVariant","kTraditionalVariant","kZVariant"):continue
            c=chr(int(f[0][2:],16))
            for n in re.findall(r"U\+([A-F0-9]+)",f[2]):
                w=chr(int(n,16))
                table[c].add(w);table[w].add(c)
    return table


def calibration(training,truth,base,held,table,threshold,forms,local):
    confusion=defaultdict(Counter)
    counts,bigrams=Counter(),Counter()
    contexts=defaultdict(Counter)
    for p,(hyp,ref) in enumerate(zip(training,truth)):
        if p==held:continue
        counts.update(ref)
        bigrams.update(ref[k:k+2] for k in range(len(ref)-1))
        for tag,i,j in alignment(hyp,ref):
            if tag not in ("=","S"):continue
            c,y=hyp[i],ref[j]
            confusion[c][y]+=1
            if i>0:contexts["L",hyp[i-1],c][y]+=1
            if i+1<len(hyp):contexts["R",hyp[i+1],c][y]+=1
    out=list(base)
    changes=[]
    for i,c in enumerate(base):
        seen=confusion[c]
        options={c}|{w for w,n in seen.items() if n>=2 or w in table[c]}
        if forms:options.update(w for w in table[c] if counts[w]>=2)
        if len(options)==1:continue
        def score(w):
            v=2.1*math.log1p(seen[w])+1.15*(w==c)
            if w==c or w in table[c]:
                v+=.73*math.log1p(counts[w])
            if local:
                l,r=base[max(0,i-1):i],base[i+1:i+2]
                v+=math.log1p(bigrams[l+w])+math.log1p(bigrams[w+r])
                v+=1.1*math.log1p(contexts["L",l,c][w]+contexts["R",r,c][w])
            return v
        w=max(sorted(options),key=score)
        if w!=c and score(w)-score(c)>threshold:
            out[i]=w
            changes.append(dict(page=held+1,offset=i+1,old=c,new=w,observed_pair=seen[w],training_count=counts[w]))
    return "".join(out),changes


if __name__=="__main__":
    source=json.loads((LAB/"脱稿古文择读体例.json").read_bytes())["pages"]
    base=json.loads((LAB/"留页古文择读体例.json").read_bytes())["pages"]
    truth=page_references()
    table=families()
    for name,threshold,forms,local in [("混淆",.5,False,False),("字形",.4,True,False),
                                      ("词组",.4,True,True),("严选",1.4,True,True)]:
        pages=[]
        audit=[]
        for p,s in enumerate(base):
            result,updates=calibration(source,truth,s,p,table,threshold,forms,local)
            pages.append(result);audit.extend(updates)
        (LAB/f"四页校准{name}.json").write_text(json.dumps(dict(pages=pages,changes=audit),ensure_ascii=False,indent=1),encoding="utf-8")
