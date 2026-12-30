"""按源影印页、实际字数、批次回执和本机等文验证 GPT 结果，不据点校稿更改原读。"""
from build import *
from direct_run import summary
from collections import defaultdict
import hashlib
def verify(check_image=False):
    ok,usage,n,empty,failures=summary()
    bad=[];warn=[];types=Counter();modes=Counter();later=[];identical=defaultdict(list)
    for g in sorted(ok):
        r=read(DIRECT/f'{g}.json');cols=r['cols']
        if (g!=r['g'] or sorted(map(int,cols))!=list(range(1,15))
            or sum(map(len,cols.values()))!=r['n']):bad.append([g,'页号、栏号或长度'])
        raw=''.join(cols[str(i)] for i in range(1,15))
        if check_image and r['sha256']!=hashlib.sha256(image(g).read_bytes()).hexdigest():
            bad.append([g,'图像摘要与本机原图不符'])
        batch=r.get('batch') or [g]
        if g not in batch or any(k not in ok for k in batch):bad.append([g,'批次不完整',batch])
        if (batch[0]==g)!=bool(r['usage']):bad.append([g,'计费回执异常'])
        if not pathpage(g).exists():later.append(g);continue
        pg=read(pathpage(g))
        typ=pg['type'];types[typ]+=1
        if not pg.get('gpt') or pg['gpt']['cols']!=cols:later.append(g);continue
        modes[pg['gpt']['mode']]+=1
        if typ=='正文':
            source=keytext(parsed(raw));identical[source].append(g)
            anchor=keytext(''.join(x[3] for x in pg['columns']))
            rate=round(Levenshtein.normalized_similarity(source,anchor),3)
            if not source or (len(anchor)>90 and (rate<.43 or len(source)<len(anchor)*.65)):
                warn.append([g,'直读与本机偏差较大',len(source),len(anchor),rate])
            elif re.search(r'([^\s丨□]{2,12})\1{7,}',source) or len(source)>870:
                warn.append([g,'重复或过长',len(source)])
            elif not pg['links'] and pg['type']=='正文':
                warn.append([g,'稿文与影印无逐字锚点'])
    for key,gs in identical.items():
        if len(key)>100 and len(gs)>1:warn.append([gs,'跨页完全相同，须比对原页'])
    q=read(GPT/'进度.json')
    report=dict(when=q['updated'],done=len(ok),pages=len(INDEX),total_chars=n,usage=dict(usage),
        errors=bad,inspect=warn,waiting=later,failures=failures,types=dict(types),modes=dict(modes),checked_image=check_image)
    write(GPT/'直读检查.json',report)
    rows=[['全书页','卷名','卷内页','提示','建议','本机对照']]
    names={k:title for i,k,title,r,s,uid in units().values()}
    for entry in warn:
        target,reason=entry[:2]
        for g in target if isinstance(target,list) else [target]:
            v=INDEX[g]
            action=('核对前后页和目录，再决定补录范围' if '锚点' in reason
                    else '回看原图，核对各栏顺序和漏读')
            if g in (1070,2422):action='卷末另有框印，避免把印文当成本卷缺稿'
            rows.append([g,names[v['k']],v['p'],reason,action,f'http://127.0.0.1:18183/#{g}'])
    with (OUT/'整页复核.csv').open('w',encoding='utf-8-sig',newline='') as f:
        csv.writer(f).writerows(rows)
    print(len(ok),'页',n,'字符',dict(modes),'未同步',len(later),'错误',len(bad),'需核对',len(warn))
    print(bad[:6],warn[:6],dict(usage))
    return bool(bad)
if __name__=='__main__':
    raise SystemExit(verify('--sha' in sys.argv))
