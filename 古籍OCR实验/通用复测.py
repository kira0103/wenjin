"""同一份点校快照下按字位和插入边界比较，两份 OCR 均不参与对方的生成。"""
from collections import defaultdict
from html import escape as esc
from 跨卷分栏 import OUT,key,save
from 跨卷初析 import STYLE,csvfile
from 卷导航 import link

TARGET=OUT/"通用P0复测.html"


def diff(old,new):
    assert old["unit"]==new["unit"] and old["raw_sha256"]==new["raw_sha256"]
    assert old["reference"]==new["reference"]
    def group(m):
        sites=defaultdict(list)
        for c in m["cases"]:sites[c["start"],c["old"]].append(c)
        return sites
    a,b=group(old),group(new)
    result={"消失":[],"新增":[],"仍不同":[]}
    for loc in sorted(a.keys()|b.keys()):
        # 连续多字在同一个字间空隙。先抵消不变读数，再对剩余数量配对。
        left=[]
        right=list(b[loc])
        for x in a[loc]:
            y=next((r for r in right if r["options"]==x["options"]),None)
            if y is None:left.append(x)
            else:
                result["仍不同"].append([x,y])
                right.remove(y)
        names=min(len(left),len(right))
        result["仍不同"].extend([x,y] for x,y in zip(left,right))
        result["消失"].extend(left[names:])
        result["新增"].extend(right[names:])
    for m,label in ((old,"消失"),(new,"新增")):
        assert len(result[label])+len(result["仍不同"])==m["score"]["edits"]
    return result


def score(m):
    return f'{100-m["score"]["cer_percent"]:.2f}%'


def listing(k,m,items,tag):
    folder=OUT/k/("通用P0" if tag=="新增" else "")
    page=folder/"逐条核验.html"
    body=[]
    for c in items:
        url=link(page,TARGET)+"#case="+c["id"]+"&amp;pack="+m["pack"][:16]
        start=c["start"]+1
        place=f'{c["page"]} 页 {c["column"]} 栏'
        a=esc(c["old"] or "∅")
        b=esc(c["options"][0] or "∅")
        row=f'<td><a href="{url}">{c["id"]}</a></td><td>{start}</td><td>{esc(m["entries"][c["entry"]]["name"])}</td>'
        row+=f'<td>{esc(c["left"])}【{a}】{esc(c["right"])}</td><td>{esc(c["ocr_left"])}【{b}】{esc(c["ocr_right"])}</td>'
        row+=f'<td><a target="_blank" href="{link(folder/c["full"],TARGET)}">{place}</a></td>'
        body.append("<tr>"+row+"</tr>")
    label="修复后" if tag=="新增" else "修复前"
    return f"""<details {"open" if tag=="新增" else ""}><summary>{tag} {len(items)} 处 · 查看{label}读数</summary>
    <div class="hitlist"><table><thead><tr><th>核验</th><th>字位</th><th>条目</th><th>点校稿</th><th>{label} OCR</th><th>影印</th></tr></thead><tbody>{''.join(body)}</tbody></table></div></details>"""


def report(comparisons):
    html=f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>通用 P0 · 逐卷复测</title><style>{STYLE}</style><main>
    <h1>通用 P0 · 逐卷复测</h1><nav><a href="跨卷对照.html">返回选卷</a></nav>
    <p>逐卷用相同工作台快照比较原流程和修复稿。原流程已经做过多模型融合与第一轮 P0 复核。新增流程重新定位版框、识别大字题头，并结合影印与多份读数还原跨栏和分组竖划。</p>
    <p>差异消失表示与点校稿相符，新增表示原先该字位或空隙没有这项差异。点校稿仍可能有误。未自动豁免字形、竖划或污损。两页分别保存判读，原判读可在首轮页查看。</p>
    <div class="wide"><table><tr><th>卷名</th><th>计分字数</th><th>原一致率</th><th>新一致率</th><th>原差异</th><th>消失</th><th>新增</th><th>新差异</th><th>未展开竖划</th></tr>"""
    sections=[]
    for v,old,new,delta in comparisons:
        k=key(v)
        folder=OUT/k/"通用P0"
        gone,added=delta["消失"],delta["新增"]
        bars=lambda m:sum(c[1]=="|" for e in m["entries"] for c in e["cells"])
        html+=f"""<tr><td><a href="#{k}">{esc(v['title'])}</a></td><td>{old['score']['N']}</td><td>{score(old)}</td><td><b>{score(new)}</b></td>
        <td>{old['score']['edits']}</td><td>{len(gone)}</td><td>{len(added)}</td><td>{new['score']['edits']}</td><td>{bars(old)} → {bars(new)}</td></tr>"""
        details=f"""<section id="{k}"><h2>{esc(v['title'])} · 第 {old['revision']} 版</h2>
        <nav><a href="{k}/通用P0/逐条核验.html">核验通用 P0 稿</a><a href="{k}/逐条核验.html">首轮及原判读</a>
        <a href="{k}/通用P0/差异变化.csv">下载差异变化</a></nav>
        <p>差异净减少 {len(gone)-len(added)} 处。另有 {len(delta["仍不同"])} 处在两次对照中均与点校稿不同。点编号可定位原图和上下文。</p>"""
        sections.append(details+listing(k,new,added,"新增")+listing(k,old,gone,"消失")+"</section>")
        save(folder/"复测.json",dict(title=v["title"],revision=old["revision"],raw_sha256=old["raw_sha256"],
          old=old["score"],new=new["score"],before=old["pack"],after=new["pack"],
          gone=[c["id"] for c in gone],added=[c["id"] for c in added],remaining=len(delta["仍不同"])))
        csvfile(folder/"差异变化.csv",["变化","点校字位","点校稿","原OCR","新OCR","首轮编号","新编号","左文","右文"],
          [[tag,c["start"]+1,c["old"],a["options"][0] if a else c["old"],b["options"][0] if b else c["old"],
            a["id"] if a else "",b["id"] if b else "",c["left"],c["right"]]
            for tag,pairs in (("消失",[(x,None) for x in gone]),("新增",[(None,x) for x in added]),("仍不同",delta["仍不同"]))
            for a,b in pairs for c in [a or b]])
        print(k,"消失",len(gone),"新增",len(added),"未展开",bars(old),bars(new))
    html+='</table></div>'+''.join(sections)+'</main></html>'
    tmp=TARGET.with_suffix(".tmp")
    tmp.write_text(html,encoding="utf8")
    tmp.replace(TARGET)
