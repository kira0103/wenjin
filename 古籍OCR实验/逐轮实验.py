"""保留每轮候选全文，用相同口径计分；连续十轮不超最佳即停止。"""
import argparse
from collections import Counter
import json
import re
from pathlib import Path
from 融合 import ROOT, OUT, VIEWS, BASE_WEIGHTS, load_views, lattice, language_counts, decode
from 评测 import alignment, clean

RUNS=OUT/"逐轮"
RUNS.mkdir(exist_ok=True)


def score(pages,ref):
    output="".join(pages)
    counts=Counter(tag for tag,i,j in alignment(ref,output))
    return dict(N=len(ref),S=counts["S"],D=counts["D"],I=counts["I"],
                distance=counts["S"]+counts["D"]+counts["I"])


def main():
    arg=argparse.ArgumentParser()
    arg.add_argument("--through",type=int,default=99)
    args=arg.parse_args()
    ref=clean((OUT/"第15版点校稿.txt").read_bytes().decode())
    log=[]
    best=None
    stale=0
    def save(name,detail,pages):
        nonlocal best,stale
        k=len(log)+1
        path=RUNS/f"R{k:02d}.json"
        if path.exists():
            row=json.loads(path.read_bytes())
            assert row["name"]==name
        else:
            result=score(pages,ref)
            row=dict(round=k,name=name,method=detail,**result,pages=pages)
            path.write_text(json.dumps(row,ensure_ascii=False,indent=1),encoding="utf-8")
        d=row["distance"]
        stale=0 if best is None or d<best else stale+1
        best=d if best is None else min(d,best)
        log.append(dict(**{key:value for key,value in row.items() if key!="pages"},
                        stagnant=stale,best_distance=best))
        (OUT/"逐轮记录.json").write_text(json.dumps(log,ensure_ascii=False,indent=1),encoding="utf-8")
        print(k,name,d,round(100*(1-d/len(ref)),3),"未超最佳",stale,flush=True)
        return stale>=10 or d==0 or k>=args.through

    count=None
    grids={}
    base=[load_views(p,VIEWS[:3]) for p in range(1,6)]
    def processed(n,params):
        nonlocal count
        if count is None:
            count=language_counts()
        if n not in grids:
            grids[n]=[lattice(load_views(p,VIEWS[:n])) for p in range(1,6)]
        return [decode(g,count,**params) for g in grids[n]]
    def round_decode(name,detail,n,params):
        prior=RUNS/f"R{len(log)+1:02d}.json"
        return save(name,detail,[] if prior.exists() else processed(n,params))
    initial=[
        ("整页直接识别","原图直接进入官方管线，由 PP-DocLayoutV3 判断区域和读序。"),
        ("整栏识别","依版框切为62个有字栏，按右至左读序拼接。"),
        ("拆双行小注","将大小字交界分开，双行小注分右、左小行识别。")]
    for i,(name,detail) in enumerate(initial):
        if save(name,detail,[r[i] for r in base]): return
    early=[
        ("三路逐字投票","对齐整页、整栏、小注三路 GPU 输出，逐位置多数决；平票优先整页。",dict(weights=[1,1,1],lm=0)),
        ("加入外卷二字词频","在三路候选中，用同书其余366份文件的二字搭配择读。",dict(weights=[1.6,1,1],order=2,lm=.55)),
        ("三字上下文","把二字搭配扩展到三字上下文，保留视觉证据权重。",dict(weights=[1.6,1,1],order=3,lm=.55)),
        ("异体候选","在 OCR 有读数处增加 OpenCC 字形候选，以三字搭配和图像票数择字。",dict(weights=[1.6,1,1],order=3,lm=.55,variant=.25))]
    for name,detail,params in early:
        if round_decode(name,detail,3,params): return
    for i,(name,detail) in enumerate([
        ("短段放大","对长小注沿低墨量行切短，放大1.6倍，用原模型重读。"),
        ("去纸底","扣除纸底亮度起伏和版线边缘，再用原模型重读。"),
        ("竖字横排","依据字高和横向墨迹谷值切字，保持字形方向，重组成横排短行。")],3):
        if save(name,detail,[load_views(p,VIEWS[:i+1])[i] for p in range(1,6)]): return
    settings=dict(weights=BASE_WEIGHTS,order=3,lm=.55,variant=.25)
    if round_decode("六路融合","将三种新图像读数加入已有三路的加权对齐和三字词频择读。",6,settings): return
    six_distance=log[-1]["distance"]
    from 外卷复核 import house_forms,parallels
    def best_pages():
        selected=min(log,key=lambda r:r["distance"])
        return json.loads((RUNS/f"R{selected['round']:02d}.json").read_bytes())["pages"]
    if count is None: count=language_counts()
    if save("按外卷用字统一字形","以当前最佳输出为底，在 OpenCC 同组候选中采用其他卷至少六倍频次的常用写法。",
            [house_forms(s,count) for s in best_pages()]): return
    prior=RUNS/f"R{len(log)+1:02d}.json"
    corrected=[]
    if not prior.exists():
        corrected,evidence=parallels(best_pages(),count)
        (OUT/"跨卷引文依据.json").write_text(json.dumps(evidence,ensure_ascii=False,indent=1),encoding="utf-8")
    if save("跨卷平行引文","以两个五字连续片段为定位依据，用其他卷重出的引文核对中间至多三字的异读。",corrected): return
    # 每一试验相对于当前最优的六路参数只改变指定因素。整卷评价只决定保留哪组参数。
    trials=[
        ("四字上下文","扩大到四字片段，利用古文习语。",dict(order=4)),
        ("降低横排票重","横排切字可能跨字，降低该路对异读的影响。",dict(weights=[1.6,1,1,.95,.95,.35])),
        ("减轻漏识票","把空读数的权重乘0.72，让其他视图补出短小字符。",dict(missing=.72)),
        ("增强异体候选","提高外卷支持的异体候选相对视觉权重。",dict(variant=.48)),
        ("反向读上下文","从行末向前解码，利用后一字消解前一字的歧义。",dict(backward=True)),
        ("收紧语言修正","限制词频对每个字的贡献，保护古籍罕用字。",dict(cap=3)),
        ("增强语言权重","提高词频在视觉候选间的择字权重。",dict(lm=.85)),
        ("降低词频平滑","让已有的固定搭配在竞争读法中获得更大权重。",dict(smoothing=2)),
        ("加强长段票重","整页与整栏保留较长上下文，提高二者的视觉票重。",dict(weights=[2.2,1.4,.8,.7,.85,.55])),
        ("扩大搜索","候选上下文上限由18扩大到48，保留更多延迟消歧的路径。",dict(beam=48)),
        ("较弱异体先验","缩小非原始字形候选的初始票数，检查是否过度改字。",dict(variant=.12)),
        ("更强词频平滑","提高稀有搭配的回退强度。",dict(smoothing=18)),
        ("降低语言权重","增强图像相对权重，保留低频字。",dict(lm=.32)),
        ("偏重小注","给予细分及短段图像更高权重。",dict(weights=[1.2,.8,1.5,1.35,1,.7])),
        ("进一步保护短字","进一步降低空读数投票。",dict(missing=.5)),
        ("均衡各视图","六路图像采用相同视觉权重，保留当前最佳语言参数。",dict(weights=[1]*6)),
        ("扩展异体搜索","提高异体候选上限，对图像近形异读开放更强竞争。",dict(variant=.65)),
        ("退回二字搭配","检验二字搭配在六路融合中的表现。",dict(order=2)),
        ("重视清底图","让去底读数在褪色部位有更大权重。",dict(weights=[1.6,1,.9,.9,1.55,.5])),
        ("更长候选束","提高到96个上下文，核对解码搜索是否充分。",dict(beam=96)),
    ]
    best_six=six_distance
    for name,detail,change in trials:
        candidate={**settings,**change}
        if candidate==settings: continue
        # 将六路候选的新增读法与最佳文本复核，保留至少两种原始视觉读数支持的改动。
        vp=RUNS/f"R{len(log)+1:02d}.json"
        chosen=[]
        if not vp.exists():
            readings=processed(6,candidate)
            for p,(prior,alternative) in enumerate(zip(best_pages(),readings),1):
                obs=load_views(p)
                chunks=[]
                for op,i,j in alignment(prior,alternative):
                    if op=="=": chunks.append(prior[i]); continue
                    context=alternative[max(0,j-2):min(len(alternative),j+3)]
                    if len(context)>=3 and sum(context in s for s in obs)>=2:
                        if op!="D": chunks.append(alternative[j])
                    elif op!="I": chunks.append(prior[i])
                chosen.append(house_forms("".join(chunks),count))
        if save(name,detail+" 相对当前最佳稿，五字邻域获至少两路 OCR 支持时才采纳异读，再统一字形。",chosen):return
        if log[-1]["distance"]<best_six:
            best_six=log[-1]["distance"]
            settings=candidate
    from 外卷复核 import title_check,repair_repeats,local_choice
    pdf=ROOT.parent/"中华再造善本_合璧事类备要/02_影印/按卷_v6/xj-033.pdf"
    if save("卷首尾题互校","卷首、卷尾题名相同且卷尾数字与文件名吻合时，采用卷尾读数纠正卷首数字。",
            title_check(best_pages(),pdf)):return
    if save("重文符释读","二或竖划疑似重文号时，用前字和外卷已见的三字搭配验证展开。",
            [repair_repeats(s,count) for s in best_pages()]):return
    views=[load_views(p) for p in range(1,6)]
    local_tests=[
        ("左右邻字择读","在六路图像的同字位异读中，利用前后两侧的三字搭配择字；固定总字数。",{}),
        ("异体上下文复核","让 OpenCC 同组字形也进入两侧搭配比较。",dict(allow_forms=True)),
        ("四字短语复核","加入跨越疑字的四字短语。",dict(order=4,allow_forms=True)),
        ("双图像支持","同字位须有两路图像支持，限制词频对罕见原字的影响。",dict(min_views=2)),
        ("提高用字门槛","两侧证据必须超过更高阈值才改字。",dict(strength=3.2,allow_forms=True)),
        ("从后向前消歧","由页末向前，先解决疑字右侧的异读。",dict(reverse=True,allow_forms=True)),
        ("优先图像票数","提高多路图像对同一字形的一致读数的权重。",dict(prior=2.1)),
        ("二字短搭配","仅用二字搭配，减少外卷长引文对局部读数的影响。",dict(order=2,allow_forms=True)),
        ("校回邻近复字","增加前后8字内实际出现过的字，以强词频证据校回复字。",dict(allow_new=True,radius=8,strength=4.5)),
        ("严格四字证据","四字搭配、两个图像读数与较高改字阈值联合筛选。",dict(order=4,min_views=2,strength=3)),
        ("保留孤证读法","允许单路图像支持的字，降低词频改字阈值。",dict(strength=.8)),
        ("反向四字证据","从右侧起复核四字短语，限定异体候选。",dict(order=4,reverse=True,allow_forms=True)),
    ]
    for name,detail,params in local_tests:
        path=RUNS/f"R{len(log)+1:02d}.json"
        pages=[] if path.exists() else [local_choice(s,v,count,**params) for s,v in zip(best_pages(),views)]
        if save(name,detail,pages):return


if __name__=="__main__":
    main()
