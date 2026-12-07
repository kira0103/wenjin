"""在 OCR 见证之间结合古汉语上下文、字形关系、本书用字，逐位择读。"""
import argparse
import json
from collections import Counter,defaultdict
from 异体互校 import context, glyph_table
from 释读同形字 import common
from 三读复核 import load_columns, edit_format
from 留页择字 import slots
from 融合 import language_counts
from 同字误差 import LAB
from 评测 import clean


def inputs(label):
    name = {"脱稿":"看图校字宽","留页":"三模型限增留页择字","校读":"已有参照校读稿"}[label]
    return [clean(s) for s in json.loads((LAB/f"{name}.json").read_bytes())["pages"]]


def run(label,weight,open_choice,pred,observed,source,counts,links):
    pages=[]
    for page,views,scores in zip(source,observed,pred):
        positions=[slots(page,w) for w in views]
        result=[]
        for i,base in enumerate(page):
            row=[x[2*i+1] for x in positions]
            votes=Counter(c for c in row if c and c not in "丨|〡")
            chars=set(votes)|{base}
            for c in tuple(chars):
                chars.update(k for k in links.get(c,()) if counts[1][k]>=6)
            probs=scores[i]
            if open_choice and probs:
                candidate, logp=next(iter(probs.items()))
                if logp>-.28 and probs.get(common(base),-16)<-6:
                    chars.update(k for k in links.get(candidate,set())|{candidate} if counts[1][k]>=16)
            def merit(c):
                attested=sum(n for w,n in votes.items() if common(w)==common(c))
                visual=1.0*attested+.6*votes[c]+1.75*(base==c)
                prior=context(page,i,c,counts)
                return visual+.62*prior+weight*max(-9,probs.get(common(c),-12))
            best=max(sorted(chars),key=merit)
            result.append(best)
        pages.append("".join(result))
    return pages


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("label",choices=["脱稿","留页","校读"])
    parser.add_argument("--prepare",action="store_true")
    args=parser.parse_args()
    label=args.label
    source=inputs(label)
    if args.prepare:
        (LAB/f"{label}遮字输入.json").write_text(json.dumps(["".join(map(common,s)) for s in source],ensure_ascii=False),encoding="utf-8")
    else:
        pred=json.loads((LAB/f"{label}遮字预测.json").read_bytes())
        counts,links=language_counts(),glyph_table()
        observed=[]
        for p in range(1,6):
            views=[load_columns(name,p) for name in ("千问分栏","千问看图校字")]
            views+=[json.loads((LAB/f"{name}.json").read_bytes())["pages"][p-1] for name in ("通古复读","原最佳自动稿")]
            observed.append(views)
        for name,w,opening in [("保守",.75,False),("择读",1.65,False),("纠讹",2.75,True)]:
            result=run(label,w,opening,pred,observed,source,counts,links)
            for suffix,pages in [("",result),("体例",edit_format(result))]:
                (LAB/f"{label}古文{name}{suffix}.json").write_text(json.dumps(dict(pages=pages),ensure_ascii=False),encoding="utf-8")
