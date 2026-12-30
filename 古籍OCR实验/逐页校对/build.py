"""逐卷原子生成页数据。最新点校稿改动时仅重算受影响的卷组。"""
from compare import *
from evidence import curated
import argparse, datetime
from hashlib import sha256
from threading import RLock

VERSION=sha256(b''.join((HERE/f).read_bytes() for f in ('build.py','source.py','reading.py','compare.py',
    'evidence.py','glyphs.py','fix_columns.py','卷首/构建卷首.py','卷首/原页识读.json'))).hexdigest()[:16]
LOCK=RLock()
def pathmeta(k):
    return PAGES/'索引'/(group(k)[0]+'.json')
def pathpage(g):
    return PAGES/'页'/f'{g}.json'
def metadata(keys,u):
    return dict(version=VERSION,vols={k:revision(u[k]) for k in keys if k!=END},
        ocr={k:str(stamp(k)) for k in keys})
def preliminary(u):
    k=INTRO;_,_,_,rev,raw,uid=u[k]
    from 构建卷首 import build
    data=build(uid,rev,raw)
    pages={}
    for no,d in data['pages'].items():
        g=int(no)
        pg=pages[g]={**INDEX[g],**d}
        direct_meta(pg)
        pg['links']=[[k,*e] for e in d['links']]
        pg['parts']=[[k,*e] for e in d['parts']]
        for x in pg['issues']:
            x.update(k=k,loc=2 if x['boxes'] else 0,source='卷首影印核读',
                     tier='review' if x['confidence']=='低' else 'main')
    assert set(pages)==set(VOLS[INTRO]+VOLS[END])
    return pages

def calculate(keys,u):
    if INTRO in keys:return preliminary(u)
    pages={}
    for k in keys:
        for g in VOLS[k]:
            w,h=size(g)
            pg=pages[g]=dict(INDEX[g],w=w,h=h,links=[],issues=[],parts=[],memo='')
            direct_meta(pg)
            if pg['type']=='深衣图式':
                pg['memo']='《深衣图式》'+('正面' if pg['p']==10 else '背面')+'。整页图，图中文字未与相邻正文拼接。前接「黑履」，后接「紫衫」。'
            elif pg['type']!='正文':pg['memo']=pg['type']+'，未混入正文比对。'
            if g in (278,1236):
                pg['memo']='本页旧切栏偏移，已按原图重切小字行，整栏读数包含归栏及补读。'
            if (k,pg['p']) in [('xj-020',16),('xj-021',1),('bj-046',5),('bj-046',6)]:
                pg['memo']='装订错简。按原页展示，稿文按实际所属卷分别标注。'
    physicals={k:list(physical(k,pages)) for k in keys}
    for k in keys:run(u[k],order(k,physicals),pages,curated)
    return pages

def prepare(pg,u):
    g=pg['g']
    if pg.get('columns'):
        imprint=False
        for x in pg['issues']:
            if x['a']==x['b'] and 46<=len(x['o'])<=210 and seal(x['o']):
                x.update(kind='疑似藏书印',tier='ignore',confidence='中',rec='保留卷尾题，印文另录',
                         why='本段多处短语同其他卷末的藏书印吻合。印文与正文重叠，勿整段补入稿中。')
                imprint=True
        if imprint or g in (1070,2422):
            pg['memo']+=' 卷末另有框印，印文与正文分开核对。可在分栏中查原读。'
    pg['parts'].sort(key=lambda y:(y[0],y[1],y[2]))
    pg['parts']=[r for j,r in enumerate(pg['parts']) if r[1]!=r[2] or
        (r not in pg['parts'][:j] and not any(q==r[0] and a<=r[1]<=b and a<b for q,a,b in pg['parts']))]
    for it in pg['issues']:
        k,a,b=it['k'],it['a'],it['b']
        if not any(key==k and start<=a<=b<=end for key,start,end in pg['parts']):
            if a==b:pg['parts'].append([k,a,b])
            else:raise ValueError((g,k,a,b,pg['parts']))
    for j,(k,a,b) in enumerate(pg['parts']):
        if a==b and '缺稿' in {x['kind'] for x in pg['issues']}:
            pg.setdefault('context',{})[k]=[u[k][4][max(0,a-16):a],u[k][4][a:a+16]]
    if not pg['parts'] and pg['type']=='正文' and not pg['memo']:
        pg['memo']='本页未找到可靠稿文范围。请按原页和分栏识读核对。'
    pg['issues'].sort(key=lambda x:(x['k'],x['a'],x['b'],x.get('col',0)))
    seen=Counter()
    for x in pg['issues']:
        raw=u[x['k']][4];a,b=x['a'],x['b']
        assert 0<=a<=b<=len(raw)
        x['line']=raw.count('\n',0,a)+1
        x['before']=raw[max(a-12,0):a];x['after']=raw[b:b+12]
        context=[g,x['k'],x['before'],raw[a:b],x['after'],x['o'],x['rec']]
        sig=digest(json.dumps(context,ensure_ascii=False))
        seen[sig]+=1
        x['id']=sig[:24]+'-'+str(seen[sig])
    for x,y,w,h in [l[3:7] for l in pg['links']]+[b for x in pg['issues'] for b in x['boxes']]:
        assert 0<=x<x+w<=pg['w'] and 0<=y<y+h<=pg['h'],(g,x,y,w,h,pg['w'],pg['h'])
    n=Counter(q['tier'] for q in pg['issues'])
    stats=[n['main'],n['review'],n['ignore'],sum(x['confidence']=='高' and x['tier']=='main' for x in pg['issues'])]
    pg['counts']=stats
    return [g,pg['type'],*stats]

def current(keys,u,force=False):
    with LOCK:
        f=pathmeta(keys[0]);key=metadata(keys,u)
        if not force and f.exists():
            info=read(f)
            if key==info['key']:return info
        pages=calculate(keys,u)
        results=[]
        for g,pg in pages.items():
            results.append(prepare(pg,u))
        sig=digest(json.dumps(key,sort_keys=True))[:16]
        for g,pg in pages.items():write(pathpage(g),{**pg,'sig':sig})
        for k in keys:
            if k!=END:write(PAGES/'稿'/(k+'.json'),dict(**revision(u[k]),text=u[k][4]))
        info=dict(key=key,pages=sorted(results),sig=sig,at=datetime.datetime.now().isoformat(timespec='seconds'))
        write(f,info)
        return info

def compile_all(force=False):
    u=units();start=time.time();counts=Counter()
    for n,k in enumerate(u,1):
        if k!=group(k)[0]:continue
        d=current(group(k),u,force)
        for r in d['pages']:counts.update([r[1]])
        if n%25==0 or n==1:print(n,k,round(time.time()-start,1),'s',flush=True)
    print(counts,sum(counts.values()),round(time.time()-start,1),'s',flush=True)
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--force',action='store_true')
    ap.add_argument('names',nargs='*');args=ap.parse_args()
    if not args.names:compile_all(args.force)
    else:
        u=units()
        for k in args.names:print(k,current(group(k),u,args.force)['pages'][:3])
