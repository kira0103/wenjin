"""初次随卷诊断。只读已冻结的首轮清单和影印证据，不重建核验页或修改评分。"""
import csv
import json
import unicodedata
from collections import Counter
from html import escape as h
from 跨卷合并 import OUT, key, samples, read, clean, norm, digest, Levenshtein, apply
from 融合 import variants
from 字位判定 import FORM_SETS

GROUPS=[
 "竖划未展开","已展开仍不同","卷题与卷末附记","点校稿为「防」","点校稿私用字",
 "字形转换候选","释文漏位疑涉题头","其余漏位","其余多位","其他异读"
]
DESC=[
 "OCR 仍为竖划，包括双方都保留占位但编码不同的位置。",
 "该位曾用题头展开，展开结果与参照仍不一致。也可能涉及题头或对齐。",
 "卷题、其分界附近的附文及书目标签。按所处分段计，不能全部豁免。",
 "同一「防」对应不同字。核对底本和工作台原始录入，禁止整卷替换。",
 "点校稿为 Unicode 私用区字符，需先核对字库映射。",
 "OpenCC 单字简化、异体字表或项目字形表提示有关联。繁简同形也可能异义。",
 "释文连续漏位至少两字，且整段是题头的连续子串。优先看影印有无竖划。",
 "还可能来自裁切、漏行、版次或释文增删。","还可能来自底稿缺文、错序或重复识别。","包括字形表未覆盖的异体字、实字误读和底稿疑误。"
]
def first(folder):
    start=read(folder/"首次对照.json")
    for f in [folder/"直比清单.json",*(folder/"直比归档").glob("*.json")]:
        m=read(f)
        if m["pack"]!=start["pack"]:continue
        tag=m.pop("pack")
        assert tag==digest(json.dumps(m,ensure_ascii=False,sort_keys=True))
        m["pack"]=tag
        return m
    raise ValueError("缺少初次对照清单")


def likely_forms(a,b):
    return (norm(a)==norm(b) or b in variants().get(a,()) or a in variants().get(b,())
            or any(a in g and b in g for g in FORM_SETS))


def omissions(e):
    if e["kind"]!="词条":return set()
    gaps=set()
    ids=[]
    run=""
    for a,b,i,*_ in e["cells"][e["title_cells"]:]+[["","END",""]]:
        if not b:
            ids.append(i)
            run+=a
            continue
        if len(run)>=2 and run in clean(e["name"]):gaps.update(ids)
        ids=[]
        run=""
    return gaps


def classify(c,e,cell,missing):
    a,b=cell[:2]
    if b=="|":return 0
    if cell[3]=="竖划":return 1
    if e["name"].startswith("古今合璧事類備要") or e["text"].startswith("<子部"):return 2
    if a=="防":return 3
    if a and unicodedata.category(a)=="Co":return 4
    if a and b and likely_forms(a,b):return 5
    if not b:return 6 if c["id"] in missing else 7
    if not a:return 8
    return 9


def audit(v):
    k=key(v)
    folder=OUT/k
    m=first(folder)
    p=read(folder/"冻结识别.json")
    ref=m["reference"]
    es=m["entries"]
    assert digest(p["text"])==m["ocr_sha256"]==p["sha256"]
    assert ref=="".join(z[0] for e in es for z in e["cells"])
    assert p["text"]=="".join(z[1] for e in es for z in e["cells"])
    stages={s:Levenshtein.distance(ref,p[s]) for s in ("raw","combined","before","text")}
    previous=stages["before"]
    effects=[]
    for n,item in enumerate(p["changes"],1):
        result=apply(p["before"],p["changes"][:n])
        value=Levenshtein.distance(ref,result)
        effects.append([item["left"],item["before"],item["after"],item["right"],value-previous,item["reason"]])
        previous=value
    assert previous==stages["text"]
    missing=set().union(*(omissions(e) for e in es))
    cells={z[2]:z for e in es for z in e["cells"] if z[2]}
    rows=[]
    freq=Counter((c["old"],c["options"][0]) for c in m["cases"])
    for c in m["cases"]:
        i=c["id"]
        z=cells[i]
        a,b=z[:2]
        assert (a,b)==(c["old"],c["options"][0])
        e=es[c["entry"]]
        group=classify(c,e,z,missing)
        pos="题头" if i in e.get("title_ids",[]) else "释文" if e["kind"]=="词条" else e["kind"]
        ev=m["events"][z[5]] if z[5] is not None else {}
        event=ev.get("heading","")
        context=c["left"]+"【"+(a or "∅")+"】"+c["right"]
        other=c["ocr_left"]+"【"+(b or "∅")+"】"+c["ocr_right"]
        rows.append([i,GROUPS[group],c["category"],e["name"],pos,a,b,freq[a,b],context,other,
                     event,"是" if e.get("heading",{}).get("estimated") else "",c["page"],c["column"],c["full"]])
    assert len(rows)==m["score"]["edits"]==len(cells)
    count=Counter(r[1] for r in rows)
    bars=[r for r in rows if r[6]=="|"]
    equal=sum(r[5]=="丨" for r in bars)
    different=sum(r[10]!=clean(r[3]) for r in bars if r[4] in ("题头","释文"))
    unassigned=sum(r[4] not in ("题头","释文") for r in bars)
    affected=sum(t[1]=="|" for e in es if e["kind"]=="词条" and
        e["heading"]["title"]==clean(e["name"]) and
        "".join(t[0] for t in e["cells"] if t[1]=="|")==clean(e["name"]) for t in e["cells"])
    print(k,stages,[count[name] for name in GROUPS],equal,different,unassigned,affected,
          Counter(r[4] for r in rows),Counter(x[4] for x in effects))
    return k,m,stages,effects,rows,count,equal,different,unassigned,affected
NOTES={
 "bj-023":("先核对长段读序，再修正题头串用",
 "本卷 451 处差异在释文，只有 3 处直接落在题头。杜斿《瓊花記》与張昌言《瓊花賦》分别有 55、52 处，合计 107 处，均无残留竖划。长篇引文应逐段核对。P0 净减少 23 处差异，仍有 4 项改动扩大差异。",
 [
 (5,"底稿疑字","格物總論的「防白可愛」","影印中可见「潔白可愛」，识别稿也作「潔白」。本卷另有「防」对应「輕」「臺」等字的情况，只宜按位置改稿。"),
 (18,"还原串题","或云玉蘂被填成花門瓊花","原图大字「或云玉蘂」下有两组竖划。还原日志却沿用「花門瓊花」，把四个字全填错。应先识别新题头，再按顺序回填两组。"),
 (266,"题头失联","唐昌所植的两组竖划","原图题头清楚，正文作「乃丨丨公主丨丨者」。原栏识别已读出题头，通古折栏还读出了两组竖划。还原日志采用前一题「有以為」，留下四个空位。"),
 (345,"裁栏偏移","「猶未見此花」连续缺五字","原栏左侧小字只剩部分笔画，右侧混入邻栏。Paddle 两版和千问都在「其實諸公」后跳到下一题。应先用 PDF 重查两栏交界，五字仍需核对。"),
 (413,"读序疑点","雪英条的句子顺序","右侧小字起首能看见「松風正蕭索」，接着才是「花閑」和竖划。点校稿把「松風正蕭索」放在后面。先核对全段和版本，不能把连续差异都判成识字错误。")
 ]),
 "bj-068":("先查鸟名与代字，区分底稿误录和模型误读",
 "涉及点校稿「防」的 52 处里，26 处对应「鵁」或「鶄」。其他位置还对应「䰟」等字。另有 15 个词条的题头与稿本不同，题头错读有可能传到释文。P0 使一致性变差，主要原因可从「万」的原图看出。",
 [
 (105,"底稿疑字","南谷子規啼与南山子規啼","本处影印大字第二字清楚作「山」，与 OCR 相合。下方又有连续竖划，稿本的重复题头需要另核，不能把两处都算作模型认错「谷」。"),
 (155,"底稿疑字","附录中的「防防」","附题鸟名可见「鵁鶄」，对照稿作「防防」。原图同栏还有「鷸」等字，仍要逐字审阅，不能直接整栏采纳。"),
 (303,"实字误识","《鸂鶒賦》被读成《鴻鵠賦》","题头和下方「信莫麗乎」之后都能见到同一鸟名。两版 Paddle 原栏和千问均给出「鴻鵠」，通古折栏给出「鸂䳵」。此处多模型一致仍有误，应保留罕见字候选。"),
 (88,"竖划漏识","那堪枕上聽","影印右半栏「此恨」下可见五个连续竖划。页面将「那堪枕上聽一」排为六个漏位。应先核对五个重文位，再单独看余下一字。"),
 (19,"字形口径","P0 改动的五个「萬」","逐栏复看 A019、A022、A047、A055、A067，五处均印作「万」。P0 改为「万」后五处与点校稿「萬」不一致，但更贴近影印字形。若要求统一繁体，应把规范化另作一层。")
 ]),
 "hj-060":("先处理跨栏重文与分组竖划",
 "432 处未展开竖划占本卷差异的 30.9%。另有 127 个释文漏位组成至少两字的题头片段，值得先看原图。这一卷还出现 34 次「徳」与「德」的差异。P0 按整卷距离仅净减少 1 处，继续微调单个候选字的收益有限。",
 [
 (1245,"部分还原","號令氣色精明","影印是「李光弼一丨丨之丨丨丨丨」。题头六字已读对，日志却只把后四划放在同一组。应按词条合并组次，保留中间实字「之」，还原为「李光弼一號令之氣色精明」。"),
 (953,"跨栏漏识","鄣路願留的四个漏位","第 19 页第 7 栏底是「入朝民」，第 8 栏顶部有右二、左二共四个竖划。页面显示连续漏掉「鄣路願留」，实际需要识别跨栏后的重文。"),
 (93,"编码差异","夢升台鉉","原图「文帝」下和「昭達」后用竖划，点校稿也保留竖划。这里点校稿用 U+4E28，OCR 用 U+007C。本卷共有 12 处两边都留了竖划，符号一致和展开正确应分别评估。"),
 (57,"底稿疑字","「朝防」与「朝㑹」","影印中「與朝」之后形近「㑹」，宜核对点校稿的「防」。下文「盛徳居」另有竖划未展开，两个问题应分开处理。"),
 (1383,"卷界附文","卷末的书目分类","点校稿额外有「<子部類書類古今合璧事類備要>」共 15 个计分字符。末栏能看到卷题与下方叠印的分界。建议先确认书目标签是否属于正文，另核卷题残缺。")
 ])
}

STYLE="""body{margin:0;background:#f7f5ef;color:#302d25;font:16px/1.75 "Microsoft YaHei",sans-serif}
main{max-width:1100px;margin:auto;padding:36px 4vw 90px}nav{display:flex;gap:24px;flex-wrap:wrap}
h1,h2,h3{font-family:SimSun,serif;line-height:1.35}h1{font-size:31px}h2{font-size:25px}
a{color:#873b27;text-underline-offset:4px}section{margin:30px 0;border-top:2px solid #453f34}
small{color:#655e4f;font-size:14px}table{border-collapse:collapse;width:100%;font-size:15px;font-variant-numeric:tabular-nums}
td,th{padding:6px 10px;text-align:left;border-bottom:1px solid #dfdbce;vertical-align:top}
th{background:#e9e5d9;white-space:nowrap}td:first-child{white-space:nowrap}
details{padding:9px 0;border-bottom:1px solid #d7d1c3}summary{cursor:pointer;color:#754028}
article{padding:12px 22px;background:#fffefa;border-left:3px solid #396558;margin-top:20px}
article b{color:#245247}p{margin:9px 0}.wide{overflow:auto}figure{display:flex;gap:15px;align-items:flex-start;overflow:auto;margin:0}
figure img{width:129px;display:block}.scroll{max-height:470px;overflow:auto;background:#eeeade;padding:10px}
label{font-size:14px}select,input{margin:5px 9px 10px 0;padding:6px;font:inherit;max-width:100%}
.hitlist{max-height:520px;overflow:auto}.hitlist thead{position:sticky;top:0}.hitlist table{min-width:920px}.hitlist td{overflow-wrap:anywhere}
.hitlist td:nth-child(4),.hitlist td:nth-child(5){min-width:220px}.hitlist td:last-child{white-space:nowrap}
@media(max-width:630px){td,th{padding:5px}article{padding:9px}h1{font-size:25px}h2{font-size:22px}}"""


def table(labels,data):
    return ('<div class="wide"><table><thead><tr>'+''.join(f'<th>{h(x)}</th>' for x in labels)+
           '</tr></thead><tbody>'+''.join('<tr>'+''.join(f'<td>{h(str(c))}</td>' for c in row)+'</tr>' for row in data)+
           '</tbody></table></div>')


def example(k,rows,record):
    n,tag,title,why=record
    r=rows[n-1]
    assert r[0]==f"A{n:03d}"
    show=[r]
    if k=="bj-068" and n==19:show+=[rows[i-1] for i in (22,47,55,67)]
    if k=="hj-060" and n==953:show.insert(0,[19,7,"原图/p19-c07.png"])
    imgs=""
    for row in show:
        page,col,name=row[-3:]
        assert (OUT/k/name).exists()
        imgs+=f'<div><a href="{k}/{name}" target="_blank">第{page}页{col}栏<img loading="lazy" src="{k}/{name}" alt="第{page}页第{col}栏"></a></div>'
    return f"""<details><summary>{r[0]}　{tag}　·　{h(title)}</summary>
    <p>{h(why)}</p><small>点校稿　{h(r[8])}<br>识别稿　{h(r[9])}</small>
    <div class="scroll"><figure>{imgs}</figure></div></details>"""
def csvfile(path,labels,rows):
    with path.open("w",encoding="utf-8-sig",newline="") as file:
        writer=csv.writer(file)
        writer.writerow(labels)
        for row in rows:
            writer.writerow(["'"+x if isinstance(x,str) and x.startswith(("=","+","-","@")) else x for x in row])


def section(v):
    k,m,stages,fx,rows,count,equal,different,unassigned,affected=audit(v)
    topic,focus,examples=NOTES[k]
    folder=OUT/k
    score=m["score"]
    n=score["N"]
    edits=score["edits"]
    op=score["operations"]
    ref_fang=sum(r[5]=="防" for r in rows)
    titles=sum(r[4]=="题头" for r in rows)
    repeats=Counter((r[5],r[6]) for r in rows if r[5] and r[6] and r[6]!="|")
    pairs="、".join(f"{a}→{b}（{times} 次）" for (a,b),times in repeats.most_common(6))
    csvfile(folder/"初次差异归因.csv",["编号","初筛类别","原分类","条目","位置","点校","OCR","本卷同向差异次数",
             "点校上下文","OCR上下文","还原所用题头","题头按格式估位","页","右起栏","影印路径"],rows)
    csvfile(folder/"初次P0复盘.csv",["前文","原读","改后","后文","整卷距离增量","理由"],fx)
    labels=["PaddleOCR 1.8 原栏","九组读数融合","竖划还原后","P0 复核后"]
    stage_rows=[]
    prev=None
    for name,val in zip(labels,stages.values()):
        stage_rows.append([name,val,f"{100*(1-val/n):.2f}%","—" if prev is None else f"{val-prev:+}"])
        prev=val
    pos=sum(x[4]>0 for x in fx)
    neg=sum(x[4]<0 for x in fx)
    idrows=[]
    for r in rows:
        assert (folder/r[-1]).exists()
        line=[r[0],r[1],r[3],r[8],r[9]]
        idrows.append('<tr>'+''.join(f'<td>{h(x)}</td>' for x in line)+f'<td><a href="{k}/{r[-1]}" target="_blank">{r[12]} 页 {r[13]} 栏</a></td></tr>')
    opts=''.join(f'<option value="{g}">{g}（{count[g]}）</option>' for g in GROUPS)
    return f"""<section id="{k}">
    <h2>{v['title']}　·　第 {m['revision']} 版</h2>
    <nav><a href="{k}/逐条核验.html">进入本卷核验</a><a href="{k}/初次差异归因.csv">下载逐处清单</a><a href="{k}/初次P0复盘.csv">下载 P0 复盘</a><a href="#top">返回目录</a></nav>
    <article><b>{topic}</b>
    <p>本卷计分 {n:,} 字，差异 {edits:,} 处，一致率 {100-score['cer_percent']:.2f}%。其中异读 {op['S']:,} 处、漏位 {op['D']} 处、多位 {op['I']} 处。</p><p>{focus}</p></article>
    <h3>影印抽查</h3><small>展开可看原栏，图片可滚动。编号和上下文对应初次核验，∅ 表示这一侧为空。</small>
    {''.join(example(k,rows,x) for x in examples)}
    <h3>差异分布</h3>
    {table(["按下列顺序归入首个匹配类别","处数","占本卷差异","判断依据"],[[g,count[g],f"{count[g]/edits:.1%}",d] for g,d in zip(GROUPS,DESC)])}
    <p>交叉检查时，题头共有 {titles} 个差异字位，点校稿「防」共涉及 {ref_fang} 处，包含上表中已归入其他类别的位置。常见替换按点校稿到 OCR 的方向排列，包括 {h(pairs)}。</p>
    <p>未展开的 {count[GROUPS[0]]} 个竖划中，{different} 个在词条内且还原日志题头与点校题头不完全相同，另有 {unassigned} 个在词条外。差异也可能来自用字或切分，不能全部归为串题。</p>
    <p>若要求对照页中两边题头完全相同，且将同一词条内竖划对应的点校字依次拼接后恰好等于题头，可定位 {affected} 个竖划字位。这个条件只用于选取复核样例，没有向 OCR 回填点校稿。</p>
    <h3>分阶段复盘</h3>
    {table(["识别阶段","整卷编辑距离","整卷一致率","较前一步增减的差异"],stage_rows)}
    <p>按程序记录的顺序逐项应用 {len(fx)} 项 P0 改动，{neg} 项缩小距离，{pos} 项扩大距离，{len(fx)-neg-pos} 项持平。单项效果依赖应用顺序。</p>
    <small>此表统一按整卷最小编辑距离比较。核验页在词条内对齐，产生 {edits} 处差异，比表末行多 {edits-stages['text']} 处。距离接近不能证明每个字位都对齐。</small>
    <h3>逐处查看</h3>
    <label>初筛类别 <select><option value="">全部</option>{opts}</select></label>
    <label>检索 <input type="search" placeholder="编号、字词、上下文"></label> <output>{edits} 处</output>
    <div class="hitlist"><table><thead><tr><th>编号</th><th>初筛类别</th><th>条目</th><th>点校稿</th><th>识别稿</th><th>影印</th></tr></thead>
    <tbody>{''.join(idrows)}</tbody></table></div></section>"""


def main():
    vols=samples()
    nav=''.join(f'<a href="#{key(v)}">{v["title"]}</a>' for v in vols)
    html=f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>古今合璧事類備要 · 首次差异分析</title><style>{STYLE}</style><main id="top">
    <h1>古今合璧事類備要 · 首次差异分析</h1>
    <nav>{nav}<a href="跨卷对照.html">最新对照</a></nav>
    <p>三卷分别计算。以首次冻结识别和对应点校快照为准，后续改稿不会改动本报告。每卷抽看五组影印，专挑能说明问题的例子，不能由此推算整卷正确率。</p>
    <small>标点与空白忽略。异读、漏位、多位以点校稿为参照，逐次统计。初筛标签帮助安排核验顺序，尚未据此修改分数。浏览本报告不会写入人工判读。</small>
    {''.join(section(v) for v in vols)}</main>"""
    html+="""<script>
    for(const section of document.querySelectorAll("section")){
      const box=section.querySelector("input"),select=section.querySelector("select"),list=section.querySelector(".hitlist");
      const rows=Array.from(list.querySelectorAll("tbody tr"));
      select.onchange=box.oninput=()=>{
        const query=box.value.trim().toLowerCase();
        let n=0;
        for(const row of rows){
          row.hidden=!!((select.value&&row.cells[1].textContent!==select.value)||(query&&!row.textContent.toLowerCase().includes(query)));
          if(!row.hidden)n++;
        }
        section.querySelector("output").textContent=n+" 处";
        list.scrollTop=0;
      };
    }
    </script></html>"""
    (OUT/"首次差异分析.html").write_text(html,encoding="utf8")


if __name__=="__main__":
    main()
