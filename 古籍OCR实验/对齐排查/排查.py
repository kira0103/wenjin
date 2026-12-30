"""按行找原图，并筛出连续无锚点段、方框、竖划及三方比对的局部差异。"""
from pathlib import Path
from collections import defaultdict
from contextlib import closing
from rapidfuzz.distance import Levenshtein
import bisect, sys, sqlite3, re, json
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path.insert(0,str(ROOT/'PUA核验'))
from 对齐 import encoded_ref,al,clean,readocr,HAN,pua,path,read,save,digest
CACHE=ROOT/'运行缓存/对齐排查'
OUT=ROOT/'结果/全书对齐排查'
DATA=OUT/'本机数据'
PLATES=read(ROOT/'插图定位/图目.json')
PLATE_PAGES={(r['k'],r['page']) for r in PLATES}
def raw_units():
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('begin')
        units={t:(uid,rev,s) for t,uid,rev,s in db.execute(
            "select title,id,revision,content from research_units where project_id='bc01811d8ac011766e5cc69d'")}
    assert len(units)==367
    for i,book in enumerate(al.books,1):
        k=book['文件'][:-4]
        t=book['集'].translate(str.maketrans('後別續','后别续'))+'第'+al.num(int(book['卷次']))+'卷'
        uid,rev,s=units[t]
        yield i,k,t,rev,s,uid

def textlines(s):
    lines={};chars=[];ln=[];pos=[]
    for j,t in enumerate(s.split('\n'),1):
        t=t.strip()
        if not t or re.search('<子部[,，]',t):continue
        lines[j]=t
        for h,c in enumerate(t):
            if HAN.fullmatch(c) or pua(c) or c in '□亅':
                chars.append(c);ln.append(j);pos.append(h)
    return lines,''.join(chars),ln,pos

def stream(k,fix):
    s,tr=readocr(k)
    # 整页插图及图注另列，不能用图中零散文字给相邻正文定位。
    x=[(c,k,*h) for c,h in zip(s,tr) if (k,h[0]) not in PLATE_PAGES]
    # 调整逻辑阅读顺序，保留文件、页、栏和原始图像。半栏交界的「憑地」归入柑子。
    if fix and k in ['xj-020','xj-021','bj-045','bj-046']:
        def part(other,lo,hi):
            return [r for r in stream(other,False) if lo<=r[2]*100+r[3]<=hi]
        def mid(r):
            return 504<100*r[2]+r[3]<603 or (r[2:5]==(5,4,'l') and r[5]>10)
        if k=='xj-020':x=part('xj-020',0,1607)+part('xj-021',108,114)
        if k=='xj-021':x=part('xj-021',101,107)+part('xj-020',1608,1614)+part('xj-021',201,9999)
        if k=='bj-045':x=part('bj-045',0,506)+[r for r in part('bj-046',504,602) if mid(r)]
        if k=='bj-046':x=[r for r in x if (r[2]<6 and not mid(r)) or r[2]>=8]
    return x

def changes(a,b):
    return {(i,j):(l,h) for tag,i,j,l,h in Levenshtein.opcodes(a,b)
            if tag!='equal' and max(j-i,h-l)<=16}
def scan(fix):
    gaps=[];spots=[];stats=[];vf={}
    for idx,k,t,rev,s,uid in raw_units():
        lines,txt,ln,pos=textlines(s)
        a=clean(txt)
        seq=stream(k,fix)
        o=''.join(z[0] for z in seq);b=clean(o)
        def where(j):
            r=seq[j]
            return [*r[1:5],round(r[5])]
        def issue(kind,i,j,h,v,other='',qual=0,why=''):
            i=min(len(a)-1,i);j=min(len(a),j)
            return dict(k=k,line=ln[i],at=pos[i],kind=kind,orig=txt[i:j],other=other,
                        ctx=txt[max(0,i-11):i]+'〔'+txt[i:j]+'〕'+txt[j:j+11],
                        loc=where(h),hit=o[h:v],q=qual,reason=why)
        u,eq=al.align(a,b)
        # 连续五字相同且在该卷两侧唯一，或连续十字相同
        anchors=[]
        for tag,i,j,l,h in Levenshtein.opcodes(a,b):
            if tag=='equal' and j-i>=5 and (j-i>=10 or a.count(a[i:j])==b.count(a[i:j])==1):
                anchors.append((i,j,l,h))
        unsupported=set()
        for (_,i,_,l),(j,_,h,_) in zip([(0,0,0,0)]+anchors,anchors+[(len(a),len(a),len(b),len(b))]):
            if j-i-(h-l)>=300:
                unsupported.update(range(i,j))
            if max(j-i,h-l)>=300:
                gaps.append([k,j-i,h-l,ln[min(i,len(ln)-1)],ln[max(0,j-1)],where(min(l,len(b)-1)),where(max(0,h-1)),
                             excerpt(txt,i,j),excerpt(o,l,h),pos[min(i,len(txt)-1)]])
        if not fix:continue
        z=encoded_ref(idx)[0];ref=clean(z);rp,req=al.align(a,ref)
        cid=changes(a,b);rid=changes(a,ref)
        for i,j in sorted(cid.keys()&rid.keys()):
            l,h=cid[i,j];m,n=rid[i,j]
            if b[l:h]!=ref[m:n] or not 5<=i<=j<=len(a)-5 or i in unsupported:continue
            if any(c in '丨亅防□' or pua(c) for c in txt[i:j]+o[l:h]+z[m:n]):continue
            if (i<j and ln[i]!=ln[j-1]) or (i==j and ln[i-1]!=ln[i]):continue
            if min(sum(e[i-6:i]) for e in (eq,req))<5 or min(sum(e[j:j+6]) for e in (eq,req))<5:continue
            if not (eq[i-1] and eq[j] and req[i-1] and req[j]):continue
            if h>l and min(q[-1] for q in seq[l:h])<90:continue
            if seq[l-1][1:5]!=seq[h][1:5]:continue
            spots.append(issue('疑脱' if i==j else '疑衍' if l==h else '异文',i,j,l,h,z[m:n],1))
        index=defaultdict(list)
        for i,x in enumerate(txt):
            index[ln[i]].append(i)
            if x!='□':continue
            j=al.place(u,i);left,right=al.evidence(eq,i,9)
            q=rp[i]
            # 方框旁有另一缺字，参校本若少一字，不能把邻字借来作候选。
            single=(0<i<len(a)-1 and q is not None and req[i-1] and req[i+1]
                    and rp[i-1]==q-1 and rp[i+1]==q+1)
            other=z[q] if single and min(al.evidence(req,i))>=3 and z[q] not in '□丨' else ''
            ok=u[i]!=None and left+right>=12 and min(left,right)>=3 and seq[j][-1]>=90
            spots.append(issue('方框',i,i+1,j,j+int(u[i]!=None),other,int(ok),
                               f'左右各九字内分别吻合 {left}、{right} 字。'))
            if i in unsupported:
                spots[-1].update(hit='',loc=None,q=0,reason='所在长段没有可靠对应书影，暂不猜字。')
        # 一行可有多个栏位，定位强度分为同文、近邻、缺证。
        startset={i for i,j,_,_ in anchors for i in range(i,j)}
        strong=sorted(startset)
        rows=[]
        for no,st in lines.items():
            points=[];idxs=index[no]
            for vv in range(0,len(idxs),22):
                ids=idxs[vv:vv+22];mid=ids[len(ids)//2]
                if mid in unsupported or (k=='hj-003' and no>1):continue
                w=[i for i in ids if i in startset]
                if w:
                    best=min(w,key=lambda i:abs(i-mid));g=2
                else:
                    h=bisect.bisect_left(strong,mid)
                    around=strong[max(0,h-1):h+1]
                    if not around or min(abs(i-mid) for i in around)>42:continue
                    best=min(around,key=lambda i:abs(i-mid));g=1
                    if u[mid]!=None and abs(u[mid]-u[best])<45:best=mid
                points.append([pos[ids[0]],pos[ids[-1]],g,*where(u[best])])
            if k=='wj-035' and st.startswith('紫衫') and '涼衫' in st:
                points=[[0,len(st)-1,1,k,12,1,'m',21]]
            rows.append([no,st,points])
        frames=read(al.CACHE/(k+'.frame'))
        vf[k]=frames
        stats.append(dict(k=k,t=t,rev=rev,uid=uid,hash=digest(s),pages=len(frames),size=len(txt),
                          bars=txt.count('丨'),box=txt.count('□'),lack=sum(t=='闕' for t in lines.values()),
                          count=len(rows),located=sum(bool(r[2]) for r in rows),
                          stable=sum(any(g[2]==2 for g in r[2]) for r in rows)))
        save(CACHE/'各卷'/(k+'.json'),rows)
        if idx%60==0:print(idx,flush=True)
    if fix:save(CACHE/'分析.json',dict(stats=stats,frames=vf,spots=spots))
    save(CACHE/('段落.json' if fix else '初筛.json'),gaps)

def excerpt(s,i,j):
    body=s[i:j] if j-i<=32 else s[i:i+16]+'…'+s[j-16:j]
    return s[max(0,i-12):i]+'〔'+body+'〕'+s[j:j+12]

if __name__=='__main__':
    scan('--raw' not in sys.argv)
