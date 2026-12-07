"""本卷五折留页。每折只用其他四页的点校文字训练，保留该折的逐页输出。"""
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np
from 异体互校 import glyph_table, context
from 释读同形字 import align
from 融合 import language_counts, load_views
from 同字误差 import OUT, LAB, reference
from 评测 import clean


def slots(base, other):
    # 奇数槽对应底稿单字，偶数槽容纳相邻两字之间的一段漏文。
    result = [""] * (2 * len(base) + 1)
    for tag, i, j in align(base, other):
        if tag != "D":
            result[2*i + (tag != "I")] += other[j]
    return result


def features(base, views, counts, links, guard=False):
    aligned = [slots(base, view) for view in views]
    arrays, choices = [], []
    for k, row in enumerate(zip(*aligned)):
        i = k // 2
        original = base[i] if k % 2 else ""
        candidates = set(row) | {original}
        if guard and not k%2:
            candidates = {w for w in candidates if len(w)<=3 or (len(w)<=12 and row.count(w)>=2)}
        for char in tuple(candidates):
            if len(char) == 1:
                candidates.update(c for c in links.get(char, ()) if counts[1][c] >= max(9, 2*counts[1][char]))
        options = sorted(candidates)
        choices.append(options)
        rows = []
        for word in options:
            if len(options) == 1:
                rows.append(None)
                continue
            left = base[max(0, i-3):i]
            right = base[i+k%2:i+k%2+3]
            pair = left + word + right
            start, end = len(left), len(left) + len(word)
            ngrams = []
            for n in (2, 3, 4):
                grams = [pair[j:j+n] for j in range(max(0,start-n+1), min(len(pair)-n+1, end if word else start))]
                values = [math.log1p(counts[n][w]) for w in grams]
                ngrams.extend((max(values, default=0), sum(values)/max(1,len(values))))
            votes = [w == word for w in row]
            rows.append([word == original, k%2 == 0 and word == "", not word, min(5,len(word)),
                         sum(votes)/len(row), any(votes), sum(votes[:6])/6,
                         math.log1p(counts[1][word]) if len(word)==1 else 0,
                         *(int(v) for v in votes), *ngrams])
        arrays.append(None if len(options)==1 else np.asarray(rows, dtype=float))
    return arrays, choices


def fit(samples):
    matrices = [x for x,y in samples]
    x = np.vstack(matrices)
    starts = np.cumsum([0]+[len(m) for m in matrices[:-1]])
    group = np.repeat(np.arange(len(starts)), [len(m) for m in matrices])
    gold = np.zeros(len(x))
    gold[starts+np.array([y for _,y in samples])] = 1
    scale = np.maximum(1, x.std(axis=0))
    x = x / scale
    w = np.zeros(x.shape[1])
    # Adam 最小化每个槽的条件负对数似然与 L2 惩罚。
    moment = np.zeros_like(w)
    variance = np.zeros_like(w)
    for t in range(1,241):
        logits = x @ w
        weight = np.exp(logits-np.maximum.reduceat(logits,starts)[group])
        pred = weight / np.add.reduceat(weight,starts)[group]
        grad = (pred-gold) @ x / len(samples) + .009*w
        moment = .9*moment+.1*grad
        variance = .999*variance+.001*grad**2
        w -= .035*(moment/(1-.9**t)) / (np.sqrt(variance/(1-.999**t))+1e-8)
    return w/scale


def page_references():
    s = reference()
    # 四处页界从原图核实，均位于原页第一个实字，不含页内待校正文。
    anchors = ["皆封人為徐生上書","事類敗謀","百事之禍也","且從師而問焉"]
    assert all(s.count(a)==1 for a in anchors)
    edges = [0, *(s.index(a) for a in anchors), len(s)]
    return [s[a:b] for a,b in zip(edges,edges[1:])]


def predict(bases, tables, refs, use_confusion):
    outputs, audit = [], []
    gold_slots = [slots(b,s) for b,s in zip(bases,refs)]
    for held,(matrices,options) in enumerate(tables):
        train = []
        confusion = {}
        for t,(all_x,all_opts) in enumerate(tables):
            if held==t:
                continue
            for k,(x,opts,y) in enumerate(zip(all_x,all_opts,gold_slots[t])):
                if k%2 and len(y)==1:
                    confusion.setdefault(bases[t][k//2],Counter())[y]+=1
                if x is not None and y in opts:
                    train.append((x,opts.index(y)))
        w = fit(train)
        result = []
        for k,(x,opts) in enumerate(zip(matrices,options)):
            if x is None:
                choice = opts[0]
            else:
                scores = x @ w
                if use_confusion and k%2:
                    seen = confusion.get(bases[held][k//2],{})
                    for a,word in enumerate(opts):
                        scores[a] += .85*math.log1p(seen.get(word,0))
                choice = opts[int(np.argmax(scores))]
            result.append(choice)
        outputs.append("".join(result))
        audit.append(dict(held_out_page=held+1,training_pages=[i+1 for i in range(5) if i!=held],
                          ranked_training_slots=len(train)))
    return outputs, audit


if __name__ == "__main__":
    import argparse
    ap=argparse.ArgumentParser()
    ap.add_argument("--qwen",action="store_true")
    ap.add_argument("--guard",action="store_true")
    args=ap.parse_args()
    counts, links = language_counts(), glyph_table()
    bases = json.loads((LAB/"异体互校候选.json").read_bytes())
    tables = []
    for p,base in enumerate(bases,1):
        views = load_views(p)
        for name in ("通古复读","原最佳自动稿","双模型重文展开"):
            views.append(json.loads((LAB/f"{name}.json").read_bytes())["pages"][p-1])
        if args.qwen:
            files=sorted((LAB/"千问分栏").glob(f"p{p:02d}*.json"))
            assert len(files)==(6 if p==5 else 14)
            views.append(clean("".join(json.loads(f.read_bytes())["text"] for f in files)))
        tables.append(features(base,views,counts,links,args.guard))
    prefix="三模型" if args.qwen else "双模型"
    if args.guard:
        prefix += "限增"
    for control,name in [(False,"留页择字"),(True,"留页字形")]:
        pages,folds = predict(bases,tables,page_references(),control)
        (LAB/f"{prefix}{name}.json").write_text(json.dumps(dict(pages=pages,folds=folds),ensure_ascii=False,indent=1),encoding="utf-8")
