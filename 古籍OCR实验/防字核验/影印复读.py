from 全书切栏 import *
from 通用校栏 import refine
from collections import defaultdict
from hashlib import sha256

work=CACHE/'PDF复读'
work.mkdir(exist_ok=True)
def tasks(data):
    jobs=defaultdict(lambda:defaultdict(dict))
    for x in data['rows']:
        if not x['page']:continue
        k=x.get('alternate') or data['src'][x['tab']]['file'][:-4]
        p=x['page'];c=x['col']
        if x['page']:
            for s in ([-1,0,1] if x['quality']=='请核页栏' else [0]):
                idx=(p-1)*14+c-1+s
                if 0<=idx<len(data['frames'][k])*14:
                    a=jobs[k][1+idx//14]
                    b=idx%14+1
                    a[b]=min(a.get(b,2),2 if x['state']!='待核' else int(bool(s)))
    return [(k,dict(ps),data['frames'][k]) for k,ps in jobs.items()]

def scan(args):
    k,ps,frames=args
    pdf=PDF/(k+'.pdf') if k!='intro' else next(PDF.parent.parent.glob('*宋刻本01.pdf'))
    records=[]
    with fitz.open(pdf) as doc:
        for p,cols in ps.items():
            im=getpage(doc,p,1)
            mask=cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)<143
            top,bot,fs=frames[p-1];top+=5;bot-=5
            ff={j:refine(mask,fs[j],top,bot) for j in {(c-1)//7 for c in cols}}
            for c,priority in cols.items():
                side,n=divmod(c-1,7)
                col=crop_column(im,ff[side],n,top,bot)
                name=f'{k}_{p:02}_{c:02}'
                f=work/(name+'.png')
                blob=cv2.imencode('.png',col,[cv2.IMWRITE_PNG_COMPRESSION,1])[1].tobytes()
                if not f.exists() or sha256(f.read_bytes()).hexdigest()!=sha256(blob).hexdigest():f.write_bytes(blob)
                records.append((priority,name,sha256(blob).hexdigest(),ff[side]))
    return records
if __name__=='__main__':
    source=work/'上一轮.json'
    if not source.exists():source.write_bytes((CACHE/'索引.json').read_bytes())
    data=json.loads(source.read_bytes())
    queue=tasks(data)
    t=time.time();records=[]
    with ProcessPoolExecutor(7) as pool:
        for i,block in enumerate(pool.map(scan,queue)):
            records+=block
            if i%40==0:print(i,len(records),round(time.time()-t,1),flush=True)
    tmp=work/'jobs.tmp'
    tmp.write_text(json.dumps(sorted(records)),'utf8')
    tmp.replace(work/'jobs.json')
    print(len(queue),len(records),round(time.time()-t,1))
