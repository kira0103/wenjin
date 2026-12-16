"""通用 P1。仅以本卷影印、OCR 读数和通用 P0 为输入。"""
import re
from collections import defaultdict,Counter
from copy import deepcopy
import numpy as np
import cv2
from 字位判定 import FORM_SETS
from 通用复核 import OUT,CACHE,key,read,save,samples,positions,evidence,reading,load_views,digest,norm,load
from 重文还原 import expand

def name(col):
    return 'p%02d-c%02d'%(col['page'],col['column'])


def strokes(im):
    """测量小字行内孤立的竖笔。长竖笔可包含几道相连的重文划。"""
    ink=(cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)<139).astype('uint8')
    w=ink.shape[1]
    result=[]
    for x,y,a,b,n in cv2.connectedComponentsWithStats(ink,8)[2][1:]:
        center=x+a/2
        if not .22*w<=b<=3*w or a>min(.14*w,b*.44) or n<1.45*b:continue
        if min(abs(center/w-z) for z in (.25,.75))>.123:continue
        other=ink[y:y+b,max(0,int(center-w*.17)):int(center+w*.17)].sum()-float(n)
        if other>b*.8:continue
        result.append((float(center),int(y),int(y+b)))
    return result


def visual_runs(p,folder):
    runs=[]
    for col in p['columns']:
        code=name(col)
        im=load(folder/'原图'/(code+'.png'))
        w=im.shape[1]
        locs=strokes(im)
        zones=p['zones'][code]
        # 估计小字行距为栏宽的 0.44 倍，大字约为 0.70 倍。
        length=sum((b-a)/(.70 if wide else .44) for l,a,r,b,wide in zones)
        prev=0
        for l,a,r,b,wide in zones:
            if wide:
                prev+=(b-a)/.70
                continue
            pieces=[]
            for x,t,y in sorted(locs,key=lambda z:z[1]):
                if not (l<x<r and a<=(t+y)/2<b):continue
                if pieces and t-pieces[-1][1]<.195*w:
                    pieces[-1][1]=y
                else:pieces.append([t,y])
            for t,y in pieces:
                count=max(1,round((y-t+.06*w)/(.44*w)))
                loc=col['start']+(prev+(t-a)/.44)/length*(col['end']-col['start'])
                runs.append((round(loc,2),count,code))
            prev+=(b-a)/.44
    return runs


def sources(k,views):
    old=read(CACHE/k/'校栏分区.json')
    lines={}
    for mode in ['1.8原栏','1.6原栏','1.8校栏','通古校栏','通古校半叶','通古半叶','通古折栏']:
        if mode in views:
            lines[mode]=list(views[mode].values())
            continue
        lines[mode]=[]
        import hashlib
        for n in old:
            r=read(CACHE/k/mode/(n+'.json'))
            image=(CACHE/k/'折栏' if mode.endswith('折栏') else OUT/k/'原图')/(n+'.png')
            if hashlib.sha256(image.read_bytes()).hexdigest()!=r['sha']:raise ValueError('需要重读 '+mode+n)
            lines[mode].append(r['text'])
    return lines


def boundaries(p,src):
    text=p['text']
    real=[i for i,ch in enumerate(p['combined']) if ch!='|']+[len(text)]
    bare=p['combined'].replace('|','')
    spans=defaultdict(set)
    for kind in ['1.8原栏','1.6原栏','1.8校栏']:
        parts=[reading(line).replace('|','') for chunk in src[kind] for line in chunk.splitlines()]
        idx=positions(''.join(parts),bare)
        z=0
        for part in parts:
            a=idx[z]
            z+=len(part)
            b=idx[z]
            if b>a and 2<=len(part)<=9 and b-a==len(part) and norm(part)==norm(bare[a:b]) and real[b-1]-real[a]==b-a-1:
                spans[real[a],real[b-1]+1].add(kind)
    return spans


def find_heads(p,original,spans):
    s=p['text']
    raw=p['combined']
    seeds=defaultdict(set)
    def add(a,b,kind):
        if 2<=b-a<=9 and '|' not in raw[a:b] and s[a:b].isalpha():
            seeds[a,b].add(kind)
    for h in p['headings']:
        add(h['start'],h['end'],'校')
    idx=positions(original['text'],s)
    for h in original['headings']:
        a,b=idx[h['start']],idx[h['end']-1]+1
        if norm(s[a:b])==norm(h['title']):add(a,b,'初')
    for (a,b),kinds in spans.items():
        if any(x['start']<b and x['end']>a for x in p['headings']) or len(kinds)>=2:
            add(a,b,'行')
    for col in p['columns']:
        zones=p['zones'][name(col)]
        weights=[(b-t)/(r-l)*(1.27 if wide else 1) for l,t,r,b,wide in zones]
        for j,(l,t,r,y,wide) in enumerate(zones):
            if not wide:continue
            approx=col['start']+sum(weights[:j])/sum(weights)*(col['end']-col['start'])
            length=(y-t)/(r-l)/.70
            for (a,b),kinds in spans.items():
                if (len(kinds)>=2 and abs(approx-a)<3 and abs(length-(b-a))<1 and
                        not any(c<b and d>a and '校' in tags for (c,d),tags in seeds.items())):
                    add(a,b,'版')
    for (a,b),kinds in list(seeds.items()):
        for label in ('樂府','詩集','事類','文集'):
            if s[a:b].startswith(label):add(a+len(label),b,'栏题')
    return seeds


def resources(v):
    k=key(v)
    folder=OUT/k/'通用P0'
    p=read(folder/'冻结识别.json')
    base=read(OUT/k/'冻结识别.json')
    views,geometry,hashes=load_views(k)
    if p['inputs']!=hashes or p['volume']!=v or p['zones']!=geometry or p['source']!=digest(base['text']) or p['sha256']!=digest(p['text']):
        raise ValueError('请先更新通用 P0 读数 '+k)
    src=sources(k,views)
    spans=boundaries(p,src)
    heads=find_heads(p,base,spans)
    runs=visual_runs(p,folder)
    return p,src,heads,runs

def breaks(p,src):
    cuts=Counter()
    for kind in ('1.8校栏','1.8原栏','1.6原栏'):
        lines=[reading(line).replace('|','') for chunk in src[kind] for line in chunk.splitlines()]
        idx=positions(''.join(lines),p['combined'])
        z=0
        found=set()
        for line in lines:
            z+=len(line)
            if line:found.add(idx[z])
        cuts.update(found)
    return cuts


def repeat_edits(p,heads,runs,cuts):
    s=p['text']
    events=p['events']
    edits={}
    def put(e,value,title,why):
        a,b=e['out_start'],e['out_end']
        if s[a:b]==value:return
        edits[a]=dict(start=a,end=b,before=s[a:b],after=value,heading=title,reason=why)
    def seen(i,n,dist=3.5):
        return any(abs(x-i)<=dist and size==n for x,size,_ in runs)
    # 大字候选只允许有大字定位、原分栏题头、或校栏大字附近另有换行支持。
    strong={(a,b) for (a,b),votes in heads.items() if votes!={'行'}}
    anchors=set(strong)
    for a,b in heads:
        if any(c<=a<b<=d and (b==d or a==c) for c,d in strong):
            anchors.add((a,b))
    def recent(i):
        pool=[(a,b) for a,b in anchors if i-85<=a<b<=i and s[a:b] not in ('詩集','樂府','事類','文集')]
        if not pool:return []
        pool=[(a,b) for a,b in pool if not (heads[a,b]=={'初'} and any(y==a and '校' in heads[x,y] for x,y in pool))]
        if not pool:return []
        end=max(b for _,b in pool)
        return [(a,b) for a,b in sorted(pool) if b==end]
    def compatible(i,n):
        pool=[(a,b) for a,b in recent(i) if b-a==n]
        if not pool:return ''
        a,b=pool[0]
        if heads[a,b]=={'行'} and not any(b==d and (c,d) in strong and c<a and d-c>=5 for c,d in strong):return ''
        return s[a:b]
    # 先校验成组省写，同一个题头可在相邻引文里重复使用。
    taken=set()
    for idx,e in enumerate(events):
        i=e['out_start']
        if i in taken:continue
        group=[e]
        for nxt in events[idx+1:idx+4]:
            j=nxt['out_start']
            gap=j-group[-1]['out_end']
            if gap>6 or any(i<a<b<=j for a,b in strong):break
            group.append(nxt)
        for size in range(len(group),1,-1):
            batch=group[:size]
            counts=[x['count'] for x in batch]
            visual=[min(((abs(x-z['out_start']),n) for x,n,_ in runs if abs(x-z['out_start'])<1.65),default=(9,0))[1] for z in batch]
            title=compatible(i,sum(counts))
            if all(visual) and counts!=visual and compatible(i,sum(visual)) and all(
                    z['count']==n or z['support'].count(n)>=1 or z['support'][0]==0 for z,n in zip(batch,visual)):
                title=compatible(i,sum(visual))
                counts=visual
            if not title:continue
            if len(title)==2 and any(edits.get(x['out_start'],x)['heading']==title for x in events[max(0,idx-2):idx]):continue
            if not any('|' in x['after'] for x in batch):
                # 已展开的连续两组必须有独立的笔画长度支持。
                if len(batch)>2 or not all(seen(x['out_start'],n,2) for x,n in zip(batch,counts)):continue
                if not all(x['after'] in title or x['heading'].endswith(title) for x in batch):continue
            if not all(sum(n==r for n in x['support'])>=2 or seen(x['out_start'],r) for x,r in zip(batch,counts)):continue
            for x,val in zip(batch,expand(title,counts)):
                put(x,val,title,'分组按同一题头顺次取字')
                taken.add(x['out_start'])
            break
    for idx,e in enumerate(events):
        i,j=e['out_start'],e['out_end']
        if i in taken:continue
        count=e['count']
        pending=e['state']=='待核'
        votes=Counter(e['support'])
        # 末字实刻，前面只省写了题头前半，不能多补一次末字。
        if (not pending and count>=3 and votes[count-1]>=3 and seen(i,count-1,2)
                and s[j:j+1]==s[j-1] and any(s[a:b]==e['after'] for a,b in strong if i-40<a<b<=i)):
            put(e,e['after'][:-1],e['after'],'末字实刻，省写少一划')
            continue
        choices=[]
        for a,b in recent(i):
            n=b-a
            title=s[a:b]
            marks=seen(i,n,4.5)
            if n>7 or heads[a,b]=={'行'}:continue
            if any(a<z['out_start']<i and edits.get(z['out_start'],z)['heading']==title and n<=3 and not
                   (z['out_start'] in edits and edits[z['out_start']]['after']==title and i-z['out_start']<=7 and seen(i,n,2)) for z in events):continue
            if not pending and count>n:continue
            if not pending:
                if count==n or not ((marks and (votes[n]>=1 or n>=count+2)) or
                         (votes[n]>=2 and seen(i,n-1) and len(heads[a,b])>=2)):continue
                if any(x['out_start']!=i and abs(x['out_start']-i)<6 for x in events):continue
                if e['heading']==title and count<n and any(x!=e and x['heading']==title and abs(x['out_start']-i)<24 for x in events):continue
                if count>n and not e['after'].endswith(title):continue
            elif not (marks or votes[n]>=2 or (n==count+1 and votes[count]>=2 and len(heads[a,b])>=2)):continue
            if pending and n==count+1 and seen(i,count,1.5) and not marks and s[j:j+1]=='之':continue
            if n<count and not marks:continue
            if n>count and marks and not seen(i,n,2) and seen(i,count,1):continue
            if n>count and not marks and not votes[n] and any(
                    x['out_start']!=i and abs(x['out_start']-i)<8 for x in events):continue
            if n>count and not marks and not votes[n] and s[j:j+1]==title[-1]:continue
            if any(b<=x['out_start']<i and x['heading']==title for x in events) and not marks:continue
            choices.append((4*marks+votes[n]+len(heads[a,b]),title))
        if choices:
            title=max(choices)[1]
            put(e,title,title,'按影印划数校正整组' if seen(i,len(title),4.5) else '两版题头与读数互证')
            continue
        # 省写只覆盖题头一部分时，要求另一半就在上下文。
        if pending:
            for a,b in recent(i):
                title=s[a:b]
                if count>=len(title) or votes[count]<2 or heads[a,b]=={'行'}:continue
                if title[count:] in s[j:j+len(title)+2] and len(title)-count>=2:
                    put(e,title[:count],title,'题头后半已见于下文')
                    break
                if title[:-count] in s[max(b,i-len(title)-2):i] and len(title)-count>=2:
                    put(e,title[-count:],title,'题头前半已见于上文')
                    break
    # 校栏读数漏掉整组时，定位两份以上按原图分行的相同断点。
    for x,n,code in runs:
        if n<3 or n>8 or any(e['out_start']-5<=x<=e['out_end']+2 for e in events):continue
        slots=[]
        for i in range(max(1,int(x)-3),min(len(s),int(x)+5)):
            if cuts[i]<2:continue
            title=compatible(i,n)
            if not title or title in s[i-n:i+n] or any(a<i<b for a,b in strong):continue
            if not any(b-a==n and b<=i and s[a:b]==title and len(heads[a,b])>1 for a,b in recent(i)):continue
            slots.append((abs(x-i),i,title))
        best=[z for z in slots if cuts[z[1]]==3]
        if len(slots)==1 or len(best)==1:
            _,i,title=(best or slots)[0]
            put(dict(out_start=i,out_end=i),title,title,'原图连续竖划与多版断行补整组')
    return edits

def local_checks(p,src,heads,runs,edits):
    s=p['text']
    ev=p['events']
    lines=Counter()
    for mode in ('1.8原栏','1.8校栏','1.6原栏'):
        lines.update({reading(line) for chunk in src[mode] for line in chunk.splitlines()})
    for idx,e in enumerate(ev):
        i,j=e['out_start'],e['out_end']
        n=j-i
        if i in edits or e['state']!='待核':continue
        def replace(title,value,why):
            edits[i]=dict(start=i,end=j,before=s[i:j],after=value,heading=title,reason=why)
        # 同一栏题头换行后紧跟整组省写，末划可能被分入下一版区。
        title=s[i-n-1:i]
        if n>=3 and lines[title]>=2 and any(abs(x-i)<2 and c>=n for x,c,_ in runs) and not any(
                b==i-len(title) and '校' in kinds for (a,b),kinds in heads.items()):
            replace(title,title,'双栏读数同题，紧邻整组省写')
            continue
        candidates=[(a,b) for (a,b),kinds in heads.items() if 0<=i-b<=40 and b-a==n+1 and '初' in kinds and
                    (a in {x for x,y in heads if (y,b) in heads} or '校' in kinds)]
        if n>=3 and candidates and any(abs(x-i)<1.5 and c==n for x,c,_ in runs):
            a,b=max(candidates)
            if s[j:j+1]=='之' and s[b-1]=='為':
                replace(s[a:b],s[a:b-1],'按实见划数保留下文代词')
            elif any((a,mid) in heads and (mid,b) in heads for mid in range(a+1,b)):
                replace(s[a:b],s[a:b],'两栏分行与跨栏题头互证')
    # 题头前半曾在引文中展开，后半分两处使用，且各处均有原图短划。
    for first,second,third in zip(ev,ev[1:],ev[2:]):
        a,b,c=[x['out_start'] for x in (first,second,third)]
        n=first['count']
        title=s[a-2*n:a]
        if (n<2 or b-a>50 or c-b>4 or second['count']+third['count']!=n or
            any(x['state']!='待核' or x['out_start'] not in edits for x in (first,second,third))):continue
        if not all(edits[x]['heading']==title[:n] for x in (a,b,c)):continue
        if not all(any(abs(x-z['out_start'])<1.6 and size==z['count'] for x,size,_ in runs) for z in (first,second,third)):continue
        for x,val in zip((a,b,c),expand(title,[n,second['count'],third['count']])):
            edits[x].update(heading=title,after=val,reason='紧邻题头分次展开，防止重复取首字')


def word_checks(p,views,src):
    # 卷内独立大字重复读出，且另有正文和至少两份读数能确定完整写法。
    titles=defaultdict(set)
    for code,value in views['1.8大字'].items():
        for line in value.splitlines():
            term=reading(line)
            if 2<=len(term)<=5 and term.isalpha():titles[term].add(code)
    s=p['combined']
    votes={kind:evidence(s,''.join(reading(x) for x in src[kind]))[0] for kind in
           ('通古校栏','通古校半叶','通古半叶','通古折栏','1.8校栏','1.8原栏','1.6原栏')}
    out={}
    for word,crops in sorted(titles.items(),key=lambda z:-len(z[0])):
        if len(crops)<2 or word not in s or word in ('事類','文集','詩集','樂府','歷代沿革','格物總論'):continue
        n=len(word)
        def reads(i):return [''.join(row[i:i+n]) for row in votes.values()]
        anchors=[m.start() for m in re.finditer(word,s)]
        if not any(word in ''.join(reading(x) for x in src[t]) for t in votes):continue
        aliases={word}
        for a in anchors:
            for z,count in Counter(reads(a)).items():
                if count>=2 and len(z)==n and z.isalpha() and sum(x!=y for x,y in zip(z,word))==1:
                    aliases.add(z)
        for i,ch in enumerate(s):
            if s[i:i+n]==word or not s[i:i+n].isalpha() or i+n>len(s):continue
            if not any(v[i] in {a[0] for a in aliases} for v in votes.values()):continue
            actual=reads(i)
            witnesses=[t for t,z in zip(votes,actual) if z in aliases]
            if len(witnesses)<2 or not (word in actual or len(witnesses)>=3 or ch==word[0] or
                   (actual[0].startswith(word[0]) and actual[3].endswith(word[-1]))):continue
            if any(x<i+n and i<r['end'] for x,r in out.items()):continue
            out[i]=dict(start=i,end=i+n,before=s[i:i+n],after=word,reason='同卷大字与局部读数互证',
                crops=sorted(crops),anchors=anchors,views=witnesses,readings=actual)
    return out

def framed(im,n):
    """找出小框题，用框内字作为整词模板，排除框线。"""
    w=im.shape[1]
    ink=(im.mean(2)<150).astype('uint8')
    connected=cv2.morphologyEx(ink,cv2.MORPH_CLOSE,np.ones((5,5),np.uint8))
    for x,y,a,b,_ in cv2.connectedComponentsWithStats(connected,8)[2][1:]:
        if .44*w<a<.74*w and .47*w*n<b<.68*w*n and .82<n*a/b<1.16:
            yield ink[y+int(.15*a):y+b-int(.19*a),x+int(.13*a):x+int(.87*a)]


def similarity(im,template,cx,cy):
    # 框内小字与双行释文、整栏大字的相对字号不同。
    ink=cv2.GaussianBlur((im.mean(2)<150).astype('float32'),(5,5),1.3)
    best=(-1,None)
    for width in (.35,.40,.44,.72,.82):
        for ratio in (1.92,2.23,2.48):
            w=round(width*im.shape[1])
            h=round(ratio*w)
            if h>len(ink):continue
            t=cv2.resize(template.astype('float32'),(w,h),interpolation=cv2.INTER_AREA)
            t=cv2.GaussianBlur(t,(5,5),1.3)
            scores=cv2.matchTemplate(ink,t,cv2.TM_CCOEFF_NORMED)
            ys,xs=np.ogrid[:scores.shape[0],:scores.shape[1]]
            scores[(abs(ys+h*.3-cy)>im.shape[1]*1.6)|(abs(xs+w*.5-cx)>im.shape[1]*.32)]=-1
            scores[cv2.matchTemplate(ink,np.ones_like(t),cv2.TM_CCORR)<w*h*.10]=-1
            _,score,_,(x,y)=cv2.minMaxLoc(scores)
            if score>best[0]:best=(round(score,4),[x,y,w,h])
    return best


def shape_scores(p,words,folder):
    templates={}
    for pos,item in words.items():
        if len(item['after'])!=2:continue
        col=next(c for c in p['columns'] if c['start']<=pos<c['end'])
        code=name(col)
        if pos+2>col['end']:continue
        zones=p['zones'][code]
        lengths=[(b-t)/(r-l) for l,t,r,b,_ in zones]
        u=sum(lengths)*(pos-col['start']+.5)/(col['end']-col['start'])
        for (l,t,r,b,_),length in zip(zones,lengths):
            if u<=length:break
            u-=length
        cx,cy=(l+r)/2,t+u*(r-l)
        im_target=load(folder/'原图'/(code+'.png'))
        scans=[]
        for crop in item['crops']:
            source=crop.split('-z')[0]
            if source==code:continue
            if crop not in templates:
                im=load(folder/'原图'/(source+'.png'))
                _,top,_,bottom,_=p['zones'][source][int(crop.split('-z')[1])]
                templates[crop]=list(framed(im[top:bottom],2))
            for t in templates[crop]:
                score,rect=similarity(im_target,t,cx,cy)
                scans.append((score,source,rect))
        if scans:item['shape']=max(scans)

def cross_poem(p,edits,src):
    """同一跨栏题头下两首押尾诗。只有断在题头中间且两处均对上句长才回收远处的旧题。"""
    s=p['text']
    bounds={c['start'] for c in p['columns']}
    for first,last in zip(p['events'],p['events'][1:]):
        if not (first['state']==last['state']=='已有展开' and first['after']==last['after']):continue
        i,j=first['out_start'],last['out_start']
        n=first['count']
        if n!=2 or j-i>100 or first['after'] in s[max(0,i-100):i]:continue
        if any(e['support'].count(n)<3 or e['out_start'] in edits for e in (first,last)):continue
        choices=[]
        for meter in (5,7):
            a=i-2*meter
            if a+1 not in bounds or a<0:continue
            title=s[a:a+n]
            # 前一首四句，署名二至四字，后一首四句或八句。
            if not any(2<=j-a-lines*meter2-4*meter<=4 for lines in (4,8) for meter2 in (5,7)):continue
            if sum(title in ''.join(reading(x) for x in rows) for rows in src.values())>=2:
                choices.append(title)
        if len(choices)==1:
            for e in (first,last):
                a=e['out_start']
                edits[a]=dict(start=a,end=a+n,before=e['after'],after=choices[0],heading=choices[0],
                              reason='跨栏题头与两首诗的句长互证')


def rebuild(p,edits):
    """所有编辑定位在同一版原文。同步更新符号、题头和栏界，不让后续字位漂移。"""
    old=p['text']
    items=sorted(edits.values(),key=lambda z:z['start'])
    events={x['out_start']:deepcopy(x) for x in p['events']}
    raw=[]
    out=[]
    left=0
    for x in items:
        i,j=x['start'],x['end']
        assert left<=i<=j<=len(old) and old[i:j]==x['before']
        val=x['after']
        raw.extend(p['combined'][left:i])
        out.extend(old[left:i])
        x['new_start']=len(out)
        if x.get('literal'):
            del events[i]
            raw.extend(val)
        elif 'heading' in x:
            tail=x.get('literal_tail','')
            piece=val.removesuffix(tail)
            assert piece in x['heading'] and piece and val.isalpha()
            symbol='|'*len(piece)
            e=events.setdefault(i,dict(out_start=i,out_end=i,kind='竖划',prior='',support=[],ink=len(val)))
            assert e['out_end']==j
            e.update(after=piece,heading=x['heading'],symbol=symbol,before=symbol,count=len(piece),state='已还原',
                     prior=x['before'],reason=x['reason'],context=old[max(0,i-6):i]+'·'+old[j:j+6])
            raw.extend(symbol+tail)
        else:
            assert '|' not in p['combined'][i:j] and j-i==len(val)
            raw.extend(val)
        out.extend(val)
        left=j
    raw.extend(p['combined'][left:])
    out.extend(old[left:])
    final=''.join(out)
    def boundary(pos,after=False):
        delta=0
        for x in items:
            a,b=x['start'],x['end']
            if pos<a or pos==a and not after:break
            if a<pos<b:return a+delta+min(pos-a,len(x['after']))
            if b<=pos:delta+=len(x['after'])-(b-a)
        return pos+delta
    new=deepcopy(p)
    for c in new['columns']:
        c['start'],c['end']=boundary(c['start']),boundary(c['end'])
    new['columns'][-1]['end']=len(final)
    for h in new['headings']:
        h['start'],h['end']=boundary(h['start'],True),boundary(h['end'])
        h['title']=final[h['start']:h['end']]
    new['headings']=[h for h in new['headings'] if h['title'] and '|' not in raw[h['start']:h['end']]]
    new['events']=[]
    for a,e in sorted(events.items()):
        b=boundary(a)
        e.update(out_start=b,out_end=b+e['count'])
        assert final[b:b+e['count']]==e['after']
        new['events'].append(e)
    assert len(raw)==len(final) and sum(x['count'] for x in new['events'])==raw.count('|')
    new.update(combined=''.join(raw),text=final,before=final,sha256=digest(final),source=digest(old),
               stage='通用P1',updates=items)
    return new


def cross_heads(p,heads,views,src):
    # 题头断在两栏之间，独立大字与半叶读数共同支持某一个字。
    s=p['combined']
    half=evidence(s,''.join(reading(x) for x in src['通古校半叶']))[0]
    for col in p['columns']:
        a=col['start']
        if not any(start<a<end and '初' in tags for (start,end),tags in heads.items()):continue
        crop=name(col)+'-z00'
        title=reading(views['1.8大字'].get(crop,''))
        current=s[a:a+len(title)]
        if not title.isalpha() or len(title)<2 or len(current)!=len(title) or '|' in current:continue
        mismatch=[j for j,(c,d) in enumerate(zip(title,current)) if c!=d]
        if all(any(title[j] in g and current[j] in g for g in FORM_SETS) for j in mismatch):continue
        if len(mismatch)==1 and half[a+mismatch[0]]==title[mismatch[0]]:
            yield a,dict(start=a,end=a+len(title),before=current,after=title,crops=[crop],
                         views=['独立大字','通古校半叶'],reason='跨栏大字与半叶读数互证')


def boxed(p,views,runs,folder,edits):
    s=p['text']
    for e in p['events']:
        if e['state']!='待核':continue
        i,j=e['out_start'],e['out_end']
        col=next(c for c in p['columns'] if c['start']<=i<c['end'])
        code=name(col)
        a=col['start']
        n=j-i
        ink=any(abs(x-i)<2 and size==n for x,size,_ in runs)
        crop=views['1.8大字'].get(code+'-z00','')
        title=reading(crop)
        def put(t,val,reason):
            edits[i]=dict(start=i,end=j,before=s[i:j],after=val,heading=t,reason=reason)
        if i not in edits and n>=3 and i>n and title.endswith(s[i-n-1:i]) and any(
                abs(x-i)<2 and size==n+1 for x,size,_ in runs):
            put(s[i-n-1:i],s[i-n-1:i],'大字末段与紧随划数相同')
        if not ink or not title or n>2 or not list(framed(load(folder/'原图'/(code+'.png'))[:200],2)):continue
        # 框题可单独复现，后接的大字可省写前几字。
        for start in (a,a-1):
            if start<0:continue
            part=s[start:start+n]
            if not part.isalpha():continue
            if i not in edits and s[i-1:i]==s[start:start+1] and n==2 and s[start:start+len(title)]==title and len(title)>=4:
                put(title,title[1:3],'框题首字已经实刻，接取后两字')
                break
            if n==2 and title.startswith(part) and len(title)>n and s[start:start+len(title)]==title:
                if i not in edits:put(title,part,'框内词头与两道竖划互证')
                break
            if n==1 and len(title)>=4 and s[start:start+len(title)]==title and i-start<=len(title)+3:
                put(title,title[0],'独立框题首字省写')
                break
            if n==1 and s[i-2:i]==s[start:start+2] and s[start+2:start+5]==title[-3:] and len(title)==5:
                put(s[start:start+5],s[start+2],'框题两字已实刻，接取后一个大字')
                break


def residuals(p,views,src,words,folder,edits):
    """只查仍未确定的符号。实字补段和题头展开保留不同来源。"""
    texts=[''.join(reading(x) for x in src[k]) for k in ('通古校栏','通古校半叶','通古半叶')]
    lines=[set(reading(line) for chunk in src[k] for line in chunk.splitlines()) for k in ('1.8原栏','1.8校栏')]
    s=p['text']
    for e in p['events']:
        i,j=e['out_start'],e['out_end']
        if i in edits or e['state']!='待核' or i<8 or len(s)-j<5:continue
        n=j-i
        col=next(c for c in p['columns'] if c['start']<=i<c['end'])
        code=name(col)
        ink=strokes(load(folder/'原图'/(code+'.png')))
        def put(after,reason,**extra):
            edits[i]=dict(start=i,end=j,before=e['after'],after=after,reason=reason,**extra)
        if not any(e['support'][1:]):
            # 前后三个实字共同定位，三份读数均为同一段实字，大字也能验证下一条的首字。
            pattern=re.escape(norm(s[i-3:i]))+r'([^|]{2,10}?)'+re.escape(norm(s[j:j+3]))
            spans=[[t[m.start(1):m.end(1)] for m in re.finditer(pattern,norm(t))] for t in texts]
            if len(spans[0])==1 and spans[0]==spans[1]==spans[2]:
                value=spans[0][0]
                if value.isalpha() and any(norm(value[-1]+s[j:j+3])==norm(reading(v)) for k,v in views['1.8大字'].items() if k.startswith(code+'-')):
                    put(value,'三份读数与下一大字互证，原处为实字',literal=True)
                    continue
        # 有框题省写之后紧接同词实刻，两者必须分别保留。
        for a,t in words.items():
            word=t['after']
            if not (i-75<=a<i and len(word)==n and 'readings' in t):continue
            if not any(h['start']==a and h['title'].startswith(word) for h in p['headings']):continue
            candidates={x for x in t['readings'] if len(x)==n and x.isalpha() and sum(c==d for c,d in zip(x,word))>=n-1}
            if any(all(s[i-2:i]+'|'*n+candidate+s[j:j+2] in text for text in texts) for candidate in candidates):
                put(word+word,'框题省写后紧接同词实刻',heading=word,literal_tail=word)
                break
        if i in edits:continue
        # 折至下一栏的短划可能被识为四划。要求前后栏均有笔迹，独立题头后紧接下一条。
        if i==col['start'] and n>=3 and p['columns'].index(col)>0:
            prev=p['columns'][p['columns'].index(col)-1]
            im=load(folder/'原图'/(name(prev)+'.png'))
            head=[h for h in p['headings'] if prev['start']<=h['start']<i]
            if head and any(y>len(im)-im.shape[1]*.8 for _,_,y in strokes(im)) and any(y<10 for _,y,_ in ink):
                title=head[-1]['title']
                if (len(title)==n-1 and title in head[-1]['source'] and all(title in z for z in lines)
                        and any(h['start']==j for h in p['headings'])):
                    put(title,'前栏末与后栏首同组，前后题头均已定位',heading=title)
        # 两份读数均把短题和后四字分行，通古可核末字，原图另有两划。
        if n==2 and e['support'].count(2)>=3 and len(ink)>=2 and all(s[i-4:i] in z for z in lines):
            title=s[i-6:i-4]
            if (all(any(len(line)==2 and line[0]==title[0] for line in z) for z in lines)
                    and all(s[i-5:i]+'||'+s[j] in t for t in texts)):
                put(title,'分行题头与实刻行末、两道竖划互证',heading=title)


def improve(p,src,heads,runs,views,folder):
    words=word_checks(p,views,src)
    shape_scores(p,words,folder)
    # 同卷字形只有文字信号弱时才决定是否放行。跨栏缺图时不伪造相似度。
    words={i:t for i,t in words.items() if len(t['views'])>=3 or t.get('shape',[-1])[0]>=.40}
    for i,t in cross_heads(p,heads,views,src):
        if not any(x<t['end'] and z['end']>i for x,z in words.items()):words[i]=t
    temp=rebuild(p,words)
    edits=repeat_edits(temp,heads,runs,breaks(p,src))
    local_checks(temp,src,heads,runs,edits)
    cross_poem(temp,edits,src)
    boxed(temp,views,runs,folder,edits)
    residuals(temp,views,src,words,folder,edits)
    assert not words.keys()&edits.keys()
    product=rebuild(p,words|edits)
    product['intermediate']=temp['text']
    product['extra_inputs']={mode:digest('\n'.join(src[mode])) for mode in ('1.8原栏','1.6原栏','通古折栏')}
    return product


def run(v):
    k=key(v)
    p,src,heads,runs=resources(v)
    folder=OUT/k/'通用P0'
    views={'1.8大字':{c:read(CACHE/k/'1.8大字'/(c+'.json'))['text'] for c in read(CACHE/k/'大字目录.json')}}
    result=improve(p,src,heads,runs,views,folder)
    dest=OUT/k/'通用P1'
    dest.mkdir(exist_ok=True)
    save(dest/'冻结识别.json',result)
    (dest/'OCR.txt').write_text(result['text'],encoding='utf8')
    print(k,len(result['updates']),'组调整，剩余竖划',result['text'].count('|'),flush=True)


if __name__=='__main__':
    for v in samples():run(v)
