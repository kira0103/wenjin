"""核图结果仅与相同稿文、识读、版面和定位相符时用于当前页的建议。"""
from collections import defaultdict
from pathlib import Path
from functools import lru_cache
from hashlib import sha256
from source import CACHE, read, pua, HAN
from visual_audit import risks
import triage

WORK=CACHE/'GPT逐条核图'
REPORT=WORK/'进度.json'
MANIFEST=WORK/'清单.json'
DONE=WORK/'结果'
REDO=WORK/'再审'
BY_ID={}
BY_PAGE=defaultdict(list)
if MANIFEST.is_file():
    for row in read(MANIFEST):
        BY_ID[row['id']]=row
        BY_PAGE[row['g']].append(row['id'])

def stamp(f):
    try:return f.stat().st_mtime_ns
    except FileNotFoundError:return 0

def signature(g):
    return sha256(str([stamp(NOTES),[(i,stamp(DONE/(i+'.json')),stamp(REDO/(i+'.json'))) for i in BY_PAGE[g]]]).encode()).hexdigest()[:16]

def safety(r, v):
    """即便模型建议改，误填、跨标点、占位、低把握等也不能作为写回候选。"""
    flags=[s for level,s in risks(r,v) if level==0]
    if v['action']=='change':
        if any(not HAN.fullmatch(c) or pua(c) for c in v['target']):flags.append("拟字含非实字")
        if any(not HAN.fullmatch(c) and not pua(c) and c!='□' for c in r['old']):flags.append('范围内有标点或分隔')
        if v['level']=='低' or '□' in v['reading']:flags.append("刻字仍不确定")
    if flags:
        v={**v,'action':'check','level':'低','target':'','method':'原图存疑',
           'why':'、'.join(flags)+'，暂不改。原核读意见为「'+v['why']+'」'}
    return v

def finalize(r,v,v2=None):
    first=safety(r,v)
    corrections=extra_notes(stamp(NOTES))
    if r['id'] in corrections:
        decision,reading,target,level,why=corrections[r['id']]
        assert decision in ('change','keep','check') and level in ('高','中','低')
        return dict(first,action=decision,reading=reading,target=target,level=level,
                    why=why,method='原页补核')
    if not v2:return first
    second=safety(r,v2)
    if first['action']==second['action'] and (first['action']!='change' or first['target']==second['target']):
        # 同意保留的两次可能给出了不同的原刻字，两条证据都应可查。
        level=min([first['level'],second['level']],key='低中高'.index)
        if first['reading']==second['reading']:
            return {**first,'method':'两次核图相合','level':level,
                    'why':first['why']+' 扩看全栏后意见相同。'}
        if first['action']=='check':
            return {**first,'method':'两次均存疑','level':'低','why':first['why']+' 扩看全栏后仍有疑问。'}
        return {**first,'method':'取舍相合，刻形有别','level':level,
                'why':first['why']+' 扩看全栏读作「'+(second['reading'] or '未见字')+'」，取舍相同。'}
    # 全栏找到了初看未识出的字，需另有原读相合才采纳。
    if (first['action']=='check' and second['level']=='高' and second['reading'] and
        second['reading']==r['ocr']==r['target']==second['target'] and len(r['old'])==len(second['target'])==1
        and '□' not in second['reading'] and second['action']=='change'):
        return {**second,'level':'中','method':'全栏复看','why':'初看存疑。扩看全栏后，'+second['why']}
    def brief(t):
        return ('拟改「'+t['target']+'」' if t['target'] else '拟删') if t['action']=='change' else (
               '拟保留' if t['action']=='keep' else '存疑')
    return {**first,'level':'低','action':'check','target':'','method':'两次核图有分歧',
            'why':'初看'+brief(first)+'。'+first['why']+' 复看'+brief(second)+'。'+second['why']+' 暂不改。'}

NOTES=Path(__file__).with_name('核图补记.json')
@lru_cache(maxsize=2)
def extra_notes(version):
    return read(NOTES) if version else {}

@lru_cache(maxsize=12000)
def fetch(ident,version,again,notes):
    if not version:return None
    r=BY_ID[ident]
    v=read(DONE/(ident+'.json'))
    if (v['id'],v['g'])!=(ident,r['g']):raise ValueError("核图记录与原页不一致")
    v2=read(REDO/(ident+'.json')) if again else None
    if v2 and (v2['id'],v2['g'])!=(ident,r['g']):raise ValueError("复看与原页不一致")
    v=finalize(r,v,v2)
    return {k:v[k] for k in ('action','reading','target','why','level','method','batch')}

def result(ident):
    return fetch(ident,stamp(DONE/(ident+'.json')),stamp(REDO/(ident+'.json')),stamp(NOTES))

def attach(pg):
    for x in pg['issues']:
        ident=x['id']
        x['visualPending']=False
        if ident not in BY_ID or not triage.medium(x):continue
        r=BY_ID[ident]
        old=pg['docs'][x['k']]['text'][x['a']:x['b']]
        if (r['g'],r['k'],r['old'],r['before'],r['after'],r['target'])!=(
                pg['g'],x['k'],old,x['before'],x['after'],triage.proposed(x)):continue
        v=result(ident)
        if not v:
            x['visualPending']=True
            continue
        act=v['action'];target=v['target']
        if act=='change':
            rec=(('改为' if old else '补入')+'「'+target+'」') if target else '删去「'+old+'」'
        else:rec='保留原稿' if act=='keep' else '暂存疑，先不改'
        x['visual']=v
        x['priorSecond']=x['second']
        x['second']={**x['second'],'action':act,'reason':v['why'],'method':v['method'],
                     'suggestion':rec,'target':target or r['target']}

def overview():
    progress=read(REPORT) if REPORT.exists() else dict(status='待开始',done=0,total=len(BY_ID),cap=60)
    if (WORK/'再核进度.json').is_file():
        extra=read(WORK/'再核进度.json')
        progress.update({k:extra[k] for k in ('usage','quota','status','updated') if k in extra})
    rows=[]
    for g,ident,action,old,target,method,left,right,k in triage.overview():
        if ident not in BY_ID or action!='check':continue
        r=BY_ID[ident]
        if (r['g'],r['k'],r['old'],r['target'])!=(g,k,old,target):continue
        v=result(ident)
        if v:
            rows.append([g,ident,v['action'],old,v['target'] if v['action']=='change' else target,
                         v['method'],left,right,k,v['reading'],v['why'],v['level']])
        else:rows.append([g,ident,'pending',old,target,method,left,right,k,'','',''])
    return dict(rows=rows,progress=progress)
