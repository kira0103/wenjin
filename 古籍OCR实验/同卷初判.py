"""对仍相同的差异沿用 P0 抽样。改变读法的字位逐项重看，仅在指定版本使用。"""
from 跨卷分栏 import ROOT,read

# 原图复看，按 P1 编号冻结。只用于评估，不向识别流程提供候选字。
NOTES={
"9a10de4d2ed7a6282a062ad91154e7936191ac2f8a8232d84aaec6f1fd03beba":[
    ([192,193,194,195],"R","樂府为框中分类。四划对应傾國稱姝，建议核对点校稿的樂府傾國。"),
    ([395,396,397,398],"R","四划对应一朶氷姿。稿中樂府一朶可能误将分类带入。")],
"62fe7ec1c429c20b0d4a1004e80662abd1294d389d98ee272967a22c586b0ff9":[
    ([95],"F","寃字的异体写法，按内容相通处理。"),
    ([172,173],"R","按框题还原鵁鶄有据。"),
    ([196,212,214,216,217,258,261,262],"A","框题及多处同形鸟名支持鶒，稿中为防。"),
    ([246],"F","鬛与鬣按同字异体处理。"),
    ([255],"U","鬭字可能因墨迹或漏识缺失，仍扣分。")],
"b2783ef71dca4ab98a793fa78bd289f676f9f5b40de7c39508c8a4479863ca7e":[
    ([35,51,195,390,391,549],"F","题头与展开的字形写法不同，按本处内容相通处理。"),
    ([104],"U","三事佩紱与三事佩綬的末字待核。"),
    ([607,790],"R","按题头戟架或戟門补戟有据，点校稿为防。"),
    ([685,686],"U","同上两字疑为小注漏识，仍扣分。")]
}


def estimate(k,a,b,delta):
    if b["pack"] not in NOTES:return None
    from P0抽样估计 import band,group
    from collections import Counter,defaultdict
    evidence=read(ROOT/"P0影印初判.json")[k]
    if a['pack']!=evidence['pack']:return None
    labels=evidence['sample']|evidence['extra']
    revised={f"A{i:03d}":(tag,note) for ids,tag,note in NOTES[b["pack"]] for i in ids}
    counts=defaultdict(Counter)
    changed=set()
    for x,y in delta['仍不同']:
        if x['options']!=y['options']:
            changed.add(y['id'])
            continue
        tag=labels.get(x['id'],' ')[0]
        bucket='书目' if tag=='E' else '稿中竖划' if x['old']=='丨' else group(x)
        counts[bucket][tag]+=1
    assert changed==set(revised)
    skip=counts['书目']['E']
    n=b['score']['N']-skip
    left=b['score']['edits']-skip-sum(tag in 'ARFG' for tag,_ in revised.values())
    strata=[]
    for g,d in counts.items():
        if g in ('书目','未展开'):continue
        total=sum(d.values())
        size=total-d[' ']
        yes=sum(d[t] for t in 'ARFG')
        if g=='字形组':left-=total
        elif size==total:left-=yes
        elif size:strata.append((total,size,yes))
    rate=100*(1-(left-sum(total*yes/size for total,size,yes in strata))/n)
    return dict(estimate=round(rate,2),interval=band(k+'-P1',left,n,strata),revised=revised,counts=counts)
