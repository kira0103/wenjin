"""对三个模型的候选择读，另存按同书其他卷格式排版的点校体例稿。"""
import json
import math
import re
from collections import Counter

from 异体互校 import context, glyph_table
from 留页择字 import slots
from 同字误差 import LAB
from 融合 import corpus, language_counts
from 评测 import clean


def load_columns(name,p):
    files=sorted((LAB/name).glob(f"p{p:02d}-c*.json"))
    assert len(files)==(6 if p==5 else 14)
    return clean("".join(json.loads(f.read_bytes())["text"] for f in files))


def fuse(page, witnesses, counts, links, strength):
    aligned = [slots(page,w) for w in witnesses]
    out=[]
    for k,row in enumerate(zip(*aligned)):
        i=k//2
        old=page[i] if k%2 else ""
        support=Counter(row)
        if not k%2:
            additions=[w for w,n in support.items() if w and len(w)<=4 and n>=2 and not set(w)&set("|丨〡")]
            out.append(max(additions,key=lambda w:(support[w],w)) if additions else "")
            continue
        original_support=support[old]
        if not old in "|丨〡" and support[""]>=3 and not original_support:
            continue
        choices={c for c in row if c and c not in "|丨〡"}|{old}
        choices.update(c for word in tuple(choices) for c in links.get(word,())
                       if counts[1][c]>=max(12,4*counts[1][word]))
        def score(c):
            vision=sum(v for word,v in support.items() if word==c or c in links.get(word,()))*.8
            return context(page,i,c,counts)+vision+.65*support[c]+(1.8 if c==old else 0)
        best=max(sorted(choices),key=score)
        out.append(best if score(best)>score(old)+strength else old)
    return "".join(out)


def edit_format(pages, keep_scan_headings=False):
    # 从其他续集卷尾题和署名取编辑模板，扫描卷的卷数由卷首尾题读取。
    author=Counter()
    template=Counter()
    headings=Counter()
    for f in corpus():
        if "续集" not in f.name:
            continue
        lines=[clean(x) for x in f.read_text(encoding="utf-8-sig").splitlines() if x.strip()]
        if lines[2].endswith("撰"):author[lines[2]]+=1
        for line in lines:
            if line.endswith("理發揮") and len(line)==4: headings[line]+=1
        for line in lines[-4:]:
            if re.fullmatch(r"古今合璧事類備要續集卷[一二三四五六七八九十百]+",line):
                template[re.sub(r"[一二三四五六七八九十百]+$","{}",line)]+=1
    assert sum(author.values())>10 and sum(template.values())>10 and sum(headings.values())>10
    pattern=r"古今合璧事類備要卷之([一二三四五六七八九十百]+)續集"
    result=list(pages)
    for index,add in [(0,author.most_common(1)[0][0]),(-1,"")]:
        result[index]=re.sub(pattern,lambda m:template.most_common(1)[0][0].format(m[1])+add,result[index],count=1)
    if not keep_scan_headings:
        for k,s in enumerate(result):
            result[k]=re.sub(r"性理發揮",headings.most_common(1)[0][0],s)
    return result


if __name__=="__main__":
    import argparse
    ap=argparse.ArgumentParser()
    ap.add_argument("--proof",action="store_true")
    args=ap.parse_args()
    counts,links=language_counts(),glyph_table()
    pages=json.loads((LAB/"异体互校候选.json").read_bytes())
    tong=json.loads((LAB/"通古复读.json").read_bytes())["pages"]
    paddle=json.loads((LAB/"原最佳自动稿.json").read_bytes())["pages"]
    for level,margin in [("宽",-.4),("中",.8),("严",2.3)]:
        results=[]
        for p,s in enumerate(pages,1):
            witnesses=[paddle[p-1],tong[p-1],load_columns("千问分栏",p)]
            if args.proof:
                witnesses.append(load_columns("千问看图校字",p))
            results.append(fuse(s,witnesses,counts,links,margin))
        name=("看图校字" if args.proof else "三读")+level
        for label,lines in [(name,results),(name+"体例",edit_format(results))]:
            (LAB/f"{label}.json").write_text(json.dumps(dict(pages=lines),ensure_ascii=False),encoding="utf-8")
