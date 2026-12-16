"""按人工判读复评两个识别器。输出带原图链接的本地报告与可核查的逐字结果。"""
from collections import Counter
from html import escape
import json
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor

from 按核验复评 import apply_review
from 差异核验 import DEST, digest, witnesses, write
from 字位判定 import evaluate, repeat_sites
from 新版互校 import OUT, VIEWS, POST, views
from 占位符验收 import measure
from 评测 import clean
from 同字误差 import OUT as SNAPSHOTS
from hashlib import sha256


def benchmark():
    meta = json.loads((DEST/"核验清单.json").read_bytes())
    declared = meta.pop("pack")
    assert declared == digest(json.dumps(meta,ensure_ascii=False,sort_keys=True))
    decisions = json.loads((DEST/"续集第三十三卷_人工核验结果.json").read_text(encoding="utf-8-sig"))
    assert (declared,meta["unit"],meta["revision"])==(decisions["pack"],decisions["unit"],decisions["revision"])
    ref,mask,changes = apply_review(meta,decisions["decisions"])
    approved = sum(item["mode"]!="defer" for item in decisions["decisions"].values())
    return meta,ref,mask,changes,approved


def score_one(task):
    name,pages,ref,mask = task
    result = evaluate(pages,ref,mask)
    write(OUT/"逐字"/f"{name}.json",result)
    return name,result


def table(scores,names):
    rows=[]
    for name in names:
        a=scores[name]
        rows.append(f'<tr><td><a href="逐字/{name}.json">{name}</a></td>'
                    f'<td>{a["edits"]}</td><td>{100-a["cer_percent"]:.2f}%</td>'
                    f'<td>{a["types"]}</td><td>{a["type_percent"]:.2f}%</td></tr>')
    return ('<div><table><tr><th>方法与逐字明细</th><th>差异字次</th><th>逐字准确率</th>'
            '<th>差异字种</th><th>去重错误率</th></tr>'+"".join(rows)+"</table></div>")


def details(score):
    rows=[]
    for char,items in score["groups"].items():
        pairs=Counter((item["ref"] or "∅")+" → "+(item["out"] or "∅") for item in items)
        patterns="、".join(f"{p} × {n}" for p,n in pairs.items())
        contexts="<br>".join(f'{i["ref_pos"]}　{escape(i["context"])}　{escape(i["out"] or "∅")}　{i["category"]}' for i in items)
        rows.append(f'<tr><td>{escape(char)}</td><td>{len(items)}</td><td>{escape(patterns)}</td><td>{contexts}</td></tr>')
    return ('<div><table><tr><th>字</th><th>次数</th><th>基准 → 读数</th><th>字位、前后文、读数与类别</th></tr>'
            +"".join(rows)+"</table></div>")


def main():
    meta,ref,mask,changes,count=benchmark()
    revision=meta["revision"]
    raw=(SNAPSHOTS/f"第{revision}版点校稿.txt").read_bytes()
    assert sha256(raw).hexdigest()==meta["raw_sha256"]
    raw_ref=clean(raw.decode("utf-8"))
    assert len(raw_ref)==len(meta["reference"])
    assert len(repeat_sites(ref))==2
    (OUT/"逐字").mkdir(exist_ok=True)
    frozen=witnesses()
    assert [digest("".join(s)) for s in frozen]==meta["outputs"]
    tasks=[("旧自动稿",frozen[0],ref,mask),("旧留页校准稿",frozen[1],ref,mask)]
    base,h18=views("1.8")
    prev,h16=views("1.6")
    assert h18==h16
    names=[]
    for mode in (*VIEWS,*POST):
        for version in ("1.6","1.8"):
            name=version+" "+mode
            lines=json.loads((OUT/f"模型{version}/{mode}.json").read_bytes())["pages"]
            if mode in VIEWS:
                assert lines==(base if version=="1.8" else prev)[mode]
            tasks.append((name,lines,ref,mask))
            names.append(name)
    originals=[]
    for name,pages,_,_ in tasks.copy():
        if name in ("旧自动稿","1.8 原始分栏","1.8 版面择字","1.8 校对旧稿","1.8 校对旧稿保留卷首"):
            originals.append(f"工作台原文 · {name}")
            tasks.append((originals[-1],pages,raw_ref,set(meta["mask"])))
    with ProcessPoolExecutor(max_workers=4) as pool:
        scores=dict(pool.map(score_one,tasks))
    old=measure(frozen[0],ref,mask)
    new=scores["旧自动稿"]
    n=new["N"]
    best=min((name for name in names if name.startswith("1.8")),key=lambda k:(scores[k]["types"],scores[k]["edits"]))
    result=scores[best]
    short={name:{k:v for k,v in record.items() if k not in ("ignored","groups")} for name,record in scores.items()}
    write(OUT/"对比结果.json",dict(revision=revision,raw_sha256=meta["raw_sha256"],accepted=meta["accepted"],
          reference_sha256=digest(ref),approved=count,changes=changes,
          paired_images=len(h18),transformers=sorted({x[1] for x in h18.values()}),scores=short))
    for name in [best,"1.8 原始分栏"]:
        lines=next(t[1] for t in tasks if t[0]==name)
        (OUT/f"{name}.txt").write_text("\n\n".join(f"〔影印第{p}页〕\n{s}" for p,s in enumerate(lines,1)),encoding="utf-8")
    examples=[
        ("D004","第 1 页第 4 栏","遲二 → 遲遲","二是重文号，前一个遲识别正确，两字均计对。"),
        ("D095","第 4 页第 3 栏","楊敞二 → 楊敞敞","第二个敞用重文号刻写。漏掉符号且未展开，仍计一次漏字。"),
        ("D079","第 3 页第 12 栏","非特三人","这里表示人数。旧自动稿作二，计错。1.8 原栏作三，计对。"),
        ("D013","第 1 页第 9 栏","後進＋竖划","题头只需识别一遍。点校稿把正文的两道竖划还原为後進。"),
        ("D132","第 5 页第 5 栏","掇蜂＋竖划","保留题头，竖划对应字位免计。")]
    cards=[]
    for case,where,reading,comment in examples:
        item=next(c for c in meta["cases"] if c["id"]==case)
        cards.append(f'<figure><a href="../人工核验/{item["full"]}"><img alt="{where}" src="../人工核验/{item["crop"]}"></a>'
                     f'<figcaption>{case} · {where}<h3>{reading}</h3>{comment}</figcaption></figure>')
    cats="、".join(f"{k} {v} 次" for k,v in result["categories"].items())
    notes="、".join(f'第 {a["page"]} 页第 {a["column"]} 栏「{a["old"]}」改「{a["new"]}」' for a in meta["accepted"])
    edits="、".join(f'{a["id"]}「{escape(a["old"] or "∅")}」改「{escape(a["new"] or "∅")}」' for a in changes)
    html=f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>续集第三十三卷 · PaddleOCR-VL 复测</title>
<style>body{{max-width:1060px;margin:32px auto;padding:0 18px 55px;color:#282821;background:#faf9f5;font:16px/1.8 system-ui,"Microsoft YaHei",sans-serif}}
h1,h2,h3{{line-height:1.4;font-family:SimSun,serif}}h2{{margin-top:30px;border-top:1px solid #b4b1a5;padding-top:16px}}a{{color:#71402a}}
section{{display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:15px}}figure{{margin:0}}figure a{{height:260px;display:flex;align-items:center;justify-content:center;background:#ece9df}}
img{{max-height:250px;max-width:100%}}figcaption{{font-size:14px;margin-top:8px}}h3{{margin:6px 0;font-size:18px}}div{{overflow-x:auto}}table{{width:100%;border-collapse:collapse;white-space:nowrap}}td,th{{padding:6px 9px;border-bottom:1px solid #dfdbd0;text-align:right;font-variant-numeric:tabular-nums}}td:first-child,th:first-child,td:nth-child(4):last-child{{text-align:left}}tr:hover{{background:#f0ede5}}summary{{cursor:pointer}}</style>
<h1>续集第三十三卷 · 工作台第 {revision} 版复测</h1>
<p>本轮 1.8 按差异字种最少选出「{best}」。全卷 {result["edits"]} 处差异，逐字准确率 {100-result["cer_percent"]:.2f}%，
合并同字后 {result["types"]} 种，去重错误率 {result["type_percent"]:.2f}%。目标上限为 {n//100} 种。</p>
<p>以<a href="../../第{revision}版点校稿.txt">工作台第 {revision} 版</a>为底稿。复评副本应用 {len(meta["accepted"])} 处已确认的影印勘误（{notes or "无"}），再应用已导出的 {count} 条判读，其中 {len(changes)} 组更改基准。
去标点和空白后 {len(ref)} 字，扣除 {len(mask)} 个竖划对应字位，计 {n} 字。其余差异待核，当前数值表示与现行基准的差距。<a href="../人工核验/逐条核验.html">回到原核验表</a></p>
<details><summary>查看人工判读对正文的修改</summary><p>{edits or "无"}</p></details>
<h2>直接对照工作台第 {revision} 版原文</h2>
<p>保留工作台的卷首及正文，按原文 {len(raw_ref)-len(meta["mask"])} 个有效字位评分。下表与勘误复评使用同一批 OCR 读数和相同的重文规则。</p>
{table(scores,originals)}
<h2>怎样划分差异</h2>
<p><b>免计或计对</b>　忽略标点、空白和已定位的竖划占位。影印明确为重文号，且前一个实字读对时，二、〻、々与展开文字等价，展开位仍在分母内。原始识别文件保留刻本读法。</p>
<p><b>计错</b>　误认实字、漏字、多字、重复抄入和读序错误按最少编辑次数统计。数词二和实际刻出的两个相同字照常核对。只有题头及相同的竖划还原词并列，且 OCR 完整保留一份时，才把重叠的漏位归给竖划。</p>
<p><b>待核</b>　「決／决」「説／說」等字形单列，暂计差异。「于／於」「已／巳」「母／毋」须看原字和语境。影印与点校异文按已确认字位修订，保留未决项。卷名、署名和栏目体例差别也纳入基准比对。</p>
<section>{''.join(cards)}</section>
<h2>应用勘误与判读后的模型对比</h2><p>RTX 4070 Ti 运行 Transformers {next(iter(h18.values()))[1]}，两个模型逐项核对 {len(h18)} 张输入图的像素哈希。
版面块沿用 1.6 检出的 {len(h18)-124} 个框，原始分栏和折栏各 62 张。全卷 5 页均参加，未测试新版整页检测器的效果。</p>
{table(scores,names)}
<p>三视图合并版面块、原栏与折栏，以其他卷字频择字。三模型另用通古折栏和千问原栏。体例版套用同书其他卷的卷题与署名格式。
版面择字和原栏择字互相参照，保留各自的读序。校对旧稿以旧版自动稿为底本，引入相应模型的版面块读数。这三项均另做字形选择和体例整理。「保留卷首」使用套用体例前的 OCR 卷首，不补入作者署名，卷尾沿用原格式。下表为先前固定稿，留页校准用同卷另外四页学习。人工判读曾参考旧稿，本卷复测分数含基准修订的影响。</p>
<h2>旧稿如何受评分规则影响</h2><p>固定同一份人工修订基准，旧自动稿在旧规则下有 {old["edits"]} 字次、{old["types"]} 字种。
新规则免去重文号 {new["exclusions"].get("重文号等价",0)} 字次、题头与竖划重合 {new["exclusions"].get("题头与竖划展开词重合",0)} 字次。</p>
{table(scores,["旧自动稿","旧留页校准稿"])}
<p>逐字准确率为 1 减去差异字次除以 {n}。替换和漏字按基准字合并，多字按多出的字归类，去重错误率为差异字种数除以 {n}。∅ 表示该侧无字。</p>
<h2>{best} · 逐字复核</h2><p>{cats}。明细按出现次数排序，字位从修订后去标点正文首字起算。</p>
{details(result)}</html>"""
    (OUT/"识别与计分报告.html").write_text(html,encoding="utf-8")
    print([(k,v["edits"],v["types"]) for k,v in short.items()])


if __name__=="__main__":
    main()
