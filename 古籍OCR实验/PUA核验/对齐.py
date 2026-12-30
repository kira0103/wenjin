"""独立读取宋本复读结果，并复核四库特殊编码及工作台已经改过的字例。"""
from 定位 import *
from collections import defaultdict
from contextlib import closing
from functools import lru_cache
def encoded_ref(idx):
    s=(al.kan/f'KR3k0030_{idx:03}.txt').read_text('utf8')
    s=re.sub(r'^#.*$|<[^>]+>','',s,flags=re.M)
    fields=re.split(r'(&KR\d+;)',s)
    chars=[];codes={}
    for j,t in enumerate(fields):
        if j%2:
            codes[len(chars)]=t[1:-1];chars.append('□')
        else:chars.extend(HAN.findall(t))
    return ''.join(chars),codes

def prior(src):
    # 仅统计原文该码位被换成一个汉字且邻文吻合的历史实例。
    counts=defaultdict(Counter)
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        for tar in src.values():
            orig,now,rev=db.execute('select original_text,content,revision from research_units where id=?',(tar['unit'],)).fetchone()
            assert digest(now)==tar['hash'] and rev==tar['rev']
            if not orig or orig==now:continue
            a,b=[''.join(c for c in s if pua(c) or HAN.fullmatch(c)) for s in (orig,now)]
            p,eq=align(a,b)
            for i,c in enumerate(a):
                if pua(c) and verified(i,p,eq) and HAN.fullmatch(b[p[i]]) and b[p[i]]!='丨':
                    counts[code(c)][b[p[i]]]+=1
    save(CACHE/'既有改字.json',counts)
    return counts

def run():
    data=read(CACHE/'定位.json')
    texts=read(CACHE/'正文.json')
    prior(data['src'])
    groups=defaultdict(list)
    for x in data['rows']:groups[data['src'][x['tab']]['file'][:-4]].append(x)
    vl.WORK=WORK
    raw=vl.loadvl(False)
    for idx,w in enumerate(al.books,1):
        k=w['文件'][:-4]
        if k not in groups:continue
        orig=texts[k]
        s,codes=encoded_ref(idx)
        p,eq=align(orig,clean(s))
        readings=raw[k]
        if readings:
            rv,loc,_,xy=vl.streams(k,readings)
            o=clean(rv)
            u,_=align(orig,o)
        for x in groups[k]:
            i=x['index']
            q=p[i]
            if verified(i,p,eq):
                x['wy']=quick(s,q)
                x['kr']=codes.get(q,'')
                if s[q]!=x['ref']:x['bar']=''
                x['ref']=s[q] if q not in codes else ''
                if x['kr']:x['wy']=x['wy'].replace('〔□〕','〔'+x['kr']+'〕')
            else:
                x.update(wy='',kr='',ref='',bar='')
            if not x['page']:continue
            n0=vl.number(x)
            x['vl_detail']=readings[n0]
            best=vl.locate(x,orig,i,o,u,loc,readings)
            if not best:continue
            n,j,c,confirmed,anchors=best
            if not confirmed:continue
            x.update(vl=c,vl_detail=quick(readings[n],j,9))
            if (n,j) in xy:
                side,y=xy[n,j]
                x.update(page=n//14+1,col=n%14+1,side=side,y=y,h=10,quality='字位较稳')
            elif n!=n0:
                x.update(page=n//14+1,col=n%14+1,side='m',y=round(100*(j+.5)/len(readings[n]),1),h=22,quality='请核页栏')
    save(CACHE/'证据.json',data)
    print('四库特殊编号',sum(bool(x['kr']) for x in data['rows']),'整栏复读定位',sum(bool(x['vl']) for x in data['rows']))
if __name__=='__main__':run()
