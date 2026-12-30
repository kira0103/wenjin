"""先按书影独立读栏，保留原识读。把整栏读数投回两条小字行的字位。"""
from typing import NamedTuple
from rapidfuzz.distance import Levenshtein
import re
from source import *
from P0抽样估计 import FAMILIES
from glyphs import adjust
from fix_columns import patch_reads

# 只改变对齐键。两侧原字仍在“字形与符号”逐一列出。
FORMS=str.maketrans({c:fam[0] for fam in FAMILIES+[
    '寬寛','邉邊邎','穏穩','囘回','渉涉','逰遊','藏蔵','廹迫','壻婿','柳栁',
    '牆墻','恥耻','黙默','厮廝','皐皋臯','歴歷厯','斈學'] for c in fam})
def keytext(s):
    return clean(s.translate(FORMS))

# 书影卷末反复出现同一方藏书印，部分盖在栏内。只用分散的识别特征判别，
# 不以这些短语生成正文、替换印文或填补缺字。
SEAL=tuple(keytext(t) for t in ['性頗愛書','一書未有','群書無由','凡所有者','薄於自奉',
        '自奉以致','有先世所','凡我子孫','宜珍惜','承厥志','之之難','輕視泛借','狼籍散失',
        '不孝之罪','之罪莫大','焉至於借','不仁不義','之甚者矣','之簡端','使借者','惕然知'])
def seal(s):
    if len(s)<46:return False
    text=keytext(s)
    hits=[text.index(q) for q in SEAL if q in text]
    return len(hits)>=4 and max(hits)-min(hits)>=23

class Glyph(NamedTuple):
    ch:str
    g:int
    col:int
    side:str
    y:float
    loc:int       # 2 实测字位，1 邻近估计，0 只知栏
    vl:bool
    ctc:str
    score:int
    gpt:bool=False
    local:str=''

def ctc_col(src,g,col):
    for side,(s,coords,w,conf) in zip('rl',src):
        for ch,y,score in zip(s,coords,conf):
            if HAN.fullmatch(ch) or ch in '々〃〻□':
                yield Glyph(ch,g,col,side,round((y+.5)*100/w,2),2,False,ch,score)

def parsed(s):
    return ''.join(c for c in s if HAN.fullmatch(c) or c in '々〻□〃' or pua(c))

def recognize(vl,ctc,g,col):
    # 本栏大字题位于两行小字之后，VL 将其穿插进了小字；原读保留在 columns 以供核对。
    if (INDEX[g]['k'],INDEX[g]['p'],col)==('qj-048',5,14) and vl and vl.endswith('如今要得大家知') and '\n往選佛場\n' in vl:
        vl=vl.replace('\n往選佛場\n','\n')+'\n往選佛場'
    v=parsed(vl or '')
    t=''.join(i.ch for i in ctc)
    if vl is None or len(v)>70 or re.search(r'(.{1,6})\1{7}',v) or (
        len(t)>17 and len(v)<len(t)*.44 and len(set(t))>8):
        return ctc
    if not v:
        return ctc if len(set(t))>=6 and len(t)>7 else []
    # 首栏的集名可能后置在门类之后。门类是下一行。
    if col==1 and INDEX[g]['p']==1 and '卷之' in v:
        v=re.sub(r'(卷之[一二三四五六七八九十百]+)(.{1,8}門)([前後后續续別别外]集)$',r'\1\3\2',v)
    p,eq=al.align(keytext(v),keytext(t))
    out=[]
    for i,ch in enumerate(v):
        j=p[i]
        if j is not None and (eq[i] or (i and i+1<len(v) and eq[i-1] and eq[i+1])):
            q=ctc[j]
            out.append(q._replace(ch=ch,vl=True))
            continue
        before=next((a for a in range(i-1,-1,-1) if eq[a]),None)
        after=next((a for a in range(i+1,len(v)) if eq[a]),None)
        side,y,loc='m',50,0
        if before is not None and after is not None:
            l,r=ctc[p[before]],ctc[p[after]]
            if l.side==r.side and 2<(r.y-l.y)/(after-before)<7:
                side=l.side;y=l.y+(r.y-l.y)*(i-before)/(after-before);loc=1
        if not loc:
            near=min((x for x in (before,after) if x!=None),default=None,key=lambda x:abs(x-i))
            if near!=None and abs(near-i)<=2:
                q=ctc[p[near]]
                if 1<=q.y+(i-near)*4.1<=99:
                    side=q.side;y=q.y+(i-near)*4.1;loc=1
        out.append(Glyph(ch,g,col,side,y,loc,True,'',0))
    return out

def direct_sequence(pg,local):
    # GPT 文本先独立写盘，之后用本机识读定位。即使 GPT 与稿文不符也不把稿字写回识读。
    data=pg.get('gpt')
    if not data:return local
    g=pg['g']
    cells=[(i,c) for i in range(1,15) for c in parsed(data['cols'][str(i)])]
    direct=''.join(c for i,c in cells)
    localtext=''.join(q.ch for q in local)
    p,eq=al.align(keytext(direct),keytext(localtext))
    if not direct or (len(local)>60 and (len(cells)<len(local)*.37 or sum(eq)<len(local)*.22)
                      and not (seal(localtext) and sum(eq)>=len(cells)*.55)):
        data['mode']='直读待复看'
        pg['memo']+=' GPT 本页读数过短或栏序差距过大，保留直读全文供核对，暂按本机识读对齐。'
        return local
    data['mode']='GPT 对照'
    result=[]
    for i,(c,ch) in enumerate(cells):
        j=p[i]
        if j is not None and (eq[i] or (i and i+1<len(p) and eq[i-1] and eq[i+1])):
            q=local[j]
            result.append(q._replace(ch=ch,local=q.ch,gpt=True,loc=q.loc if eq[i] else min(q.loc,1)))
            continue
        prev=next((p[h] for h in range(i-1,max(i-4,-1),-1) if eq[h]),None)
        nxt=next((p[h] for h in range(i+1,min(i+4,len(p))) if eq[h]),None)
        anchors=[local[u] for u in (prev,nxt) if u is not None]
        if anchors and all(q.col==anchors[0].col and q.loc for q in anchors):
            q=anchors[0];y=q.y
            if len(anchors)>1 and q.side==anchors[1].side and abs(y-anchors[1].y)<22:y=(y+anchors[1].y)/2
            result.append(Glyph(ch,g,q.col,q.side,y,1,False,'',0,True,''))
        else:result.append(Glyph(ch,g,c,'m',50,0,False,'',0,True,''))
    return result

def physical(k,pages):
    raw=read(al.CACHE/(k+'.ctc'))
    v=read(VL/(k+'.json')) if (VL/(k+'.json')).exists() else {}
    empty=VL.parent/'空栏.json'
    blank=set(read(empty).get(k,())) if empty.exists() else set()
    raw,v,blank=patch_reads(k,raw,v,blank)
    for g in VOLS[k]:
        pg=pages[g];p=pg['p']
        if pg['type']!='正文':continue
        pg.update(columns=[],nvl=0);local=[]
        for c in range(1,15):
            n=(p-1)*28+(c-1)*2
            ctc=list(ctc_col(raw[n:n+2],g,c))
            text=v.get(f'{p:02}_{c:02}')
            gs=[] if f'{p:02}_{c:02}' in blank else recognize(text,ctc,g,c)
            gs=adjust(g,c,text,gs)
            pg['nvl']+=int(text is not None)
            pg['columns'].append([c,text,''.join(x.ch for x in ctc),''.join(x.ch for x in gs)])
            local.extend(gs)
        yield from direct_sequence(pg,local)

def order(k,allseq):
    seq=allseq[k]
    def chunk(other,lo,hi):
        return [x for x in allseq[other] if lo<=INDEX[x.g]['p']*100+x.col<=hi]
    if k=='xj-020':return chunk(k,0,1607)+chunk('xj-021',108,114)
    if k=='xj-021':return chunk(k,101,107)+chunk('xj-020',1608,1614)+chunk(k,201,9999)
    def mid(x):
        n=INDEX[x.g]['p']*100+x.col
        return 504<n<603 or (n==504 and x.side=='l' and x.y>10)
    if k=='bj-045':return chunk(k,0,506)+[x for x in allseq['bj-046'] if mid(x)]
    if k=='bj-046':return [x for x in seq if INDEX[x.g]['p']>=8 or (INDEX[x.g]['p']<=5 and not mid(x))]
    return seq
