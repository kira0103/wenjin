"""同卷 P1 的分轮评估。所有稿件冻结后才对照同一份工作台快照。"""
from html import escape as h
from copy import deepcopy
from 跨卷分栏 import OUT,key,save
from 跨卷合并 import digest
from 跨卷初析 import STYLE,csvfile
from 通用复测 import score
from 同卷复核 import rebuild


def check(v,product,base,pair):
    from 跨卷核验 import compare
    if product["stage"]!="通用P1" or product["source"]!=base["sha256"] or base["inputs"]!=product["inputs"]:
        raise ValueError("P0 读数已变，请运行跨卷 OCR 更新 P1")
    edits={x["start"]:deepcopy(x) for x in product['updates']}
    full=rebuild(base,edits)
    for k in ("text","combined","events","headings","columns","sha256","updates"):
        if full[k]!=product[k]:raise ValueError("P1 无法由 P0 复现 "+k)
    middle=rebuild(base,{a:r for a,r in edits.items() if "crops" in r})
    assert middle["text"]==product["intermediate"] and digest(base['text'])==product["source"]
    return compare(v,middle,folder=OUT/key(v)/'通用P0',source_pair=pair)[0]


def report(results):
    from 同卷初判 import estimate
    projections=[]
    html=[f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>通用 P1 · 逐卷复测</title><style>{STYLE}
    .wide{{overflow:auto}}.wide td{{white-space:nowrap}}td{{overflow-wrap:anywhere}}.edits td:nth-child(3){{min-width:190px}}.edits td:last-child{{min-width:175px}}
    </style><main><nav><a href="跨卷对照.html">返回选卷</a><a href="通用P0复测.html">上轮复测</a></nav>
    <h1>同卷字形互证与重文校验</h1><p>每行使用同一份点校稿独立评分。先读本卷框题、大字和正文，核对多份识别结果。再用竖笔长度、跨栏分行和前后实字校验重文。两步均在读取点校稿前完成。</p>
    <div class="wide"><table><tr><th>卷次</th><th>点校稿</th><th>字数</th><th>P0 差异</th><th>同卷互证后</th><th>重文校验后</th><th>P0 一致率</th><th>P1 一致率</th><th>消失 / 新增</th><th>剩余竖划</th></tr>"""]
    sections=[]
    for v,a,mid,b,delta,p in results:
        k=key(v)
        dest=OUT/k/'通用P1'
        assert a['raw_sha256']==mid['raw_sha256']==b['raw_sha256']
        before,step,after=[r['score']['edits'] for r in (a,mid,b)]
        initial=sum(x[1]=='|' for e in a['entries'] for x in e['cells'])
        gone,add=len(delta['消失']),len(delta['新增'])
        still=[(x,y) for x,y in delta['仍不同'] if x['options']!=y['options']]
        trial=estimate(k,a,b,delta)
        if trial:
            low,high=trial['interval']
            projections.append(f"<tr><td>{h(v['title'])}</td><td>{score(b)}</td><td><b>{trial['estimate']:.2f}%</b></td><td>{low:.2f}% 至 {high:.2f}%</td></tr>")
        html.append(f"""<tr><td><a href="#{k}">{h(v['title'])}</a></td><td>第 {a['revision']} 版</td>
        <td>{b['score']['N']}</td><td>{before}</td><td>{step} · {score(mid)}</td><td>{after}</td>
        <td>{score(a)}</td><td><b>{score(b)}</b></td><td>{gone} / {add}</td><td>{initial} → {p['text'].count('|')}</td></tr>""")
        save(dest/'复测.json',dict(title=v['title'],revision=a['revision'],raw_sha256=a['raw_sha256'],
            p0=a['score'],word=mid['score'],p1=b['score'],before=a['pack'],after=b['pack'],
            gone=[c['id'] for c in delta['消失']],added=[c['id'] for c in delta['新增']],
            changed=[[x['id'],y['id']] for x,y in still],projection=trial))
        def link(c,stage):
            if not c:return '—'
            pack=(a if stage=='通用P0' else b)['pack']
            return f'<a href="{k}/{stage}/逐条核验.html#case={c["id"]}&amp;pack={pack[:16]}">{c["id"]}</a>'
        sections.append(f"""<section id="{k}"><h2>{h(v['title'])}</h2>
        <nav><a href="{k}/通用P1/逐条核验.html">核验 P1</a><a href="{k}/通用P0/逐条核验.html">P0 与原判读</a>
        <a href="{k}/通用P1/复核记录.csv" download>下载调整记录</a><a href="{k}/通用P1/OCR.txt">OCR 全文</a></nav>
        <p>同卷互证净减少 {before-step} 处，重文校验再净减少 {step-after} 处。读法变化后仍有 {len(still)} 个字位与点校稿不同。∅ 表示该位置没有字。</p>""")
        for tag,rows in [('新增差异',[(None,y) for y in delta['新增']]),('读法改变后仍不同',still),('差异消失',[(x,None) for x in delta['消失']])]:
            sections.append(f'<details {"open" if rows and tag!="差异消失" else ""}><summary>{tag} · {len(rows)} 位</summary><div class="wide"><table><tr><th>P0 编号</th><th>P1 编号</th><th>点校稿</th><th>P0</th><th>P1</th><th>影印</th></tr>')
            for x,y in rows:
                c=y or x
                image=f'{k}/通用P0/'+c["full"].split('/')[-2]+'/'+c["full"].split('/')[-1]
                ref=h(c['old'] or '∅')
                sections.append(f"""<tr><td>{link(x,'通用P0')}</td><td>{link(y,'通用P1')}</td><td>{h(c['left'])}【{ref}】{h(c['right'])}</td>
                <td>{h(x['options'][0] or '∅') if x else ref}</td><td>{h(y['options'][0] or '∅') if y else ref}</td>
                <td><a href="{image}">{c['page']} 页 {c['column']} 栏</a></td></tr>""")
            sections.append('</table></div></details>')
            if trial and tag=='读法改变后仍不同':
                notes={}
                for _,y in rows:
                    code,note=trial['revised'][y['id']]
                    notes.setdefault(note,[]).append(link(y,'通用P1'))
                sections.append(''.join('<p>'+h(note)+'　'+'、'.join(urls)+'</p>' for note,urls in notes.items()))
        rows=[]
        sections.append('<h3>逐组调整依据</h3><div class="wide"><table class="edits"><tr><th>P1 字位</th><th>影印</th><th>P1 上下文</th><th>P0</th><th>P1</th><th>依据</th></tr>')
        for r in p['updates']:
            i=r['new_start']
            col=next(x for x in p['columns'] if x['start']<=i<x['end'])
            name='p%02d-c%02d'%(col['page'],col['column'])
            context=p['text'][max(0,i-9):i]+'【'+r['after']+'】'+p['text'][i+len(r['after']):i+len(r['after'])+8]
            reason=r['reason']
            if r.get('heading'):reason+=' · '+r['heading']
            if 'views' in r:reason+=' · '+'、'.join(r['views'])
            if r.get('shape'):reason+=f" · 跨栏图形相关系数 {r['shape'][0]:.2f}"
            rows.append([r['start']+1,i+1,name,context,r['before'],r['after'],reason])
            sections.append(f"""<tr><td>{i+1}</td><td><a href="{k}/通用P0/原图/{name}.png">{col['page']} 页 {col['column']} 栏</a></td><td>{h(context)}</td>
            <td>{h(r['before'] or '∅')}</td><td>{h(r['after'])}</td><td>{h(reason)}</td></tr>""")
        sections.append('</table></div></section>')
        csvfile(dest/'复核记录.csv',['P0 字位','P1 字位','栏图','上下文','P0','P1','依据'],rows)
        print(k,'P1 分轮',before,step,after,'新增',add,'读法改变仍不同',len(still),flush=True)
    html.append('</table></div><p>一致率按字位计算，忽略标点和空白。未给异体、污损或未展开的竖划免分。新增和消失按同一字位或插入空隙统计。已有差异换了读法仍不一致时单列。相关系数用于比较局部图形，不代表准确率。三卷参与了规则调试，实际准确率仍待人工核验。</p>')
    from 跨卷核验 import put
    if projections:
        html.append('<h2>预计内容准确率</h2><table><tr><th>卷次</th><th>实测一致率</th><th>预计内容准确率</th><th>约 95% 模型区间</th></tr>'+''.join(projections)+'</table>')
        html.append('<p>仅适用于已复核的版本。与 P0 读法相同且仍有差异的字位，沿用 P0 分层抽样，按剩余各层的样本比例重新估算。改读后仍不同的字逐项初判，新增差异保守扣分。预设字形组按内容相同计，后集卷末 15 字书目标签移出分母。排除标签以外的相同字位假设正确。<a href="通用P0初判.html#method">查看抽样方法</a></p><p>模型区间只反映抽样波动。已用本批影印调试，不能据此推算未见卷的表现。更新点校稿或 OCR 后，版号摘要不匹配的卷自动撤下估算。</p>')
    put(OUT/'通用P1复测.html',''.join(html+sections)+'</main></html>')
