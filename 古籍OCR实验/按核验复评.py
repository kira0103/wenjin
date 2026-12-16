"""读取核验页导出的 JSON，生成独立评分基准及冻结 OCR 的前后对照。"""
import argparse
import json
from pathlib import Path
from 差异核验 import DEST, NAMES, digest, write, witnesses
from 字位判定 import evaluate
from 评测 import clean


def apply_review(meta, decisions):
    cases=meta["cases"]
    if not isinstance(decisions,dict) or set(decisions)-{r["id"] for r in cases}:
        raise ValueError("核验结果包含清单以外的编号")
    base=meta["reference"]
    mask=set(meta["mask"])
    newmask=set()
    pieces=[]
    cursor=0
    length=0
    log=[]
    def copy_to(end):
        nonlocal cursor,length
        if cursor>end:raise ValueError("核验区间重叠")
        newmask.update(length+i-cursor for i in range(cursor,end) if i in mask)
        pieces.append(base[cursor:end])
        length+=end-cursor
        cursor=end
    for row in cases:
        d=decisions.get(row["id"])
        if d is None:continue
        mode=d["mode"]
        if mode in ("defer","keep"):continue
        if mode=="custom":
            if not isinstance(d.get("text"),str):raise ValueError("自行录字的内容缺失")
            new=clean(d["text"])
        elif mode in ("auto","calibrated","reading"):
            new=row["options"][("auto","calibrated","reading").index(mode)]
        else:raise ValueError(f"无法识别的核验结论 {mode}")
        a,b=row["start"],row["end"]
        assert base[a:b]==row["old"] and not set(range(a,b))&mask
        if new==row["old"]:continue
        copy_to(a)
        pieces.append(new);length+=len(new);cursor=b
        log.append(dict(id=row["id"],start=a,end=b,old=row["old"],new=new,mode=mode))
    copy_to(len(base))
    result="".join(pieces)
    assert len(result)==length and len(newmask)==len(mask)
    return result,newmask,log


def run(file,out=None):
    meta=json.loads((DEST/"核验清单.json").read_bytes())
    manifest=dict(meta)
    tag=manifest.pop("pack")
    assert digest(json.dumps(manifest,ensure_ascii=False,sort_keys=True))==tag
    d=json.loads(Path(file).read_text(encoding="utf-8-sig"))
    if (d.get("pack"),d.get("unit"),d.get("revision"))!=(tag,meta["unit"],meta["revision"]):
        raise ValueError("导出来自另一核验清单，请使用对应的清单复评")
    ref,mask,edits=apply_review(meta,d["decisions"])
    out=Path(out) if out else DEST/("复评_"+digest(json.dumps(d["decisions"],ensure_ascii=False,sort_keys=True))[:12])
    out.mkdir(parents=True,exist_ok=True)
    (out/"计分基准_去标点.txt").write_text(ref,encoding="utf-8")
    write(out/"人工勘误记录.json",dict(original_sha256=meta["raw_sha256"],pack=tag,previous=meta["accepted"],new=edits,
                                  decisions=d["decisions"],reference_sha256=digest(ref)))
    summary=[]
    hyps=witnesses()
    assert [digest("".join(h)) for h in hyps]==meta["outputs"],"冻结稿已发生变化"
    for label,h in zip(NAMES,hyps):
        score=evaluate(h,ref,mask)
        write(out/f"{label}_逐字差异.json",score)
        before=evaluate(h,meta["reference"],set(meta["mask"]))
        summary.append((label,before,score))
    decided=sum(x["mode"]!="defer" for x in d["decisions"].values())
    lines=["# 续集第三十三卷人工核验复评","",
           f"已判 {decided} / {len(meta['cases'])} 组，本次修改 {len(edits)} 组。冻结的 OCR 字串保持相同。",
           "",f"计分基准 {len(ref)} 字，竖划对应 {len(mask)} 字免计。两列使用相同的重文号判定规则。","",
           "| 稿件 | 原去重错误率 | 现去重错误率 | 原逐字准确率 | 现逐字准确率 | 现错字种数 | 现差错字次 |",
           "|---|---:|---:|---:|---:|---:|---:|"]
    for name,b,a in summary:
        lines.append(f"| {name} | {b['type_percent']:.2f}% | {a['type_percent']:.2f}% | {100-b['cer_percent']:.2f}% | {100-a['cer_percent']:.2f}% | {a['types']} | {a['edits']} |")
    lines.extend(["","已有参照校读稿曾使用点校稿，仅供判读。数值仅适用于本卷和本次确认的基准。"])
    (out/"复评报告.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    return out


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("decisions")
    ap.add_argument("--out")
    args=ap.parse_args()
    print(run(args.decisions,args.out))
