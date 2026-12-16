"""不读取目标卷点校稿。对齐不同视图的 OCR，按视觉票数和其他卷用字选读。"""
import math
from collections import Counter,defaultdict
from functools import lru_cache
import json
from pathlib import Path
import pickle
import gzip

from 评测 import alignment,clean

ROOT=Path(__file__).resolve().parent
OUT=ROOT/"结果"
VIEWS=["原始整页","原始分栏","细分分栏","短段分栏","去底分栏","横排分栏"]
BASE_WEIGHTS=[1.6,1.0,1.0,.95,.95,.8]


def load_views(page,views=VIEWS):
    rows=[]
    for view in views:
        files=sorted((OUT/view).glob(f"p{page:02d}*.json"))
        expected=1 if view=="原始整页" else (6 if page==5 else 14)
        if len(files)!=expected:
            raise ValueError(f"{view} 页{page} 输入不全")
        rows.append(clean("".join(json.loads(p.read_bytes())["text"] for p in files)))
    return rows


def lattice(hyps):
    slots=[[c] for c in hyps[0]]
    for n,hyp in enumerate(hyps[1:],1):
        anchor="".join(Counter(c for c in col if c).most_common(1)[0][0] for col in slots)
        new=[]
        for tag,i,j in alignment(anchor,hyp):
            if tag=="I":
                new.append([""]*n+[hyp[j]])
            else:
                new.append(slots[i]+["" if tag=="D" else hyp[j]])
        slots=new
    return slots


def corpus():
    folder=ROOT.parent/"_work_小字/点校稿"
    files=[p for p in sorted(folder.glob("*.txt")) if "续集第三十三卷_" not in p.name]
    assert len(files)==366 and not any("续集第三十三卷_" in p.name for p in files)
    return files


def language_counts(*,exclude=()):
    files=[p for p in corpus() if p.name not in exclude]
    if exclude and len(files)!=len(corpus())-len(set(exclude)):
        raise ValueError("有待测卷未能从外卷语料剔除")
    cache=ROOT/("运行缓存/跨卷/留出字频.pkl.gz" if exclude else "运行缓存/外卷字频.pkl.gz")
    stamp=[(f.name,f.stat().st_size,f.stat().st_mtime_ns) for f in files]
    if cache.exists():
        with gzip.open(cache,"rb") as f:
            saved,counts=pickle.load(f)
        if saved==stamp:
            return counts
    counts=[Counter() for _ in range(5)]
    for path in files:
        for row in path.read_text(encoding="utf-8-sig").splitlines():
            s=clean(row)
            for n in range(1,5):
                counts[n].update(s[i:i+n] for i in range(len(s)-n+1))
    counts[0][""]=sum(counts[1].values())
    # 只压缩一次，便于反复试验候选排序参数。
    with gzip.open(cache,"wb",compresslevel=1) as f:
        pickle.dump((stamp,counts),f,protocol=4)
    return counts


@lru_cache(maxsize=1)
def variants():
    import opencc
    tables=Path(opencc.__file__).parent/"dictionary"
    mapping=defaultdict(set)
    for name in ("STCharacters","TWVariants","TWVariantsRev","JPVariants","HKVariants","HKVariantsRev"):
        for line in (tables/f"{name}.txt").read_text(encoding="utf-8").splitlines():
            pair=line.split("\t")
            if len(pair)!=2 or len(pair[0])!=1:
                continue
            for ch in pair[1].split():
                if len(ch)==1 and ch!=pair[0]:
                    mapping[pair[0]].add(ch)
    return mapping


def language_score(context,char,counts,order,smoothing,backward):
    # 单字与二至四字连续片段使用递归插值；反向时沿原训练字符串从右向左查询。
    p=(counts[1][char]+.1)/(counts[0][""]+.1*len(counts[1]))
    for n in range(2,min(len(context)+1,order)+1):
        ctx=context[-n+1:]
        w=ctx+char
        if backward:
            ctx,w=ctx[::-1],w[::-1]
        p=(counts[n][w]+smoothing*p)/(counts[n-1][ctx]+smoothing)
    return max(-11,math.log(p))+5.0


def decode(slots,counts,*,weights=BASE_WEIGHTS,order=3,lm=.6,variant=0,beam=18,
           smoothing=6,backward=False,missing=1.,cap=None,context_prior=None):
    if backward:
        slots=slots[::-1]
    paths=[(0.,"")]
    for slot in slots:
        mass=Counter()
        for w,c in zip(weights,slot):
            if w:
                mass[c]+=w
        if not mass:
            continue
        if variant:
            for c,v in list(mass.items()):
                for k in variants().get(c,()):
                    if counts[1][k] and k not in mass:
                        mass[k]=max(mass[k],v*variant)
        mass[""]*=missing
        obs={k:math.log(v) for k,v in mass.items() if v>0}
        proposals={}
        for score,text in paths:
            for c,w in obs.items():
                tail=text+c
                total=score+w
                if c and lm:
                    s=language_score(text,c,counts,order,smoothing,backward)
                    total+=lm*(s if cap is None else max(-cap,min(cap,s)))
                    if context_prior:
                        total+=.18*math.log1p(context_prior.get((text[-1:]+c),0))
                key=tail[-(order-1):] if order>1 else tail[-1:]
                if key not in proposals or total>proposals[key][0]:
                    proposals[key]=(total,tail)
        paths=sorted(proposals.values(),reverse=True)[:beam]
    result=paths[0][1]
    return result[::-1] if backward else result
