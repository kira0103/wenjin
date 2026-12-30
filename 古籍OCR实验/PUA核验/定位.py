"""只读扫描工作台，PUA 各占一个字位，参校本与影印分别定位。"""
from pathlib import Path
import sys,json,sqlite3,hashlib,re,unicodedata
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
BASE=Path(__file__).resolve().parent
ROOT=BASE.parent
CACHE=ROOT/'运行缓存/全书PUA'
OUT=ROOT/'结果/全书PUA核验'
WORK=CACHE/'PDF复读'
sys.path.insert(0,str(ROOT/'防字核验'))
import 复读核对 as vl
import 全书对齐 as al
from 全书对齐 import align,clean,HAN,reftext,readocr,evidence,place,quick
from 导出对照 import path

def read(p):return json.loads(p.read_bytes())
def save(p,d):
    p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_suffix('.tmp')
    t.write_text(json.dumps(d,ensure_ascii=False,separators=(',',':')),'utf8')
    t.replace(p)
def pua(c):return unicodedata.category(c)=='Co'
def code(c):return 'U+%04X'%ord(c) if c else ''
def digest(s):return hashlib.sha256(s.encode()).hexdigest()
def fmt(s):return ''.join(code(c) if pua(c) else c for c in s)
def verified(i,p,eq):
    l,r=evidence(eq,i,11)
    return p[i] is not None and (min(l,r)>=3 and l+r>=12 or max(l,r)>=9 and (i<4 or len(p)-i<5))
def scan():
    templates=read(ROOT/'防字核验/全书底表.json')['src']
    mapping=read(ROOT.parent/'backend/data/siku_pua.json')
    with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as db:
        db.execute('BEGIN')
        units={uid:(title,rev,s) for uid,title,rev,s in db.execute("select id,title,revision,content from research_units where project_id='bc01811d8ac011766e5cc69d'")}
    assert set(units)=={v['unit'] for v in templates.values()}
    index={v['文件']:i for i,v in enumerate(al.books,1)}
    index['intro.pdf']=0
    rows=[];src={};frames={};texts={}
    for tab,v in templates.items():
        title,rev,raw=units[v['unit']]
        assert title==tab
        k=v['file'][:-4];idx=index[v['file']]
        hits=[];chars=[];line=1;start=0
        for j,c in enumerate(raw):
            if c=='\n':
                start=j+1;line+=1
            if pua(c):
                ctx=(raw[max(start,j-12):j]+'【'+code(c)+'】'+raw[j+1:j+13].split('\n')[0]).strip()
                hits.append((len(chars),line,j-start+1,ctx,c))
                chars.append(c)
            elif HAN.fullmatch(c):chars.append(c)
        src[tab]={**v,'hash':digest(raw),'rev':rev,'count':len(hits)}
        if not hits:continue
        assert idx
        frames[k]=read(al.CACHE/(k+'.frame'))
        a=clean(chars);texts[k]=a
        s=reftext(idx)
        p,e=align(a,clean(s))
        o,track=readocr(k)
        assert track and len(frames[k])==v['pages']
        # 后集第四卷分卷影印止于诏令，避免把后文指向本卷末页。
        limit=len(a)
        if k=='hj-004':
            limit=sum(bool(HAN.fullmatch(c)) or pua(c) for c in raw[:raw.index('　　恤刑')])
        u,ok=align(a[:limit],clean(o))
        for j,(i,ln,pos,ctx,c) in enumerate(hits,1):
            q=p[i] if verified(i,p,e) else None
            ref=s[q] if q is not None else ''
            wy=quick(s,q) if ref else ''
            extra=al.restore_bars(s,q) if ref=='丨' else ''
            pg=col=0;side='m';y=50;h=18;ocr=snippet=''
            quality='无对应卷页'
            if i<limit:
                off=place(u,i)
                pg,col,side,y,_=track[off]
                l,r=evidence(ok,i,14)
                stable=verified(i,u,ok)
                fair=min(l,r)>=3 and l+r>=10
                quality='字位较稳' if stable else '约在此处' if fair else '请核页栏'
                h=9 if stable else 16 if fair else 25
                if (fair or stable) and u[i] is not None:
                    ocr=o[off];snippet=quick(o,off)
                if not stable and not fair:side='m'
            ent=mapping['entries'].get(code(c)[2:],{})
            rows.append(dict(tab=tab,key=k.upper()+f'-{j:03}',index=i,original=c,pua=code(c),line=ln,pos=pos,ctx=ctx,
                ref=ref,wy=wy,bar=extra,ocr=ocr,snippet=snippet,quality=quality,page=pg,col=col,side=side,y=y,h=h,
                mapped=ent.get('char',''),description=ent.get('description',''),vl='',vl_detail=''))
    save(CACHE/'正文.json',texts)
    data=dict(src=src,rows=rows,frames=frames,source=mapping['source'])
    print('字位',len(rows),Counter(x['quality'] for x in rows),'四库',sum(bool(x['ref']) for x in rows),'有映射',sum(bool(x['mapped']) for x in rows))
    save(CACHE/'定位.json',data)
    return data

def extract(data):
    import 影印复读 as extract
    WORK.mkdir(parents=True,exist_ok=True)
    for x in data['rows']:x['state']='待核'
    jobs=[]
    # 复用防字实验的裁栏方法，输出到独立目录。
    with ProcessPoolExecutor(4) as pool:
        for block in pool.map(crop,extract.tasks(data)):
            jobs.extend(block)
    folder=WORK/'VL18'
    folder.mkdir(exist_ok=True)
    for _,name,sha,_ in jobs:
        f=vl.WORK/'VL18'/(name+'.json')
        if f.exists() and read(f)['sha']==sha:
            (folder/f.name).write_bytes(f.read_bytes())
    save(WORK/'jobs.json',sorted(jobs))
    print('影印',len(jobs),'整栏缓存',len(list(folder.glob('*.json'))))
def crop(t):
    import 影印复读
    影印复读.work=WORK
    return 影印复读.scan(t)
if __name__=='__main__':
    data=scan()
    if '--extract' in sys.argv:extract(data)
