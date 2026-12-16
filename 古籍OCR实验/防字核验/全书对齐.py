"""点校稿逐字索引。宋本只用于影印定位和 OCR，四库本独立对齐供参校。"""
from 全书切栏 import BASE,OUT,CACHE,books,PDF
from 导出对照 import path
from rapidfuzz.distance import Levenshtein
from collections import Counter
import opencc, re, hashlib, sqlite3, json, itertools, time, sys
from functools import lru_cache
kan=BASE.parents[1]/'.local/kanripo/KR3k0030'
old=json.loads((BASE/'底表.json').read_bytes())
cc=opencc.OpenCC('t2s')
HAN=re.compile(r'[\u3400-\u9fff\uf900-\ufaff\U00020000-\U00033479]')
FORM=dict(pair for pair in """㢲巽 㑹會 㫖旨 㣲微 䇿策 㸃點 䑕鼠 䘮喪 䑓臺 㡬幾 䟽疏 㕔廳 䕶護 㸔看 㳺游 䝉蒙 㕘參 㓜幼 䖍虔 㫁斷 㦸戟 㝠冥 㢘廉 䕫夔 㓂寇 㤗泰 㧞拔 䧟陷 㳂沿 㓕滅 㳟恭 㨗捷 䋲繩 㕓廛 䜟讖 䨇雙 㪚散 䰟魂 㓗潔 㡌帽 㸑爨 㤀忘 㹠豚 㳙涓 㵼瀉 㗸銜 䟦跋 䄂袖 㤙恩 㨿據 㒺罔 㕑廚 䧏降 㝢宇 䘖銜 㴠涵 㮣概 䆒究 䆳邃 㩦攜 㐫凶 㯶棕 䜛讒 䖏處 䀋鹽 㶑瀲 䂓規 䕷蘼 䌫纜 䓁等 㓙凶 㘅銜 䆫窗 㠶帆 㽞留""".split())
def restore_bars(s,q):
    if s[q]!='丨':return ''
    start=q
    while start and s[start-1]=='丨':start-=1
    end=q+1
    while end<len(s) and s[end]=='丨':end+=1
    # 只有字数或周边实字能与同条题头互证时，才给竖划候选。
    for title,body,offset in headings:
        if offset<=q<offset+len(body):
            if len(title)==end-start:return title[q-start]
            h=body[:q-offset].count('丨')
            if body.count('丨')==len(title):return title[h]
            if len(title)==1:return title
            if len(title)>end-start:
                options=[]
                for j in range(len(title)-(end-start)+1):
                    before=title[:j];after=title[j+end-start:]
                    if (not before or s[:start].endswith(before)) and (not after or s[end:].startswith(after)):
                        options.append(title[j+q-start])
                if len(set(options))==1:return options[0]
            break
    return ''
def heading_index(s):
    global headings
    headings=[];i=0
    s=re.sub(r'[\s/¶]+','',s)
    s=re.sub(r'\)\(','',s)
    for m in re.finditer(r'[^()]+|[()]',s):
        frag=''.join(HAN.findall(m.group()))
        if m.group()=='(':head=''.join(HAN.findall(s[max(0,m.start()-12):m.start()].split(')')[-1]))
        elif frag and m.start() and s[m.start()-1]=='(' and '丨' in frag:
            head=re.sub('^(事類|詩集|文集|故事|詩話)','',head)
            if 0<len(head)<=9:headings.append((head,frag,i))
        i+=len(frag)
@lru_cache(None)
def norm(c):
    a=cc.convert(FORM.get(c,c))
    return a if len(a)==1 else c
def clean(s):
    return ''.join(map(norm,s))
def num(n):
    a='十一二三四五六七八九'
    return (a[n//10] if n>=20 else '')+('十' if n>=10 else '')+(a[n%10] if n%10 else '')
def align(a,b):
    # 记录两侧等文锚点。漏识字单独插空，不将后字当作本字。
    p=[None]*len(a)
    eq=[0]*len(a)
    for tag,l,r,u,v in Levenshtein.opcodes(a,b):
        if tag in ['equal','replace']:
            p[l:r]=range(u,v)
            if tag=='equal':eq[l:r]=[1]*(r-l)
    return p,eq
def evidence(eq,i,n=9):
    return sum(eq[max(0,i-n):i]),sum(eq[i+1:i+n+1])
def place(p,i):
    if p[i]!=None:return p[i]
    a=next((q for q in range(i-1,-1,-1) if p[q]!=None),None)
    b=next((q for q in range(i+1,len(p)) if p[q]!=None),None)
    if a is None:return p[b] if b!=None else 0
    if b is None:return p[a]
    return round(p[a]+(p[b]-p[a])*(i-a)/(b-a))
def quick(txt,i,n=7):
    return txt[max(0,i-n):i]+'〔'+txt[i:i+1]+'〕'+txt[i+1:i+n+1]
def reftext(idx):
    file=kan/f'KR3k0030_{idx:03}.txt'
    s=re.sub(r'^#.*$|<[^>]+>','',file.read_text('utf8'),flags=re.M)
    heading_index(s)
    return ''.join(HAN.findall(s))
def readocr(k):
    track=[];text=[]
    f=CACHE/(k+'.ctc')
    if not f.exists():return '',[]
    for j,(s,coords,w,conf) in enumerate(json.loads(f.read_bytes())):
        for c,t,h in zip(s,coords,conf):
            if HAN.fullmatch(c):
                text.append(c)
                track.append([j//28+1,j%28//2+1,'l' if j%2 else 'r',round((t+.5)/w*100,1),h])
    return ''.join(text),track

def build(partial=False):
    oldrows={(old['src'][r['tab']]['unit'],r['line'],r['pos']):r for r in old['rows']}
    db=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)
    units={t:(uid,rev,c) for t,uid,rev,c in db.execute("SELECT title,id,revision,content FROM research_units WHERE project_id='bc01811d8ac011766e5cc69d'")}
    db.close()
    rows=[];source={};frames={};counts=[];seen=set()
    assert len(units)==367
    for idx,v in enumerate([{'文件':'intro.pdf','页数':'0'},*books]):
        k=v['文件'][:-4]
        title=v['集'].translate(str.maketrans('後別續','后别续'))+'第'+num(int(v['卷次']))+'卷' if idx else '卷首材料'
        uid,rev,raw=units[title];seen.add(uid)
        tab=title
        sha=hashlib.sha256(raw.encode()).hexdigest()
        source[tab]=dict(rev=rev,title=title,file=v['文件'],hash=sha,unit=uid,pages=int(v['页数']),count=raw.count('防'))
        if idx:
            frames[k]=json.loads((CACHE/(k+'.frame')).read_bytes())
            assert len(frames[k])==int(v['页数'])
            if not partial:assert (CACHE/(k+'.ctc')).exists()
        line=1;start=0;hits=[];text=[]
        for j,c in enumerate(raw):
            if c=='\n':line+=1;start=j+1
            if c=='防':
                ctx=(raw[max(start,j-10):j]+'【防】'+raw[j+1:j+11].split('\n')[0]).strip()
                hits.append((len(text),line,j-start+1,ctx))
            if HAN.fullmatch(c):text.append(c)
        a=clean(text);s=reftext(idx);b=clean(s)
        p,eq=align(a,b)
        advised={}
        for i,*_ in hits:
            q=p[i];l,r=evidence(eq,i)
            if q!=None and (l+r>=12 and min(l,r)>=3 or l+r>=8 and (i<6 or len(a)-i<7)):
                advised[i]=s[q]
        o,track=readocr(k)
        # 后集四的七页止于「诏令」。四库本续载两节，赦宥与外集二十五有同文。
        cut=len(a);parallel=len(a)
        if k=='hj-004':
            cut=len(HAN.findall(raw[:raw.index('　　恤刑')]))
            parallel=len(HAN.findall(raw[:raw.index('　　赦宥')]))
        bars={}
        for i,val in list(advised.items()):
            if val=='丨':
                bars[i]=restore_bars(s,p[i])
                advised[i]=bars[i] if bars[i]!='丨' else ''
        z=''.join(norm(advised[i]) if advised.get(i) else c for i,c in enumerate(a))
        u,ok=align(z[:cut],clean(o)) if o else ([],[])
        seq=[]
        if parallel<len(a):
            other,tr=readocr('wj-025')
            up,op=align(z[parallel:],clean(other))
        for j,(i,line,pos,ctx) in enumerate(hits,1):
            ref=advised.get(i,'')
            q=place(p,i)
            wy=quick(s,q) if q<len(s) else ''
            label='待核'
            score='无对应卷页'
            pg=col=0;side='m';y=50;h=13;ocr='';snippet=''
            if track and i<cut:
                bpos=place(u,i)
                pg,col,side,y,conf=track[bpos]
                l,r=evidence(ok,i,14)
                direct=u[i]!=None
                match=direct and norm(o[bpos])==z[i]
                strong=direct and min(l,r)>=5 and l+r>=15
                good=strong or (match and l+r>=10) or min(l,r)>=4 and l+r>=12
                score='字位较稳' if strong else '约在此处' if good else '请核页栏'
                if not direct:score='请核页栏' if not good else '约在此处'
                h=9 if strong else 16 if good else 26
                if direct and good:
                    ocr=o[bpos]
                    snippet=quick(o,bpos)
                elif not good:side='m'
            if ref:
                c=FORM.get(ref,ref)
                label=('保留' if c=='防' else '建议改') if ocr and norm(ocr)==norm(c) and score=='字位较稳' else '待核'
                why='四库本与本栏 OCR 对应字相合。' if label!='待核' else '按四库本列候选。请看影印后决定是否采用。'
            else:
                c=ocr if score=='字位较稳' else ''
                why='四库本对齐不足。'+('仅有 OCR 候选，须核对上下文。' if c else '请据原图另填一字或暂存疑。')
            if i in bars:
                label='待核'
                why='四库本用竖划，按本条题头试补。请核原图和前文。' if ref else '四库本为竖划，无法唯一还原。请按题头另填或暂存疑。'
                if not ref:c=''
                ref='丨'
            if i>=cut:
                label='待核';score='无对应卷页'
                why='宋本本卷止于詔令，未定位到四库本本条。请据参校文本核对。'
                if i>=parallel and tr:
                    n=i-parallel
                    l,r=evidence(op,n,14)
                    if l+r>=12 and min(l,r)>=3:
                        q=place(up,n)
                        pg,col,side,y,_=tr[q]
                        if up[n]!=None:ocr=other[q];snippet=quick(other,q)
                        score='外集同文'
                        why='后集四未见本节。图为外集第二十五卷同文，仅供参校。'
            if not idx:why='卷首《四库提要》无对应宋本书影。' if j<3 else '卷首序文，参照四库本字形。'
            if not idx and j==3:
                pg,col,side,y,h=4,7,'m',15,12
                why='卷首序文「為之抽繹搜索」，四库本作紬。请核对字旁。'
                c='抽';score='序文定位'
            key=k.upper()+f'-{j:03}'
            row=dict(tab=tab,key=key,state=label,c=c,word=quick(''.join(text),i,4).replace('〔防〕','〔'+(c or '？')+'〕'),why=why,kind=score,ocr=ocr,line=line,pos=pos,ctx=ctx,page=pg,col=col,side=side,y=y,h=h,code=('U+%04X'%ord(c)) if c else '',ref=ref,wy=wy,snippet=snippet,quality=score)
            if score=="外集同文":row["alternate"]="wj-025"
            prev=oldrows.get((uid,line,pos))
            if prev and prev['ctx']==ctx and old['src'][prev['tab']]['hash']==sha:
                row.update(prev);row.update(tab=tab,quality='原三卷定位',snippet='',legacy=True)
            seq.append(row)
        rows.extend(seq)
        counts.append([title,k,rev,len(hits),len(advised),len(o),sum(r['quality']=='请核页栏' for r in seq),round(sum(ok)/max(1,len(a)),3),round(sum(eq)/max(1,len(a)),3)])
    frames['intro']=[None,None,*[[146,1414,[[995,1812,995,1812],[134,936,134,936]]] for _ in range(5)]]
    assert len(seen)==len(units) and len(rows)==sum(s.count('防') for uid,rev,s in units.values())
    assert len(set(r['key'] for r in rows))==len(rows)
    batch='all-fang-'+hashlib.sha256(json.dumps([[x['unit'],x['hash']] for x in source.values()]).encode()).hexdigest()
    payload=dict(rows=rows,src=source,refs=old['refs'],batch=batch,legacyBatch=old['batch'],frames=frames)
    print(len(rows),Counter(x['state'] for x in rows),Counter(x['quality'] for x in rows),Counter(x['c'] for x in rows).most_common(10))
    print('四库有候选',sum(bool(r['ref']) for r in rows),'少于8成', [x[1] for x in counts if x[-1]<.8][:20])
    (CACHE/'统计.json').write_text(json.dumps(counts,ensure_ascii=False),'utf8')
    (CACHE/'索引.json').write_text(json.dumps(payload,ensure_ascii=False),'utf8')
    return payload
if __name__=='__main__':build('--partial' in sys.argv)
