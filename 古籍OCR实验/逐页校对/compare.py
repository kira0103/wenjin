"""以原文位置为准，长段异文、占位符、字形与可操作校勘建议分开。"""
from reading import *
from itertools import groupby
from collections import Counter
from bisect import bisect_left
from evidence import decisions

def manuscript(raw):
    offsets=[];titles={};skip=[]
    for m in re.finditer('[^\n]+',raw):
        line=m[0]
        if re.search('<子部[,，]',line):skip.append((m.start(),m.end()));continue
        head=re.match(r'^\s*([\u3400-\u9fff𠀀-𳑹]{1,9})[ 　\t]+(?=\S)',line)
        for i,ch in enumerate(line):
            if HAN.fullmatch(ch) or pua(ch) or ch in '□亅々〻':
                if head and i>=head.end():titles[len(offsets)]=head[1]
                offsets.append(m.start()+i)
    return ''.join(raw[i] for i in offsets),offsets,titles,skip

def blocks(a,b):
    ops=list(Levenshtein.opcodes(a,b))
    # 两个长等文串之间出现篇幅相差悬殊的段落，不能用单个碰巧相同的字强拉对齐。
    anchors=[-1]+[n for n,(tag,i,j,l,h) in enumerate(ops) if tag=='equal' and j-i>=5]+[len(ops)]
    for prev,n in zip(anchors,anchors[1:]):
        group=ops[prev+1:n]
        if group:
            i,j=group[0].src_start,group[-1].src_end
            l,h=group[0].dest_start,group[-1].dest_end
            if abs((j-i)-(h-l))>=65 and min(j-i,h-l)<max(j-i,h-l)*.48:
                yield 'gap',i,j,l,h
            else:
                for x in group:yield tuple(x)
        if n<len(ops):yield tuple(ops[n])

def boxes(pg,gl):
    """连续实字框可合并，绝不跨栏画一个大框。"""
    result=[]
    for z in gl:
        rect=region(pg,z.col,z.side,z.y,z.loc)
        if rect in result:continue
        x,y,w,h=rect
        if result:
            a,b,c,d=result[-1]
            if abs(a-x)<8 and abs(c-w)<5 and b<=y<=b+d+9:
                result[-1]=[min(a,x),b,max(a+c,x+w)-min(a,x),max(d,y+h-b)];continue
        result.append(rect)
    return result

def score(old,o,gl,edge,reference,exactref,heading,prev,prevO):
    # 高中低为证据等级，不用单个模型的输出概率充当定论。
    left,right=edge
    stable=left>=4 and right>=4
    seen=bool(gl) and all(t.vl and (not t.gpt or keytext(t.local)==keytext(t.ch)) for t in gl)
    agrees=bool(gl) and all(clean(t.ch)==clean(t.ctc) and t.score>=90 for t in gl)
    independent=exactref and reference and clean(o)==clean(reference) and '□' not in reference
    if (old and all(c in '丨亅' for c in old)) or (o and all(c in '丨亅' for c in o)):
        if heading and old and keytext(heading)==keytext(old) and o and set(o)<=set('丨亅'):
            return '题头复现','中','保留「'+old+'」','题头与稿中还原词一致，直读仅见竖划。竖划数量仍可核对原图。','ignore'
        return '占位','低','核对题头后展开竖划','竖划表示占位，不按实字计错。','ignore'
    if (len(old)==1 and o in ['二','々','〻','〃'] and prev and prevO
            and clean(prev)==clean(prevO)==clean(old)):
        return '重文','中','保留「'+old+'」','重文符号与前一实字及稿中复字相合。','ignore'
    if (heading and old and clean(old)==clean(heading) and (not o or all(c in '一丨亅' for c in o))):
        return '题头复现','低','保留「'+old+'」，核对竖划','稿中复现本条题头，整栏未读出实字。可能是占位，按符号列出。','review'
    if max(len(old),len(o))>=48:
        return ('稿缺长段' if len(o)>len(old) else '影印未对上','低','分段核对，暂缓增删','两端之间连续失配，可能有缺页、漏录或识别次序错误。','main')
    if set(reference)&set('丨亅') and o and set(o)<=set('一二丨亅'):
        return '疑似占位','低','保留原稿，核对题头','参校本作竖划，识读也可能来自竖划，暂不建议改作数字。','review'
    if not o:
        if exactref and not reference and stable and len(old)<=4:
            return '疑衍','中','核实后删「'+old+'」','前后文吻合，书影识读和参校本均不见此处稿字。仍需排除 OCR 漏识。','main'
        return '影印未读出','低','暂留原稿，核对邻字间是否有正文','可能是漏识、重文省写或版本增文，框只指向邻近位置。','review'
    if '□' in o or '�' in o or any(pua(c) for c in o) or len(o)>10 or len(old)>10:
        return '片段待核','低','暂留原稿，先核对整段','识读含缺字或失配范围较长，无法可靠给出逐字替换。','review'
    kind='疑脱' if not old else '缺字' if '□' in old else '异文'
    action=('补入' if not old else '改为')+'「'+o+'」'
    if any(t.gpt and (not t.local or keytext(t.local)!=keytext(t.ch)) for t in gl):
        return '两路分歧','低','暂留原稿，核对「'+o+'」','GPT 与本机识读不同或未逐字对齐，需凭原图判读。','review'
    if old+o in {'毋母','母毋','己已','已己','巳已','已巳','日曰','曰日','土士','士土','未末','末未'}:
        return '形近待核','低','暂留「'+old+'」，核对「'+o+'」','同一刻字易被两路同时误读，须结合笔画和上下文。','review'
    if stable and independent and seen and agrees and len(o)<=4:
        return kind,'高',action,'前后文稳定，整栏、小字行和四库参校本三者读法相合。','main'
    if stable and independent and (agrees or seen):
        return kind,'中','核对后'+action,'影印识读与四库参校本一致，前后文可对应。','main'
    if stable and seen and agrees and len(o)<=3 and old and exactref and clean(old)==clean(reference):
        return '版本待核','中','核实宋本「'+o+'」，考虑出校记','两路书影识读一致，四库参校本支持现稿。可能是版本差异或共同误识。','main'
    if stable and seen and agrees and len(o)<=3:
        return kind,'中','核对「'+o+'」，暂缓改稿','两路书影识读吻合，前后文可对齐。需核实形近字及版本差异。','review'
    if stable and exactref and old and clean(reference)==clean(old):
        return '疑似误识','低','暂留原稿，复核「'+o+'」','四库参校本与稿文相合，影印识读可能有误。','review'
    return kind,'低','暂留原稿，候选「'+o+'」','附近等文不足或两路识读缺乏互证，需看原页。','review'

def run(unit,seq,pages,curated):
    idx,k,title,rev,raw,uid=unit
    txt,off,head,skip=manuscript(raw)
    ref=encoded_ref(idx)[0];a=keytext(txt);z=keytext(ref)
    override=curated(k,raw,uid)
    kept=decisions(k,raw,uid)
    kept_gaps=decisions(k,raw,uid,insertions=True)
    # 特例只有在最新稿仍有同一断点时生效。
    def hole(g,at,why,kind='缺稿',rec='对照影印分段补录'):
        pg=pages[g];pg['memo']=why
        pg['issues'].append(dict(k=k,a=at,b=at,o=''.join(x.ch for x in seq if x.g==g),kind=kind,
            rec=rec,confidence='高',why=why,boxes=[],loc=0,tier='main'))
        pg['parts'].append([k,at,at])
    if k=='hj-003' and len(txt)<60 and '闕' in txt:
        for g in VOLS[k]:
            if pages[g]['type']=='正文':
                hole(g,raw.index('闕'),'点校稿仅标「闕」，本卷影印存正文。置信度针对缺稿事实。')
                if g==VOLS[k][0]:pages[g]['parts']=[[k,0,len(raw)]]
        return
    if k=='xj-049' and ('通判見徳' in txt or '通判見德' in txt):
        cut=off[clean(txt).index('通判见德')+2]
        omit={G[k,p] for p in range(14,19)}
        for g in omit:hole(g,cut,'稿中「通判」直连「見德」，影印两端之间另存五页。置信度针对缺段。')
        seq=[x for x in seq if x.g not in omit]
    if k=='hj-004' and '\n　　恤刑' in raw:
        stop=raw.index('\n　　恤刑')+1
        at=bisect_left(off,stop);txt=txt[:at];off=off[:at];a=a[:at]
        pg=pages[VOLS[k][-1]]
        pg['memo']='影印本卷止于「詔令」。稿中自「恤刑」起另有长段，本页另列，无可定位原图。'
        pg['unpaired']=[k,stop,len(raw)]
        override=[c for c in override if c['a']<stop]
    else:stop=len(raw)
    if not seq:
        raise ValueError(f'{k} 全卷影印无有效字，需复查数据源')
    o=''.join(x.ch for x in seq);b=keytext(o)
    ops=list(blocks(a,b))
    refo=Levenshtein.opcodes(a,z)
    refchange={(i,j):(l,h) for tag,i,j,l,h in refo if tag!='equal'}
    rp,req=al.align(a,z)
    eq=[0]*len(a);owner=[None]*len(a);read_at={}
    # GPT 漏读页末时，默认向后一页取邻字会把稿末题头错配到下一页。
    # 短缺口中若有同处原图的末栏专项定位，以实际栏位确定物理页。
    last_col={r['a']:G.get(tuple(r['at'][:2])) for r in override if r['at'][2]==14}
    old_page=set()
    for tag,i,j,l,h in ops:
        if tag=='equal':eq[i:j]=[1]*(j-i)
        if (tag=='delete' and 0<l<len(seq) and seq[l-1].g!=seq[l].g and j-i<=64 and
                any(last_col.get(off[m])==seq[l-1].g for m in range(i,j))):
            old_page.add((i,j))
        for f in range(i,j):
            pos=l+f-i if tag in ('equal','replace') else min(l,len(seq)-1)
            if (i,j) in old_page:pos=l-1
            x=seq[pos];owner[f]=x.g
            if tag in ('equal','replace'):
                read_at[off[f]]=x
                pg=pages[x.g]
                mode=x.loc if tag=='equal' or (j-i==1 and x.vl) else min(1,x.loc)
                pg['links'].append([k,off[f],off[f]+1,*region(pg,x.col,x.side,x.y,mode),mode])
    # 将标点留在原文内，换页处的下一行缩进属于下页。
    def boundary(i):
        if i<=0:return 0
        if i>=len(off):return stop
        pos=raw.rfind('\n',off[i-1]+1,off[i])
        return pos+1 if pos>=0 else off[i]
    for g,ix in groupby(range(len(off)),key=lambda n:owner[n]):
        ns=list(ix)
        pages[g]['parts'].append([k,boundary(ns[0]),boundary(ns[-1]+1)])
    if not off:pages[seq[0].g]['parts'].append([k,0,stop])
    occupied=set();ins=set()
    for item in override:
        entry=dict(item);fk,p,c,side,y=entry.pop('at')
        g=G.get((fk,p))
        if g not in pages or pages[g]['type']!='正文':continue
        pg=pages[g];aa,bb=entry['a'],entry['b']
        if not any(q==k and s<=aa<=bb<=e for q,s,e in pg['parts']):continue
        # 这两页重切时原专项表仍使用旧栏号，用原图复查后的栏位覆盖。
        if g==278 and c==5 and entry['o']=='㑹':c=6
        if g==1236 and c==4 and entry['o']=='捷':c,side=3,'l'
        if g==1236 and raw[aa-2:bb+3]=='宋若防姊妹作':
            c,side,y=4,'r',98.4
            entry.update(o='蘭',rec='核对「宋若蘭」，建议出校记',confidence='中',
                why='重切右行末字与原图均作「蘭」。下接左行「姊妹作」，人名另需参校。')
        occupied.update(range(aa,bb))
        if aa==bb:
            ins.add(aa);ix=bisect_left(off,aa)
            if ix<len(off):ins.add(off[ix])
        loc=1 if side=='m' or aa==bb or '估位' in entry['why'] else 2
        tier='ignore' if entry['kind']=='已判保留' else 'review' if entry['confidence']=='低' else 'main'
        entry.update(k=k,boxes=[region(pg,c,side,y,loc)],loc=loc,tier=tier,col=c,source='专项复核')
        if raw[aa:bb]=='□防' and entry['o']=='閑護':
            entry.update(boxes=[[1658,645,71,117]],why='原栏连续作「門闗閑護草竊」。请把方框和「防」合看，分开对照容易把「護」错配给方框。')
        direct=''.join(read_at[i].ch for i in range(aa,bb) if i in read_at and read_at[i].gpt and read_at[i].g==g)
        if direct and len(direct)==bb-aa:
            entry['direct']=direct
            if entry['o'] and keytext(direct)!=keytext(entry['o']) and entry['kind']!='已判保留':
                if entry['confidence']=='高':entry['confidence']='中'
                entry['why']+=' GPT 直读与专项核读有分歧，请复核。'
        pg['issues'].append(entry)
    def change(i,j,l,h,equal=False):
        aa=(off[i] if i<len(off) else off[-1]+1 if off else 0)
        bb=off[j-1]+1 if i<j else aa
        if ((aa==bb and aa in ins) or (aa<bb and all(off[m] in occupied for m in range(i,j)))):return
        old=txt[i:j];seen=o[l:h];gl=seq[l:h]
        near=seq[l-1 if (i,j) in old_page else min(l,len(seq)-1)]
        pg=pages[near.g]
        left=sum(eq[max(0,i-6):i]);right=sum(eq[j:j+6])
        exactref=False;other=''
        if (i,j) in refchange:
            s,t=refchange[i,j];other=ref[s:t]
            exactref=min(sum(req[max(0,i-6):i]),sum(req[j:j+6]))>=4
        elif i<j and all(req[i:j]) and rp[j-1]-rp[i]==j-i-1:
            other=ref[rp[i]:rp[j-1]+1];exactref=True
        if equal:
            kind,conf,rec,why,tier='字形','低','保留原稿，核字形','繁简或异体归一后相同，原字并列供核查。','ignore'
        else:
            kind,conf,rec,why,tier=score(old,seen,gl,(left,right),other,exactref,head.get(i),txt[i-1:i],o[l-1:l])
        if any(off[m] in occupied for m in range(i,j)):
            kind,conf,rec,why,tier='局部待核','低','按邻近专项建议先核对','本段含另列的专项字，勿成段替换。','review'
        past=[kept[off[m]] for m in range(i,j) if off[m] in kept]
        if aa==bb and aa in kept_gaps:past=[kept_gaps[aa]]
        if past and (aa==bb or len(past)==j-i):
            kind,conf,rec,why,tier=('已判保留','中','保留原稿，核对本轮识读',
                '第 107 版人工判读 '+ '、'.join(dict.fromkeys(past))+' 确认过此处误识。原稿上下文仍相符，本轮识读另列。','ignore')
        elif past:
            kind,conf,rec,why,tier=('局部待核','低','保留已判字，核对其余部分',
                '本段包含第 107 版人工保留字位 '+'、'.join(dict.fromkeys(past))+'，请勿整段替换。','review')
        if max(bb-aa,len(seen))>=48 and kind not in ('稿缺长段','影印未对上'):
            kind='稿缺长段' if len(seen)>len(old) else '影印未对上'
            conf,rec,why,tier='低','分段核对，暂缓增删','本段连同标点有较长失配，先校篇次和版面，再核对单字。','main'
        if i==j and not any(q==k and s<=aa<=e for q,s,e in pg['parts']):
            pg['parts'].append([k,aa,aa])
        if gl:
            rects=boxes(pg,gl) if len(gl)<48 else [region(pg,c,'m',50,0) for c in sorted({q.col for q in gl})]
            loc=min(x.loc for x in gl) if len(gl)<48 else 0
        else:
            rects=[region(pg,near.col,near.side,near.y,min(1,near.loc))];loc=min(1,near.loc)
        if kind=='影印未对上':rects=[];loc=0
        if loc==0 and tier=='main' and conf=='高':conf='中'
        use_gpt=any(t.gpt for t in gl)
        pg['issues'].append(dict(k=k,a=aa,b=bb,o=seen,kind=kind,confidence=conf,rec=rec,why=why,
            tier=tier,loc=loc,boxes=rects,col=near.col,ref=other if exactref and len(other)<=16 else '',
            local=''.join(x.local for x in gl) if use_gpt and all(x.local for x in gl) and len(gl)<14 else '',
            ctc=''.join(x.ctc for x in gl) if gl and all(x.ctc for x in gl) and len(gl)<14 else '',
            source='GPT 直读' if use_gpt else '整栏识读' if gl and all(x.vl for x in gl) else '小字行或混合' if gl else '邻文推定'))
    for tag,i,j,l,h in ops:
        if tag=='equal':
            for m in range(j-i):
                if txt[i+m]!=o[l+m]:change(i+m,i+m+1,l+m,l+m+1,True)
        elif tag=='replace':
            for g,ids in groupby(range(l,h),key=lambda x:seq[x].g):
                ids=list(ids);u,v=ids[0],ids[-1]+1
                change(i+u-l,i+v-l,u,v)
        elif tag=='delete':change(i,j,l,h)
        else:
            if i!=j:change(i,j,l,l)
            for g,ids in groupby(range(l,h),key=lambda x:seq[x].g):
                ids=list(ids);change(i,i,ids[0],ids[-1]+1)
