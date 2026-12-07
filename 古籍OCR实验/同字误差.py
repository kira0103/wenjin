"""对同一固定的最小编辑对齐同时统计字次、错字种类和具体混淆类型。"""
import json
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from 评测 import alignment, clean

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "结果"
LAB = OUT / "卷三十三复验"
LAB.mkdir(exist_ok=True)


def reference():
    raw = (OUT / "第15版点校稿.txt").read_bytes()
    meta = json.loads((OUT / "对照来源.json").read_bytes())
    assert meta["revision"] == 15 and sha256(raw).hexdigest() == meta["sha256"]
    return clean(raw.decode("utf-8"))


def evaluate(label, pages, ref):
    pages = [clean(s) for s in pages]
    assert len(pages) == 5 and all(pages)
    text = "".join(pages)
    page_at = [(p,i+1) for p,s in enumerate(pages,1) for i in range(len(s))]
    types = defaultdict(list)
    pairs = Counter()
    ops = Counter()
    for tag,i,j in alignment(ref,text):
        if tag=="=": continue
        a = "" if tag=="I" else ref[i]
        b = "" if tag=="D" else text[j]
        category = a or b
        p,pos = page_at[min(j,len(text)-1)]
        types[category].append(dict(op=tag,reference=a,output=b,reference_position=i+1,
                                    page=p,page_offset=pos,context=ref[max(0,i-5):i+6]))
        ops[tag]+=1
        pairs[tag,a,b]+=1
    total=sum(ops.values())
    ordered=sorted(types.items(),key=lambda row:(-len(row[1]),row[0]))
    record=dict(label=label,reference_chars=len(ref),output_chars=len(text),edits=total,
                substitutions=ops["S"],missing=ops["D"],extra=ops["I"],
                character_types=len(types),pair_types=len(pairs),type_error_rate=len(types)/len(ref),
                per_occurrence_CER=total/len(ref),pairs=[dict(op=t,ref=a,out=b,count=n)
                for (t,a,b),n in pairs.most_common()],grouped=dict(ordered),pages=pages)
    (LAB/f"{label}.json").write_text(json.dumps(record,ensure_ascii=False,indent=1),encoding="utf-8")
    return record


if __name__=="__main__":
    ref=reference()
    prev=json.loads((OUT/"逐轮/R34.json").read_bytes())
    r=evaluate("原最佳自动稿",prev["pages"],ref)
    lines=["同一参考字的替换和漏字合计一次；多字使用实际多出的字，同字合并。页码为对齐位置。",
           f"整卷 {len(ref)} 字，按字次有 {r['edits']} 次编辑；按字种 {r['character_types']} 类；按操作及字对 {r['pair_types']} 类。",""]
    for ch,items in r["grouped"].items():
        patterns=Counter(f"{i['reference'] or '∅'}→{i['output'] or '∅'}" for i in items)
        lines.append(f"{ch}　{len(items)}次　"+"，".join(f"{k} ×{n}" for k,n in patterns.items())
                     +"　页 "+"、".join(str(p) for p in sorted({i["page"] for i in items})))
    (LAB/"重复错字统计.txt").write_text("\n".join(lines)+"\n",encoding="utf-8")
    reviewed=(OUT/"影印校读稿.txt").read_text(encoding="utf-8")
    import re
    pages=re.split(r"〔影印第\d页〕",reviewed)[1:]
    for result in (r,evaluate("已有参照校读稿",pages,ref)):
        print(result["label"], result["edits"], result["character_types"], result["pair_types"])
