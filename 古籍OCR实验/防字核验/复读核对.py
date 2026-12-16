"""逐卷核验「防」字。正文只读，底表和判读记录独立。"""
from 全书对齐 import (BASE, OUT, CACHE, path, json, hashlib, sqlite3, re, HAN, FORM,
                        align, evidence, norm, clean, quick, Counter, books, reftext)
from collections import defaultdict
from rapidfuzz.distance import Levenshtein
from pathlib import Path
import sys
import 全书对齐 as first

WORK=CACHE/'PDF复读'
EXTRA=dict(pair for pair in """㫤昶 䲭鴟 䞇贄 㘽栽 㗖啗 冦寇 㳫沓 䛕諛 㯽檳 䴡麗 㵸瀹 椶棕 䧺雄 䴢麋 㫪春 䳌鵑 䥴鐫 㫌旌 䕃蔭 䘏卹 㐮襄 䑛舐 㺯弄 㽔蕤 䝨賢 㶚灞 啖啗 㩦攜 㾗痕 䜿豎 㰖欖 䙝褻 䕷蘼 䬃颯 䆫窗 䭾馱 䦨闌 㩀據 㫋旃 䳵鶒 槩概 羣群 内內 髙高 隂陰 卽即 爲為 寳寶 乗乘 丗世 逺遠 旣既 眀明 濵濱 亊事 㷔焰 逹達 迹跡 徳德 牀床 鄕鄉 亰京 兎兔 异異 䆳邃 叅參 眞真 朙明 皷鼓 廰廳""".split())
FORM.update(EXTRA)
norm.cache_clear()
def text(s):
    return ''.join(HAN.findall(s))
def image_id(row):
    return row.get('alternate') or source[row['tab']]['file'][:-4]
def number(r):
    return 14*(r['page']-1)+r['col']-1
def read(p):
    return json.loads(p.read_bytes())
def columns(k):
    return [(s,pos,n) for s,pos,n,_ in read(CACHE/(k+'.ctc'))]

def loadvl(partial):
    result=defaultdict(dict)
    for _,name,sha,frame in read(WORK/'jobs.json'):
        f=WORK/'VL18'/(name+'.json')
        if partial and not f.is_file():continue
        rec=read(f)
        if rec['sha']!=sha:raise ValueError('原图不符 '+name)
        volume,pg,col=name.split('_')
        seq=(int(pg)-1)*14+int(col)-1
        result[volume][seq]=text(re.sub(r'<[^>]*>','',rec['text']))
    return result

def streams(k,vl):
    ctc=columns(k)
    seq=[];locations=[];ctc_text={};xy={}
    for n in range(len(ctc)//2):
        lines=ctc[n*2:n*2+2]
        old=[];positions=[]
        for side,(s,pos,w) in zip('rl',lines):
            for c,y in zip(s,pos):
                if HAN.fullmatch(c):
                    old.append(c)
                    positions.append((side,round(100*(y+.5)/w,1)))
        old=''.join(old)
        ctc_text[n]=old
        line=vl.get(n,old)
        if n in vl:
            mapping,ag=align(clean(line),clean(old))
            for i,j in enumerate(mapping):
                if j is None:continue
                l,r=evidence(ag,i,6)
                if (ag[i] and l+r>=3) or (l+r>=6 and min(l,r)>=2):
                    xy[n,i]=positions[j]
        locations.extend((n,j) for j in range(len(line)))
        seq.append(line)
    return ''.join(seq),locations,ctc_text,xy

def flank(a,b,step):
    # 目标字不参与两侧证据强度计算，允许邻字缺失。
    if step==-1:a=a[::-1];b=b[::-1]
    a=a[:11];b=b[:13]
    n=min(len(a),len(b))
    if not n:return 0,0
    m=min(len(a),n+1)
    d=min(Levenshtein.distance(a[:m],b[:j]) for j in range(max(1,m-2),min(m+2,len(b))+1))
    near=sum(i==j for i,j in zip(a[:3],b[:3]))
    return max(0,m-d),near

def candidate(a,i,s,j):
    l,ln=flank(a[max(0,i-11):i],s[max(0,j-13):j],-1)
    r,rn=flank(a[i+1:i+12],s[j+1:j+14],1)
    return (l+r+min(l,r)*.6+(ln+rn)*.95,l,r,ln,rn)

def locate(x,a,i,b,u,loc,vl):
    origin=number(x)
    j=u[i]
    if j is None:
        # 可有整段漏识。只在有原图读数、左右都有锚点的位置恢复匹配。
        j=next((u[z]+i-z for z in range(i-1,max(-1,i-20),-1) if u[z]!=None),-1)
    if j<0 or j>=len(loc):return None
    options=[]
    for y in range(max(0,j-4),min(len(loc),j+5)):
        n,index=loc[y]
        if n not in vl or abs(origin-n)>2:continue
        score,l,r,ln,rn=candidate(a,i,b,y)
        options.append((score-abs(j-y)*.25,y,l,r,ln,rn))
    if not options:return None
    options.sort(reverse=True)
    score,y,l,r,ln,rn=options[0]
    n,index=loc[y]
    char=vl[n][index]
    margin=round(score-options[1][0],1) if len(options)>1 else 99
    immediate=(ln>=2 and rn>=2) or (ln+rn>=4 and min(ln,rn)>=1)
    tight=(min(l,r)>=3 and l+r>=11 and immediate)
    solid=(min(l,r)>=4 and l+r>=14 and ln+rn>=2)
    edge=(max(l,r)>=8 and max(ln,rn)==3 and l+r>=10 and y==u[i])
    confirmed=(y==u[i] and (tight or solid or edge)) or (tight and margin>=1.25)
    if min(l,r)<3 and abs(n-origin)>0:confirmed=False
    if not confirmed and (l+r<8 or y!=u[i]):return None
    return n,index,char,confirmed,[l,r,ln,rn,margin,int(y==u[i])]

def bars_lookup(idx,raw,a):
    s=reftext(idx)
    p,eq=align(a,clean(s))
    heads=first.headings
    res={}
    for i,c in enumerate(a):
        if c!='防' or p[i] is None or s[p[i]]!='丨':continue
        q=p[i]
        for title,body,offset in heads:
            if not offset<=q<offset+len(body):continue
            start=q;end=q+1
            while start>offset and s[start-1]=='丨':start-=1
            while end<offset+len(body) and s[end]=='丨':end+=1
            length=end-start
            t=i-(q-start)
            if length==len(title):idx2=q-start
            elif body.count('丨')==len(title):idx2=body[:q-offset].count('丨')
            else:break
            if not 0<=idx2<len(title):break
            seek=offset-len(title)
            j=next((z for z in range(max(0,i-(q-seek)-8),min(i,i-(q-seek)+9)) if p[z]==seek),None)
            res[i]=(title,idx2,t,length,j)
            break
    return res

import cv2, numpy as np
from functools import lru_cache
@lru_cache(768)
def dash_groups(k,n):
    image=WORK/f'{k}_{n//14+1:02}_{n%14+1:02}.png'
    if not image.exists():return []
    gray=cv2.imdecode(np.fromfile(image,np.uint8),0)
    m=(gray<134).astype(np.uint8)
    n,b,stats,centers=cv2.connectedComponentsWithStats(m,8)
    h,w=m.shape
    p=[]
    for j,(x,y,ww,hh,area) in enumerate(stats[1:],1):
     if not(h*.017<hh<h*.06 and ww<w*.145 and hh>2.4*ww and area>hh*2.5):continue
     cx,cy=centers[j]
     if min(abs(cx/w-.25),abs(cx/w-.75))>.115:continue
     sl=slice(max(0,round(cx)-int(w*.176)),min(w,round(cx)+int(w*.176)))
     others=m[y:y+hh,sl].sum()-int(area)
     if others>0.45*area:continue
     p.append(('r' if cx>w/2 else 'l',round(100*cy/h,1)))
   
    groups=[]
    for side,y in sorted(p,key=lambda a:(-ord(a[0]),a[1])):
        y=float(y)
        if groups and side==groups[-1][0] and 2.4<=y-groups[-1][1][-1]<=5.5:groups[-1][1].append(y)
        else:groups.append((side,[y]))
    return groups

def check_bars(x,k,i,info,u,v,vl,loc,orig):
    title,at,start,length,head=info
    if not x['c'] or norm(title[at])!=norm(x['c']):return
    x['heading']=title
    if head is None or head+len(title)>len(u):return
    orig_title=''.join(v[u[z]] if u[z] is not None else '?' for z in range(head,head+len(title)))
    # 影印题头对应实字、连续竖划数和题头指向分别验证。
    if orig_title[at]!=norm(x['c']):return
    if len(title)>1 and sum(a==b for a,b in zip(orig_title,clean(title)))<max(2,len(title)-1):return
    # 前后正文至少一边有直接锚点，且与检测到的竖划同栏。
    before=[u[z] for z in range(max(0,start-7),start) if u[z]!=None and v[u[z]]==orig[z]]
    after=[u[z] for z in range(start+length,min(len(u),start+length+7)) if u[z]!=None and v[u[z]]==orig[z]]
    if len(before)+len(after)<6:return
    choices=[]
    for n in set(loc[q][0] for q in before[-2:]+after[:2]):
        if n not in vl or abs(n-number(x))>1:continue
        groups=dash_groups(k,n)
        for side,centers in groups:
            if len(centers)!=length:continue
            y=centers[i-start]
            if n!=number(x) or abs(x['y']-y)>12:continue
            if x['side']!='m' and x['side']!=side:continue
            choices.append((n,side,y))
    if len(choices)!=1:return
    n,side,y=choices[0]
    x.update(page=n//14+1,col=n%14+1,side=side,y=y,h=7,quality='字位较稳',vl_detail=vl[n])
    x.pop('vl',None)
    resolve(x,'竖划与题头相合',f'影印检出连续 {length} 道竖划，题头「{title}」的对应字与四库本相合。')

def process_group(tab,items,k,vl,raw):
    src=source[tab]
    if hashlib.sha256(raw.encode()).hexdigest()!=src['hash']:raise ValueError('工作台已变更 '+tab)
    if k=='intro':
        for row in items:
            if row['page'] and number(row) in vl:
                row['vl_detail']=vl[number(row)]
                row['audit']='卷首序文'
        return
    plain=text(raw);orig=clean(plain)
    ids=[i for i,c in enumerate(plain) if c=='防']
    assert len(ids)==len(items)
    target=dict(zip(ids,items))
    # 用原稿而非参校本拟字决定整卷最佳对齐。
    if k=='hj-004':orig=orig[:len(text(raw[:raw.index('　　恤刑')]))]
    raw_v,loc,ctc,xy=streams(k,vl)
    v=clean(raw_v)
    u,ok=align(orig,v)
    ix=next(j for j,b in enumerate(books,1) if b['文件']==k+'.pdf')
    bars=bars_lookup(ix,raw,orig) if any(x['ref']=='丨' for x in items) else {}
    for i,x in target.items():
        if i>=len(orig) or not x['page'] or number(x) not in vl:continue
        origin=number(x)
        x['vl_detail']=vl[origin]
        x['audit']='未可靠对齐'
        if x['ref']=='丨' and i in bars and not x.get('legacy'):
            check_bars(x,k,i,bars[i],u,v,vl,loc,orig)
            if x['state']!='待核':continue
        best=locate(x,orig,i,v,u,loc,vl)
        if not best:continue
        n,j,c,confirmed,anchors=best
        x['vl']=c
        x['anchors']=anchors
        x['vl_detail']=quick(vl[n],j,10)
        x['audit']='仅供参照'
        if not confirmed:
            l,r,ln,rn,margin,direct=anchors
            if not (x['ref'] and x['ref']!='丨' and norm(c)==norm(x['c']) and direct and
                    ((min(l,r)>=3 and l+r>=10 and ln+rn>=3 and margin>1.5)
                    or (max(l,r)>=7 and max(ln,rn)==3 and (margin>=1 or norm(x['ocr'])==norm(c))))):continue
        x['audit']='整栏定位'
        mapped=xy.get((n,j))
        if not x.get('legacy') and (mapped or n!=origin):
            x.update(page=n//14+1,col=n%14+1)
            if mapped:
                side,y=mapped
                x.update(side=side,y=y,h=10,quality='字位较稳')
            else:
                x.update(side='m',y=round(100*(j+.5)/len(vl[n]),1),h=22,quality='请核页栏')
        if x.get('legacy'):continue
        base=x['c']
        isbar=x['ref']=='丨'
        if isbar and i in bars:
            title,at,start,length,head=bars[i]
            picked=title[at]
            x['heading']=title
            if norm(picked)!=norm(base):continue
            if norm(c)==norm(base) and base:
                resolve(x,'题头与实字','四库本以竖划承「'+title+'」，影印整栏实字与还原候选相合。')
            elif c in '一丨亅卜' and head is not None and head+at<len(u):
                ptr=u[head+at]
                if ptr is None or v[ptr]!=norm(base) or not base:continue
                block=[u[m] for m in range(start,start+length) if 0<=m<len(u)]
                if len(block)!=length or any(j is None or raw_v[j] not in '一丨卜亅' for j in block):continue
                if length==1 and raw_v[block[0]]=='一':continue
                if head+len(title)>len(u):continue
                orig_title=''.join(v[u[z]] if u[z] is not None else '?' for z in range(head,head+len(title)))
                if orig_title!=clean(title):continue
                resolve(x,'题头回指','影印题头与四库本「'+title+'」相合，正文连续竖划按题头顺序还原。')
            continue
        if isbar:continue
        if (base=='㬰' and c=='臾' and re.search('[須湏]〔㬰〕',x['word'])):
            change(x,'臾')
            resolve(x,'整栏与词义相合','影印整栏读作臾，前字为須或湏，合读「須臾」。')
        elif base=='㩁' and c=='搉' and re.search('〔㩁〕(貨務|茶|油|取茶)',x['word']):
            resolve(x,'整栏与词义相合','影印整栏读作搉，结合专卖语境，按四库本拟录㩁。')
        elif base and x['ref'] and norm(base)==norm(c):
            resolve(x,'整栏与四库相合','直读影印整栏与四库本相合。' if c==base else '影印整栏读作「'+c+'」，与拟字「'+base+'」按异体或繁简归并。')
        elif not x['ref'] and base and norm(base)==norm(c) and x['ocr'] and norm(x['ocr'])==norm(c):
            resolve(x,'两次影印相合','四库本未可靠对齐。两次独立识别读法相合，请据原图核验。')
        elif x['state']=='待核' and x['ocr'] and norm(x['ocr'])==norm(c) and c not in '一丨卜亅' and c!=base:
            x['audit']='两读与四库相异'
            x['why']='两次影印识别均指向「'+c+'」，与四库候选有别。请核字形和版本异文。'
        elif x['state']=='待核':
            x['audit']='异读待核'
        elif base and norm(c)!=norm(base):
            x['audit']='新旧异读'

def change(x,c):
    if c==x['c']:return
    x.setdefault('before',x['c'])
    x.update(c=c,code=f'U+{ord(c):04X}',word=re.sub('〔.〕','〔'+c+'〕',x['word']))

def resolve(x,how,why):
    if not x['c'] or x['c']=='丨':return
    if x.get('vl') and norm(x['vl'])==norm(x['c']) and not x.get('legacy') and x['c'] in EXTRA:
        change(x,EXTRA[x['c']])
        why='影印整栏读作「'+x['vl']+'」，四库本作「'+x['ref']+'」，拟按通行字「'+x['c']+'」录。' if x['ref'] and x['ref']!='丨' else why
    x.update(audit=how,why=why,state='保留' if x['c']=='防' else '建议改')

def run(partial=False):
    global source
    book=read(WORK/'上一轮.json')
    source=book['src']
    vl=loadvl(partial)
    groups=defaultdict(list)
    for x in book['rows']:
        x['first']=x['state']
        groups[x['tab']].append(x)
    db=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)
    db.execute('BEGIN')
    for tab,items in groups.items():
        k=source[tab]['file'][:-4]
        if k not in vl:continue
        raw=db.execute("SELECT content FROM research_units WHERE id=?",(source[tab]['unit'],)).fetchone()[0]
        process_group(tab,items,k,vl[k],raw)
        for x in items:
            if x.get('alternate') and number(x) in vl.get(x['alternate'],{}):
                x.update(vl_detail=vl[x['alternate']][number(x)],audit='异卷参校')
    db.close()
    rows=book['rows']
    checks=read(BASE/'影印抽核.json')
    for x in rows:
        item=checks.get(x['key'])
        if item and 'vl_detail' in x:
            assert x['ctx']==item['ctx'] and not x.get('legacy') and x['first']=='待核'
            change(x,item['c'])
            if 'y' in item:x.update(y=item['y'],side=item['side'])
            x.update(state='建议改',audit='看图复核',why=item['why'])
        elif x['page'] and x.get('vl_detail')=='':
            x.update(audit='空栏待定位',why='当前影印栏为空，未找到对应正文。请先查前后页，勿直接采用拟字。',quality='请核页栏',state='待核')
        elif x.get('audit')=='新旧异读':
            x['why']='本次整栏读作「'+x['vl']+'」，与上轮不同。暂保留上轮建议，请对照原图。'+x['why']
    print('done',sum(map(len,vl.values())), Counter(x['state'] for x in rows))
    print(Counter(x.get('audit') for x in rows if x['first']=='待核'))
    print(Counter(x.get('audit') for x in rows if x['first']!='待核'))
    dst=WORK/('中间.json' if partial else '复读.json')
    dst.write_text(json.dumps(book,ensure_ascii=False),'utf8')
if __name__=='__main__':run('--partial' in sys.argv)
