"""只读工作台，按卷重算与冻结 OCR 的一致率。绝不把判读或点校结果写回 OCR。"""
import json
import os
import sqlite3
import sys
from contextlib import closing
from html import escape
from pathlib import Path
from 导出对照 import path
from 跨卷分栏 import ROOT,OUT,PDF,CACHE,key,samples,read,save
from 跨卷合并 import fast,digest,clean
from 词条对齐 import align_entries,BOUNDARY_FORMS,segments
from 字位判定 import evaluate
from 差异核验 import review_history
from 卷导航 import INDEX,attach,link,update_links


def manuscript(v):
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        title,raw,revision,saved=db.execute(
            "SELECT title,content,revision,updated_at FROM research_units WHERE id=?",(v["unit"],)
        ).fetchone()
    if title!=v["title"] or not raw.strip():
        raise ValueError("工作台卷名不符或正文为空 "+v["title"])
    sha=digest(raw)
    folder=OUT/key(v)/"点校快照"
    folder.mkdir(exist_ok=True)
    snapshot=folder/f"第{revision}版-{sha[:16]}.txt"
    if not snapshot.exists():snapshot.write_bytes(raw.encode())
    if snapshot.read_bytes()!=raw.encode():raise ValueError("快照校验失败")
    return raw,dict(unit=v["unit"],revision=revision,saved=saved,raw_sha256=sha)


def place_titles(raw,hyp,heads):
    # 只固定与粗对齐分界相同、长度合理的大字块，避免把相邻题头强行挪位。
    rough={}
    for op,i,j in fast(clean(raw).translate(BOUNDARY_FORMS),hyp.translate(BOUNDARY_FORMS)):
        rough.setdefault(i,j)
    titles={h["start"]:h for h in heads if h["title"]}
    result=[]
    i=0
    for e in segments(raw):
        h=titles.get(rough[i])
        length=e["title_length"]
        if length and h and (len(h["title"])==length or
               (abs(len(h["title"])-length)==1 and h["title"][:1]==e["text"][:1] and
                not e["text"].startswith(h["title"]) and not h["title"].startswith(e["text"][:length]))):
            result.append(h)
        i+=len(e["text"])
    return result


def annotate(e,cells):
    e["cells"]=cells
    e["ids"]=[t[2] for t in cells if t[2]]
    length=e["title_length"]
    if not length:return
    if "heading" not in e:
        for n,t in enumerate(cells,1):
            if t[0]:length-=1
            if not length:break
        e["title_cells"]=n
        e["heading"]=dict(title="".join(t[1] for t in cells[:n]),estimated=True)
    head=cells[:e["title_cells"]]
    assert "".join(t[0] for t in head)==clean(e["name"])
    assert "".join(t[1] for t in head)==e["heading"]["title"]
    e["title_ids"]=[t[2] for t in head if t[2]]


def compare(v,product,*,folder=None,source_pair=None):
    k=key(v)
    folder=folder or OUT/k
    hyp=product["text"]
    if product["volume"]!=v or digest(hyp)!=product["sha256"] or clean(hyp)!=hyp:
        raise ValueError("冻结 OCR 校验失败 "+k)
    raw,source=source_pair or manuscript(v)
    ref=clean(raw)
    heads=place_titles(raw,hyp,product["headings"])
    entries,trace=align_entries(raw,hyp,set(),heads,aligner=fast)
    score=evaluate([hyp],ref,set(),trace=trace,require_restored=True)
    groups=score.pop("groups")
    assert not score.pop("ignored")
    lookup={(r["ref_pos"]-1,r["out_pos"]-1):r for rows in groups.values() for r in rows}
    tags={}
    for n,event in enumerate(product["events"]):
        for pos in range(event["out_start"],event["out_end"]):tags[pos]=n
    original={}
    for op,i,j in fast(product["before"],hyp):
        if op!="D":original[j]=(product["combined"][i],tags.get(i)) if op!="I" else ("",None)
    zones=read(CACHE/k/"分区.json") if "zones" not in product else product["zones"]
    locs=[]
    for col in product["columns"]:
        assert len(locs)==col["start"]
        name='原图/p%02d-c%02d.png'%(col["page"],col["column"])
        if folder.name=="通用P1":name="../通用P0/"+name
        with (folder/name).open("rb") as f:
            f.seek(16)
            width,height=(int.from_bytes(f.read(4),"big") for _ in range(2))
        sections=zones[Path(name).stem]
        weights=[(b-a)/(r-l) for l,a,r,b,_ in sections]
        for j in range(col["start"],col["end"]):
            slot=sum(weights)*(j-col["start"]+.5)/(col["end"]-col["start"])
            for (_,top,_,bottom,_),weight in zip(sections,weights):
                if slot<=weight:break
                slot-=weight
            y=round(top+(bottom-top)*slot/weight)
            locs.append((col,name,width,height,y))
    assert len(locs)==len(hyp)
    cases=[]
    previews=[]
    for index,e in enumerate(entries):
        cells=[]
        columns={}
        start=e["start"]
        limit=start+len(e["text"])
        for op,i,j in trace[e["first"]:e["last"]]:
            a=ref[i] if op!="I" else ""
            b=hyp[j] if op!="D" else ""
            col,name,width,height,y=locs[min(j,len(locs)-1)]
            page,c=col["page"],col["column"]
            columns[page,c]=[width,0,height]
            case_id=""
            if op!="=":
                row=lookup[i,j]
                char=a or b
                assert row["ref"]==a and row["out"]==b and a!=b
                case_id=f"A{len(cases)+1:03d}"
                end=i+len(a)
                cases.append(dict(id=case_id,entry=index,start=i,end=end,old=a,options=[b],
                     out_pos=j+1,restored_pos=j+1,page=page,column=c,full=name,crop=name,scan=[width,height,y],
                     left=ref[max(start,i-12):i],right=ref[end:min(end+12,limit)],
                     ocr_left=hyp[max(e["out_start"],j-12):j],
                     ocr_right=hyp[j+len(b):min(j+len(b)+12,e["out_end"])],
                     char=char,count=len(groups[char]),category=row["category"]))
            old,tag=original[j] if op!="D" else ("",None)
            reason=product["events"][tag]["kind"] if tag is not None else ""
            cells.append([a,b,case_id,reason,old,tag])
        e["columns"]=list(columns)
        previews.append(list(columns.values()))
        annotate(e,cells)
        assert "".join(t[0] for t in cells)==e["text"]
        assert "".join(t[1] for t in cells)==hyp[e["out_start"]:e["out_end"]]
    assert len(cases)==score["edits"]==len(lookup)
    assert [id for e in entries for id in e["ids"]]==[c["id"] for c in cases]
    meta=dict(**source,kind="direct-v1",title=v["title"],model="PaddleOCR-VL 1.8 · 多视图融合与 P0 复核",
              ocr_sha256=digest(hyp),restored_sha256=digest(hyp),events=product["events"],
              ocr="OCR.txt",score=score,reference=ref,mask=[],cases=cases,entries=entries,
              pdf=link(PDF/v["pdf"],folder/"逐条核验.html"))
    if "source" in product:
        meta["model"]="通用 P0 · 校栏重读与跨栏重文还原"
    if product.get("stage")=="通用P1":
        meta["model"]="通用 P1 · 同卷字形互证与重文校验"
    meta["pack"]=digest(json.dumps(meta,ensure_ascii=False,sort_keys=True))
    return meta,previews

def put(target,text):
    tmp=target.with_suffix(".html.tmp")
    tmp.write_text(text,encoding="utf8")
    tmp.replace(target)


def render(v,meta,previews,*,folder=None,added=None):
    k=key(v)
    folder=folder or OUT/k
    target=folder/"逐条核验.html"
    history=review_history(meta,folder)
    html=(ROOT/"核验界面.html").read_text(encoding="utf8")
    html=html.replace("续集第三十三卷",v["title"]).replace("xj033-",k+"-")
    a=html.index(" <p>点校稿按行首")
    b=html.index("同一 OCR 结果下",a)
    html=html[:a]+""" <p>本卷以工作台现存正文为参照。只忽略标点和空白，按词条对齐，异读、漏字和多字各计一处。重复出现的差异逐次计入。先按影印的大字题头还原竖划，不能确定的符号保留待核。题头无法独立定位时按点校格式估算分界，文字仍来自冻结 OCR。</p>
 <p>可以在影印状况中手动标注污损，标记不会自动改分。改稿后双击「古籍OCR实验」中的「更新三卷对照.cmd」，再刷新已打开的核验页。"""+html[b:]
    a=html.index('$("summary").textContent=')
    b=html.index('$("filter").add',a)
    html=html[:a]+'''$("summary").textContent="与点校稿一致率 "+percent(100-S.cer_percent)+"　·　计分 "+S.N+" 字　·　"+S.edits+" 处差异　·　"+S.types+" 个字种　（待人工核验）";
$("info").textContent=Object.entries(S.categories).map(([name,n])=>name+" "+n+" 处").join("，")+"。";
'''+html[b:]
    html=html.replace('n?"大字题头 · "+','n?(entry.heading.estimated?"题头（按格式估位） · ":"大字题头 · ")+')
    html=html.replace('OCR 大字','OCR 题头').replace('e.heading?.title??"待定位"', '(e.heading?.title||"∅")+(e.heading?.estimated?" ＊":"")')
    html=html.replace('+" 条";\n$("openCatalog").onclick','+" 条　＊ 按格式估位";\n$("openCatalog").onclick')
    html=html.replace('显示还原前读数','显示还原与 P0 复核前读数').replace('采纳还原稿','采纳 OCR')
    html=html.replace("局部按字位估算。","图中位置按字位估算，可上下滚动。")
    html=html.replace("</style>", """#large{overflow-y:auto;max-height:470px;scrollbar-gutter:stable}
#large img{width:158px;max-height:none}
</style>""",1)
    html=html.replace("img.src=active?c.full:c.crop;",'''const [w,h,y]=c.scan;
 img.style.aspectRatio=w+" / "+h;
 img.src=c.full;
 frame.scrollTop=y*img.clientWidth/w-frame.clientHeight/2;
''')
    if added is not None:
        html=html.replace("显示还原与 P0 复核前读数","显示竖划展开前读数")
        html=html.replace("const quickFilters=new Map();","const newSites=new Set("+json.dumps(added)+");const quickFilters=new Map();")
        html=html.replace('["bars","竖划待还原"', '["newDiff","新增差异",c=>newSites.has(c.id)],["bars","竖划待还原"')
        html=html.replace("_直比判读.json","_通用P0判读.json").replace("_污损与错字.csv","_通用P0污损与错字.csv")
    if folder.name=="通用P1":
        html=html.replace('a.href="原图/p','a.href="../通用P0/原图/p').replace('_通用P0','_通用P1')
    for tag,obj in (("SLICES",previews),("DAMAGE",{}),("HISTORY",history),("PAYLOAD",meta)):
        html=html.replace("__"+tag+"__",json.dumps(obj,ensure_ascii=False).replace("<","\\u003c"))
    put(target,attach(html,target,k))
    save(folder/"直比清单.json",meta)


def metrics(meta):
    return {k:meta[k] for k in ("unit","title","revision","saved","raw_sha256","ocr_sha256","score","pack")}


def record(v,m):
    folder=OUT/key(v)
    file=folder/"首次对照.json"
    if not file.exists():save(file,metrics(m))
    first=read(file)
    if first["ocr_sha256"]!=m["ocr_sha256"] or first["unit"]!=m["unit"]:
        raise ValueError("识别稿或卷号已变，不能覆盖首轮对照。")
    return first


def overview(rows):
    lines=[]
    for v,m,first in rows:
        folder=OUT/key(v)
        if m.get("improved"):folder=folder/m.get("stage","通用P0")
        s=m["score"]
        previous=first["score"]
        op=s["operations"]
        lines.append(f"""<tr>
        <td><a href="{link(folder/'逐条核验.html',INDEX)}">{escape(v['title'])}</a><small>{v['pages']} 页　<a href="{link(folder/'OCR.txt',INDEX)}">OCR 全文</a></small></td>
        <td>第 {m['revision']} 版<small>{m['raw_sha256'][:10]}</small></td>
        <td>{s['N']:,}</td><td>{op.get('S',0)}</td><td>{op.get('D',0)}</td><td>{op.get('I',0)}</td><td>{s['edits']:,}</td>
        <td><b>{100-s['cer_percent']:.2f}%</b></td>
        <td>{100-previous['cer_percent']:.2f}%<small>第 {first['revision']} 版 · {previous['edits']} 处</small></td>
        <td><a class="go" href="{link(folder/'逐条核验.html',INDEX)}">逐条核验 →</a></td></tr>""")
    batch=read(OUT/"抽样.json")
    html="""<!doctype html><html lang="zh-CN"><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>跨卷对照 · 古今合璧事類備要</title><style>
body{background:#f8f7f3;color:#282720;font:16px/1.7 "Microsoft YaHei",sans-serif;margin:0}
main{margin:auto;padding:5vw 4vw;max-width:1180px}h1{font:600 32px/1.4 SimSun,serif;margin:0 0 6px}
a{color:#793423;text-underline-offset:4px}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;white-space:nowrap}
section{overflow:auto;margin:24px 0}th,td{padding:16px 12px;text-align:right;border-bottom:1px solid #d6d2c8}
th{border-top:2px solid #34372e;font-size:14px;color:#625e55}td{background:#fffefa}td:first-child,th:first-child{text-align:left}
small{display:block;color:#625e55;font-size:13px}b{font-size:19px;color:#285048}.go{font-size:14px}
p{margin:8px 0}footer{margin-top:26px;border-top:1px solid #d6d2c8;padding-top:16px;font-size:14px;color:#625e55}
</style><main><h1>古今合璧事類備要 · 跨卷对照</h1>
<p>每卷独立计分。点校稿尚待核验，当前一致率不能直接当作 OCR 准确率。</p>
<section><table><thead><tr><th>卷名</th><th>点校稿</th><th>计分字数</th><th>异读</th><th>漏字</th><th>多字</th><th>差异</th><th>当前一致率</th><th>首次一致率</th><th>影印</th></tr></thead><tbody>"""+''.join(lines)+f"""</tbody></table></section>
<p>一致率 = 1 −（异读 + 漏字 + 多字）÷ 本卷点校稿字数。按词条对齐，忽略标点和空白。重复差异按出现次数计。漏字、多字均以现有点校稿为参照。</p>
<p>点卷名查看原图和逐字对照。判读在当前浏览器按卷保存，换电脑前请分别导出。要更新分数，请在工作台改稿后双击「古籍OCR实验」内的「更新三卷对照.cmd」。</p>
<footer>从 {batch['eligible']} 卷中随机抽取，种子 {batch['seed']}。三卷均已从外卷字频语料中排除。版本下方为点校稿正文摘要。<br>
<a href="{link(ROOT/'结果/卷三十三复验/P0优化/人工判读复测.html',INDEX)}">返回续集第三十三卷 · 人工判读复测</a></footer></main></html>"""
    if any(m.get("improved") for _,m,_ in rows):
        html=html.replace("<section><table>",'<p>当前采用通用 P0 修复稿。<a href="通用P0复测.html">比较同一版点校稿下修复前后的差异</a>　<a href="首次差异分析.html">首次分析</a></p><section><table>')
        if (OUT/"通用P0初判.html").is_file() and (OUT/"初判摘要.json").is_file():
            frozen={x["key"]:x["pack"] for x in read(OUT/"初判摘要.json")}
            if frozen=={key(v):m.get("p0pack",m["pack"]) for v,m,_ in rows}:
                html=html.replace('<a href="首次差异分析.html">','<a href="通用P0初判.html">P0 影印初判与预计准确率</a>　<a href="首次差异分析.html">')
        if all(m.get("stage")=="通用P1" for _,m,_ in rows):
            html=html.replace('当前采用通用 P0 修复稿。','当前采用通用 P1。<a href="通用P1复测.html">同卷互证与重文校验 · 分轮复测</a>　').replace('比较同一版点校稿下修复前后的差异','首轮与 P0 对比')
    put(INDEX,html)


def main():
    rows=[]
    comparisons=[]
    latest=[]
    for v in samples():
        folder=OUT/key(v)
        pair=manuscript(v)
        product=read(folder/"冻结识别.json")
        meta,previews=compare(v,product,source_pair=pair)
        first=record(v,meta)
        render(v,meta,previews)
        fixed=folder/"通用P0"
        info=metrics(meta)
        if (fixed/"冻结识别.json").exists():
            from 通用复测 import diff
            improved=read(fixed/"冻结识别.json")
            if improved["source"]!=meta["ocr_sha256"]:raise ValueError("通用 P0 所用基线已变，请重跑识别流程")
            current,previews=compare(v,improved,folder=fixed,source_pair=pair)
            delta=diff(meta,current)
            render(v,current,previews,folder=fixed,added=[x["id"] for x in delta["新增"]])
            comparisons.append((v,meta,current,delta))
            meta=current
            info=dict(metrics(meta),improved=True)
            extra=folder/"通用P1"
            if (extra/"冻结识别.json").exists():
                from 同卷复测 import check
                product=read(extra/"冻结识别.json")
                middle=check(v,product,improved,pair)
                meta,previews=compare(v,product,folder=extra,source_pair=pair)
                delta=diff(current,meta)
                render(v,meta,previews,folder=extra,added=[x["id"] for x in delta["新增"]])
                latest.append((v,current,middle,meta,delta,product))
                info=dict(metrics(meta),improved=True,stage="通用P1",p0pack=current["pack"])
        rows.append((v,info,first))
        s=meta["score"]
        print(v["title"],meta["revision"],s["N"],s["edits"],f'{100-s["cer_percent"]:.2f}%',flush=True)
    if comparisons:
        from 通用复测 import report
        report(comparisons)
    if latest:
        from 同卷复测 import report as report_latest
        report_latest(latest)
    overview(rows)
    update_links()
    if "--open" in sys.argv:os.startfile(INDEX)


if __name__=="__main__":
    main()
