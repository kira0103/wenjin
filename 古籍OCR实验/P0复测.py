"""在独立步骤中加载已保存的人工判读。只评测，不向候选选择传入点校稿。"""
from collections import Counter
import csv
from html import escape
import json
from 多视图优化 import ROOT, LAB, OUT, digest, read, apply
from 评测 import clean, alignment
from 导出对照 import export_current
from 词条对齐 import segments

DEST=LAB/"人工核验"
SNAP=DEST/"第107版标注分析/续集第三十三卷_第107版_直比判读.json"


def load_benchmark():
    d=read(SNAP)
    paths=[DEST/"直比清单.json",*sorted((DEST/"直比归档").glob("第107版-*.json"))]
    m=next((v for v in map(read,paths) if v["pack"]==d["pack"]),None)
    if not m or m["unit"]!=d["unit"] or m["revision"]!=d["revision"] or d["revision"]!=107:
        raise ValueError("判读与直比清单版本不一致")
    full={k:v for k,v in m.items() if k!="pack"}
    assert digest(json.dumps(full,ensure_ascii=False,sort_keys=True))==d["pack"]
    ref=clean((ROOT/"结果/第107版点校稿.txt").read_text(encoding="utf8"))
    assert ref==m["reference"] and len(ref)==2368
    assert set(d["decisions"])=={c["id"] for c in m["cases"]}
    assert Counter(r["mode"] for r in d["decisions"].values())=={"keep":60,"defer":14}
    return m,d


def diff(ref,text):
    return [(i,ref[i] if op!="I" else "",text[j] if op!="D" else "")
            for op,i,j in alignment(ref,text) if op!="="]


def refresh(m,d):
    """仅在旧差异已与原稿逐字一致时注销该项。原判读快照保持不变。"""
    raw,source=export_current()
    ref=clean(raw)
    old=m["reference"]
    positions={c["start"]:c for c in m["cases"] if c["old"]}
    revisions={}
    if source["unit_id"]!=m["unit"] or len(ref)!=len(old):
        raise ValueError("正文卷次或字数改变，请重新对齐后再沿用人工判读。")
    for i,(a,b) in enumerate(zip(old,ref)):
        if a==b:
            continue
        c=positions.get(i)
        if not c or c["options"][0]!=b or d["decisions"][c["id"]]["mode"]!="keep":
            raise ValueError(f"第 {i+1} 字的变化需重新核验，未沿用旧判读。")
        revisions[c["id"]]=dict(position=i+1,old=a,new=b)
    parts=segments(raw)
    if [len(e["text"]) for e in parts]!=[len(e["text"]) for e in m["entries"]]:
        raise ValueError("词条边界已变化，需重新对齐。")
    for entry,part in zip(m["entries"],parts):
        entry.update(name=part["name"],text=part["text"])
        for cell in entry["cells"]:
            if cell[2] in revisions:
                cell[0]=revisions[cell[2]]["new"]
    for c in m["cases"]:
        c["left"]=ref[c["start"]-len(c["left"]):c["start"]]
        c["right"]=ref[c["end"]:c["end"]+len(c["right"])]
        if c["id"] in revisions:
            c["old"]=revisions[c["id"]]["new"]
    m.update(reference=ref,revision=source["revision"],revisions=revisions,raw_sha256=source["sha256"])


def compare(m,d,products):
    ref=m["reference"]
    cases=[c for c in m["cases"] if c["id"] not in m.get("revisions",{})]
    labels=d["decisions"]
    uncertain={c["start"] for c in cases if labels[c["id"]]["mode"]=="defer"}
    assert len(uncertain)==14 and all(c["old"] for c in cases if labels[c["id"]]["mode"]=="defer")
    old=[(c["start"],c["old"],c["options"][0]) for c in cases]
    assert digest(products["原稿"])==m["restored_sha256"] and diff(ref,products["原稿"])==old
    results={}
    for name,text in products.items():
        edits=old if name=="原稿" else diff(ref,text)
        left=Counter(edits)
        matched={}
        for key,c in zip(old,cases):
            if left[key]:
                left[key]-=1
                matched[c["id"]]=key
        novel=list(left.elements())
        if any(a and i in uncertain for i,a,b in novel):
            raise ValueError("存疑位置读数变动，须重核后才能沿用旧判读")
        remaining=[v for k,v in matched.items() if labels[k]["mode"]=="keep"]
        unsure=[k for k in matched if labels[k]["mode"]=="defer"]
        confirmed=remaining+novel
        n=len(ref)-len(uncertain)
        err=len(confirmed)
        kinds=Counter(a or b for _,a,b in confirmed)
        # 逐字回放原清单，验证修正前后无额外删除、移位或未登记的异读。
        if not novel:
            replay="".join(c[1] if c[2] in matched else c[0] for e in m["entries"] for c in e["cells"])
            assert replay==text
        results[name]=dict(total=len(edits),strict=1-len(edits)/len(ref),valid=n,
                           errors=err,types=len(kinds),accuracy=1-err/n,type_rate=len(kinds)/len(ref),
                           repaired=len(cases)-len(uncertain)-len(remaining),unexpected=novel,deferred=unsure,remaining=list(matched),
                           ops=dict(Counter("漏字" if not b else "多字" if not a else "替换" for _,a,b in confirmed)))
    return results


def render(m,d,results,audit):
    final=results["合并优化"]
    before=results["原稿"]
    revisions=m.get("revisions",{})
    changes=Counter((x["old"],x["new"]) for x in revisions.values())
    note="，".join(f"「{a}」改为「{b}」{n} 处" for (a,b),n in changes.items())
    update=(f'<p>相比<a href="人工判读复测_第107版.html">第 107 版</a>，{note}。这些位置与原有识别结果一致，单列为点校修订，不计入算法修正数。</p>' if note else "")
    stages=[]
    for name,t in results.items():
        stages.append(f'<tr><th>{name}</th><td>{t["total"]}</td><td>{t["strict"]:.2%}</td><td>{t["errors"]}</td>'
                      f'<td>{t["accuracy"]:.2%}</td><td>{t["types"]}</td><td>{t["type_rate"]:.2%}</td>'
                      f'<td>{len(t["unexpected"])}</td></tr>')
    rows=[]
    table=[]
    # 在比较清单已复验可完全回放的条件下，未再出现的差异可逐字标为修正。
    if final["unexpected"] or len(final["deferred"])!=14:
        raise ValueError("新增差异或暂存疑变化见评测数据，旧清单不足以展示本次结果")
    for c in m["cases"]:
        cid=c["id"]
        entry=m["entries"][c["entry"]]["name"]
        mode=d["decisions"][cid]["mode"]
        state="暂存疑" if mode=="defer" else "仍有误" if cid in final["remaining"] else "已修正"
        group="未改动" if state!="已修正" else "去重" if cid not in results["仅去重"]["remaining"] else "候选选择"
        expect=c["old"] or "∅"
        prior=c["options"][0] or "∅"
        new=expect if state=="已修正" else prior
        if cid in revisions:
            state="点校修订"
            group=revisions[cid]["old"]+" → "+expect
        p=f'{c["page"]} · {c["column"]}'
        context=c["left"][-6:]+"【"+expect+"】"+c["right"][:6]
        scan="../人工核验/"+c["full"]
        assert (OUT/scan).is_file()
        rows.append([cid,entry,state,group,expect,prior,new,context,p,scan])
        fields="".join(f"<td>{escape(v)}</td>" for v in rows[-1][:-2])
        table.append(f'<tr data-s="{state}">{fields}<td><a target="_blank" href="{escape(scan)}">{p}</a></td></tr>')
    with (OUT/"人工判读对照.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f)
        w.writerow(["原编号","词条","对照结果","处理","点校稿","优化前","优化后","上下文","页 · 右起栏","影印"])
        w.writerows(rows)
    filters="".join(f'<button data-pick="{k}">{k} {n}</button>' for k,n in
                    [("全部",len(rows)),*((key,sum(r[2]==key for r in rows)) for key in ("仍有误","暂存疑","已修正","点校修订"))])
    html=f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>卷三十三 · P0 人工判读复测</title>
<style>
*{{box-sizing:border-box}}body{{margin:auto;padding:26px 4vw 50px;max-width:1240px;background:#faf9f4;color:#302d25;font:15px/1.65 system-ui,sans-serif}}
h1,h2{{font-family:SimSun,serif;margin:12px 0}}h1{{font-size:29px}}h2{{font-size:21px}}a{{color:#864223;text-underline-offset:4px}}
header{{border-bottom:2px solid #544637;padding-bottom:10px}}header span,small{{color:#786851}}p{{margin:8px 0 16px}}strong{{color:#145547}}
div{{overflow:auto;max-height:66vh}}table{{width:100%;border-collapse:collapse;background:#fffefa;white-space:nowrap;font-variant-numeric:tabular-nums}}
td,th{{padding:7px 12px;text-align:left;border-bottom:1px solid #e5e0d4}}thead th{{position:sticky;top:0;background:#eae6d9}}
button{{color:inherit;background:#fffefa;border:1px solid #bcb5a6;padding:6px 14px;font:inherit;margin:0 6px 9px 0;cursor:pointer;border-radius:4px}}
button.on{{color:white;background:#244e43}}[data-s="仍有误"] td:nth-child(3){{color:#963b23}}[data-s="已修正"] td:nth-child(3){{color:#236552}}
#cases td:nth-child(n+5):nth-child(-n+8){{font:19px SimSun,serif}}tbody tr:hover{{background:#f7efdc}}
</style>
<header><span>《古今合璧事類備要》 · 续集第三十三卷　/　工作台第 {m["revision"]} 版</span>
<h1>P0 优化与人工判读复测</h1>
<strong>已判定字位准确率从 {before['accuracy']:.2%} 提高到 {final['accuracy']:.2%}</strong>　
修正 {final['repaired']} 处，剩余 {final['errors']} 处，另有 {len(final['deferred'])} 处暂存疑。</header>
{update}<h2>分项对照</h2>
<div><table><thead><tr><th>处理</th><th>全卷差异</th><th>全卷一致率</th><th>确认错误</th><th>排除存疑后准确率</th><th>错误字种</th><th>去重错误率</th><th>新增差异</th></tr></thead>
<tbody>{''.join(stages)}</tbody></table></div>
<p>按 2,368 个去标点字位逐字对齐，替换、漏字和多字各计一次。14 个暂存疑字位单列，已判定分母为 2,354。去重错误率沿用全卷分母，多字按 OCR 字归类。若排除存疑，去重错误率为 {final['types']/final['valid']:.2%}。</p>
<p>原稿是 1.8 的重文还原稿。沿用本地识别结果，复核两版 Paddle、通古和千问的候选及读序。去重和候选选择分别从同一原稿开始。优化程序不读取本卷点校稿或判读文件。开发时参考了本卷的误差分析，结果仅代表本卷回测。</p>
<p>排除存疑后，确认错误率为 {1-final['accuracy']:.2%}，已低于 1%。若计入全部存疑，全卷差异率为 {1-final['strict']:.2%}。全卷最多允许 23 处差异，还需消除 {max(0,final['total']-23)} 处。未逐字核验双方一致处。原核验页及判读均未修改。</p>
<h2>哪些改动起了作用</h2>
<p>候选选择修正了 {results['仅候选']['repaired']} 处，包括「拾瀋」漏掉的「注」和跨栏题头「三告投杼」的「三」。还原重文时同步核对题头字形。去重去掉了「宿諾」多出的「子」、「迃回」多出的「一卷十」和「周茂叔通書」重复的「明當千里公篇」。</p>
<p>两项合用后，确认错误中剩余 {final["ops"].get("替换",0)} 处替换、{final["ops"].get("漏字",0)} 处漏字、{final["ops"].get("多字",0)} 处多字。下表只展示这次复测，原编号与原判读文件保持一致。</p>
<h2>原清单逐条回查</h2>
<p>沿用原有编号。点击页栏数字查看影印。∅ 表示空位。</p>
{filters}
<div><table id="cases"><thead><tr><th>编号</th><th>词条</th><th>判读对照</th><th>处理</th><th>点校稿</th><th>优化前</th><th>优化后</th><th>点校稿上下文</th><th>页 · 右起栏</th></tr></thead><tbody>{''.join(table)}</tbody></table></div>
<p><a href="合并优化.txt">优化稿</a>　<a href="人工判读对照.csv">对照表</a>　<a href="改动依据.json">查看 {len(audit['changes'])} 项改动依据</a></p>
<script>
const buttons=document.querySelectorAll('button');
for(const b of buttons)b.onclick=()=>{{
 for(const x of buttons)x.classList.toggle('on',b===x);
 for(const row of document.querySelectorAll('[data-s]'))row.hidden=b.dataset.pick!=='全部'&&b.dataset.pick!==row.dataset.s;
}};
buttons[1].click();
</script></html>"""
    target=OUT/"人工判读复测.html"
    from 卷导航 import attach
    html=attach(html,target)
    target.write_text(html,encoding="utf8")
    return target


def main():
    m,d=load_benchmark()
    refresh(m,d)
    audit=read(OUT/"改动依据.json")
    products={n:(OUT/f"{n}.txt").read_text(encoding="utf8") for n in ("原稿","仅去重","仅候选","合并优化")}
    assert all(audit["hashes"][n]==digest(s) for n,s in products.items())
    assert apply(products["原稿"],audit["changes"])==products["合并优化"]
    results=compare(m,d,products)
    (OUT/"评测数据.json").write_text(json.dumps(dict(pack=m["pack"],revision=m["revision"],reference_sha256=m["raw_sha256"],
                    revisions=m["revisions"],snapshot=digest(json.dumps(d,sort_keys=True)),
                    results=results),ensure_ascii=False,indent=2),encoding="utf8")
    for name,t in results.items():
        print(name,t["total"],t["errors"],t["types"],t["ops"],"新增",len(t["unexpected"]))
    return render(m,d,results,audit)


if __name__=="__main__":
    import sys
    target=main()
    if "--open" in sys.argv:
        import webbrowser
        webbrowser.open(target.as_uri())
