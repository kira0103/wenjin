"""在局部图像与两个独立模型都提供证据时回填竖划；无需目标卷点校正文。"""
from collections import Counter,defaultdict
from functools import lru_cache
import json,re
from pathlib import Path
from difflib import SequenceMatcher
from opencc import OpenCC
from 融合 import language_counts
from 外卷复核 import house_forms
from 评测 import alignment,clean

ROOT=Path(__file__).resolve().parent
OUT=ROOT/"结果"
LAB=OUT/"卷三十三复验"
converter=OpenCC("t2s")
marks="|丨〡"
@lru_cache(None)
def common(c):
    if c in marks:return "|"
    s=converter.convert(c)
    return s if len(s)==1 else c


def align(a,b):
    return list(alignment("".join(map(common,a)), "".join(map(common,b))))


def reconstruct(base,tong,records,counts):
    source="".join(clean(r["raw"]) for r in records)
    locations=[]
    for idx,r in enumerate(records):locations.extend([idx]*len(clean(r["raw"])))
    relation=align(source,tong)
    assigned=[None]*len(tong)
    for t,i,j in relation:
        if t!="D":assigned[j]=locations[min(i,len(locations)-1)]
    heads={}
    for idx,r in enumerate(records):
        if not r["wide"]:continue
        fragment="".join(c for j,c in enumerate(tong) if assigned[j]==idx)
        heading=clean(r["heading"])
        if fragment and len(fragment)<=5 and not set(fragment)&set(marks):heading=fragment
        if heading!=fragment and 1<=len(heading)<=4 and len(fragment)>=len(heading):
            suffix=fragment[-len(heading):]
            if any(common(a)==common(b) for a,b in zip(heading,suffix)):heading=suffix
        for title in ("事類","詩集","性理發揮","事理發揮"):
            heading=heading.replace(title,"")
        if 1<=len(heading)<=5:
            if idx-1 in heads and len(heads[idx-1])+len(heading)<=4:heading=heads[idx-1]+heading
            heads[idx]=heading
    spans=defaultdict(list)
    last=None
    for j,c in enumerate(tong):
        key=assigned[j]
        if key in heads:last=key
        if c in marks and last is not None:spans[last].append(j)
    recovered={}
    audit=[]
    for k,indices in spans.items():
        heading=house_forms(heads[k],counts)
        if not heading:continue
        for offset,j in enumerate(indices):
            recovered[j]=heading[offset%len(heading)]
        audit.append(dict(label=heading,marks=len(indices),region=k))
    # 用展开后的等价字对齐，再仅将有符号证据的字传入底稿。
    restored="".join(recovered.get(j,c) for j,c in enumerate(tong))
    out=[]
    for tag,i,j in align(restored,base):
        if i in recovered and tag!="I":out.append(recovered[i])
        elif tag!="D":out.append(base[j])
    return "".join(out),audit


def main():
    records=json.loads((ROOT/"运行缓存/重文分段/分段.json").read_bytes())
    base=json.loads((OUT/"逐轮/R34.json").read_bytes())["pages"]
    counts=language_counts()
    pages=[];audit=[]
    for p,s in enumerate(base,1):
        files=sorted((LAB/"通古版面块").glob(f"p{p:02d}*.json"))
        expected=len(json.loads((OUT/f"原始整页/p{p:02d}.json").read_bytes())["raw"]["res"]["parsing_res_list"])
        assert len(files)==expected
        tong=clean("".join(json.loads(f.read_bytes())["text"] for f in files))
        result,items=reconstruct(s,tong,[r for r in records if r["page"]==p],counts)
        pages.append(result)
        audit.extend(dict(page=p,**r) for r in items)
    (LAB/"图像重文证据.json").write_text(json.dumps(audit,ensure_ascii=False,indent=1),encoding="utf-8")
    (LAB/"重文展开候选.json").write_text(json.dumps(pages,ensure_ascii=False,indent=1),encoding="utf-8")


if __name__=="__main__":main()
