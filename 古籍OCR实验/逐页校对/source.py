"""读取只读工作台和原页。所有字位均为未经清洗的 Python 字符偏移。"""
from pathlib import Path
from contextlib import closing
from collections import defaultdict
import csv, json, os, sqlite3, sys, time
from functools import lru_cache
from PIL import Image
from fix_columns import patch_frames

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path.insert(0,str(ROOT/'对齐排查'))
sys.path.insert(0,str(HERE/'卷首'))
from 排查 import al, HAN, pua, clean, path, read, digest, raw_units, encoded_ref, PLATE_PAGES
BASE=ROOT.parent/'中华再造善本_合璧事类备要'
CACHE=ROOT/'运行缓存/逐页校对'
OUT=ROOT/'结果/全书逐页校对'
VL=CACHE/'复读/卷'
GPT=CACHE/'GPT直读'
DIRECT=GPT/'页'
PAGES=CACHE/'对照'
INTRO='intro'
END='end'
UID='113ae2a769b81a785b93c9f2'
PAIRS=[('xj-020','xj-021'),('bj-045','bj-046'),(INTRO,END)]
def group(k):
    return next((g for g in PAIRS if k in g),(k,))
def units():
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as con:
        r,s=con.execute('select revision,content from research_units where id=?',(UID,)).fetchone()
    result={INTRO:(0,INTRO,'卷首材料',r,s,UID)}
    for t in raw_units():result[t[1]]=t
    return result

def write(p,obj):
    p.parent.mkdir(exist_ok=True,parents=True)
    tmp=p.with_name(p.name+f'.{os.getpid()}.tmp')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,separators=(',',':')),'utf8')
    for tries in range(6):
        try:return tmp.replace(p)
        except PermissionError:
            if tries==5:raise
            time.sleep(.15)

def table(fn):
    return csv.DictReader((BASE/fn).read_text('utf-8-sig').splitlines())
def ledger():
    books={i:(int(v['册号']),i-int(v['起始G页'])+1) for v in table('02_影印/按册/册表.csv')
           for i in range(int(v['起始G页']),int(v['结束G页'])+1)}
    volumes={i:(v['文件'][:-4],i-int(v['起始G页'])+1) for v in al.books
             for i in range(int(v['起始G页']),int(v['结束G页'])+1)}
    result={}
    for v in table('_analysis/pages_all.csv'):
        g=int(v['seq_global']);k,p=volumes.get(g,(INTRO,g) if g<133 else (END,1))
        book,bp=books.get(g,(None,None))
        typ={'blank':'空白页','cover':'书衣','page':'正文'}.get(v['kind'],'附页')
        if (k,p) in PLATE_PAGES:typ='深衣图式'
        if g==5149:typ='出版信息'
        if g in (3877,3884):typ='附页'
        result[g]=dict(g=g,k=k,p=p,f=int(v['file']),fp=int(v['page']),book=book,bp=bp,type=typ)
    assert list(result)==list(range(1,5151))
    return result
INDEX=ledger()
G={(v['k'],v['p']):g for g,v in INDEX.items()}
VOLS=defaultdict(list)
for g,v in INDEX.items():VOLS[v['k']].append(g)

def image(g):
    d=INDEX[g]
    if d['k'] in (INTRO,END):return CACHE/'卷首/原页'/f'{g}.jpg'
    return ROOT/'结果/全书防字核验/影印'/d['k']/f"{d['p']}.jpg"
def size(g):
    with Image.open(image(g)) as im:return im.size

@lru_cache(10)
def frames(k):
    return patch_frames(k,read(al.CACHE/(k+'.frame')))
def region(pg,c,side,y,mode=2):
    """在实测版框中插值。mode 2 为字，1 为行内估计，0 为整栏。"""
    w,h=pg['w'],pg['h']
    t,b,halves=frames(pg['k'])[pg['p']-1]
    x0,x1,x2,x3=halves[(c-1)//7]
    r=max(0,min(y/100,1)) if mode else .5
    l=x0+(x2-x0)*r;right=x1+(x3-x1)*r
    pitch=(right-l)/7
    sx=w/2006 if h!=1536 else 1
    sy=h/1536
    x=right-pitch*((c-1)%7+.5)
    if mode:x+=pitch*{'r':.245,'l':-.245,'m':0}.get(side,0)
    y=t+(b-t)*r
    bw=pitch*(.57 if side!='m' and mode else 1.02)
    bh=(b-t)*((.055 if side!='m' else .093) if mode==2 else .14 if mode else 1)
    left=max(0,round((x-bw/2)*sx));top=max(0,round((y-bh/2)*sy))
    return [left,top,min(w-left,round(bw*sx)),min(h-top,round(bh*sy))]

def revision(unit):
    i,k,t,r,raw,uid=unit
    return dict(k=k,t=t,rev=r,uid=uid,hash=digest(raw),n=len(raw))
def stamp(k):
    p=VL/(k+'.json')
    pages=[DIRECT/f'{g}.json' for g in VOLS[k]]
    return (p.stat().st_mtime_ns if p.exists() else 0,[(q.stem,q.stat().st_mtime_ns) for q in pages if q.exists()])

def direct_meta(pg):
    f=DIRECT/f"{pg['g']}.json"
    if not f.exists():return
    raw=read(f)
    pg['gpt']={key:raw[key] for key in ('cols','when','usage','source','n')}
    pg['gpt']['batch']=raw.get('batch',[])
    pg['gpt']['usage']=raw.get('batchUsage',raw['usage'])
    pg['gpt']['mode']='独立原读'
