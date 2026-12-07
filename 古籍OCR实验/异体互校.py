"""从两种识别模型的实字候选和公开异体字典择读，仅以其他卷字频选择写法。"""
import json,math,re,zipfile
from collections import defaultdict
from functools import lru_cache
from 释读同形字 import ROOT,OUT,LAB,align
from 外卷复核 import house_forms
from 融合 import language_counts,variants
from 评测 import clean


def glyph_table():
    related=defaultdict(set)
    with zipfile.ZipFile(ROOT/"运行缓存/Unihan.zip") as z:
        for line in z.read("Unihan_Variants.txt").decode("utf-8").splitlines():
            if not line.startswith("U+"):continue
            cp,field,data=line.split("\t")
            if field not in ("kZVariant","kTraditionalVariant","kSimplifiedVariant","kSemanticVariant","kSpecializedSemanticVariant"):continue
            src=chr(int(cp[2:],16))
            for part in data.split():
                match=re.match(r"U\+([0-9A-F]+)",part)
                if match:
                    other=chr(int(match[1],16))
                    related[src].add(other);related[other].add(src)
    for c,vs in variants().items():related[c].update(vs)
    return related


def context(text,i,c,counts):
    score=.13*math.log1p(counts[1][c])
    for n,w in [(2,.63),(3,.83),(4,.73)]:
        for k in range(max(0,i-n+1),min(i+1,len(text)-n+1)):
            word=text[k:i]+c+text[i+1:k+n]
            score+=w*math.log1p(counts[n][word])
    return score


def choose(base,alt,counts,links,threshold):
    base=house_forms(base,counts)
    alt=house_forms(alt,counts)
    raw=list(base)
    # 有另一种模型的像素读数对应这个字位时择读；字典只提供写法，不补正文。
    for op,i,j in align(base,alt):
        if op not in ("S","="):continue
        a,b=base[i],alt[j]
        if b in "|丨〡":continue
        cand={a,b}
        for ch in (a,b):
            for form in links.get(ch,()):
                if counts[1][form]>max(6,counts[1][ch]*3):
                    cand.add(form)
        if len(cand)<2:continue
        def merit(c):
            prior=1.6 if c==a else (.85 if c==b else -.9)
            return context(base,i,c,counts)+prior
        best=max(sorted(cand),key=merit)
        if best!=a and merit(best)-merit(a)>threshold:raw[i]=best
    return "".join(raw)


if __name__=="__main__":
    links=glyph_table()
    counts=language_counts()
    base=json.loads((LAB/"重文展开候选.json").read_bytes())
    alt=["".join(clean(json.loads(f.read_bytes())["text"]) for f in sorted((LAB/"通古版面块").glob(f"p{p:02d}*.json"))) for p in range(1,6)]
    for name,threshold in [("异体保守",2.),("异体互校",.4),("异体宽选",-.3)]:
        pages=[choose(a,b,counts,links,threshold) for a,b in zip(base,alt)]
        (LAB/f"{name}候选.json").write_text(json.dumps(pages,ensure_ascii=False),encoding="utf-8")
