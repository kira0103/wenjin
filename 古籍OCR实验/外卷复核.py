"""用其他卷的编辑字形及平行文句复核 OCR。保留候选依据，排除目标卷。"""
from collections import Counter,defaultdict
from difflib import SequenceMatcher
import math
import re
from 融合 import corpus,variants
from 评测 import clean
from 评测 import alignment


def title_check(pages,pdf):
    # 首尾题卷名相符，且一侧读数与文件名所记卷次一致时才校正。
    digits="零一二三四五六七八九"
    number=int(pdf.stem.split("-")[-1])
    if not 1<=number<=99: return pages
    tens,ones=divmod(number,10)
    chinese=(("" if tens==1 else digits[tens])+"十" if tens else "")+(digits[ones] if ones else "")
    pattern=r"([\u3400-\u9fff]{3,12}卷之)([一二三四五六七八九十]+)"
    first=re.search(pattern,pages[0][:50]); last=re.search(pattern,pages[-1][-45:])
    result=list(pages)
    if first and last and first[1][-6:]==last[1][-6:] and last[2]==chinese:
        a,b=first.span(2)
        result[0]=pages[0][:a]+chinese+pages[0][b:]
    return result


def repair_repeats(text,counts):
    out=list(text)
    for i,c in enumerate(text):
        if not 0<i<len(text)-1 or c not in "二丨〻": continue
        left,right=text[i-1],text[i+1]
        if left in "一二三四五六七八九十第卷": continue
        pair=counts[2]
        triple=counts[3]
        if (triple[left+left+right]>=2 and triple[left+left+right]>4*triple[left+c+right]
                and pair[left+left]>=5):
            out[i]=left
    return "".join(out)


def local_choice(page,views,counts,*,strength=1.4,order=3,min_views=1,prior=.55,
                 allow_forms=False,allow_new=False,reverse=False,radius=0):
    # 保持字位不动；用左右两侧有区分力的片段，裁决原始图像读数分歧。
    votes=[Counter() for _ in page]
    for view in views:
        for tag,i,j in alignment(page,view):
            if tag in ("=","S"): votes[i][view[j]]+=1
    out=list(page)
    for i in (reversed(range(len(page))) if reverse else range(len(page))):
        original=out[i]
        choices={c for c,v in votes[i].items() if v>=min_views}
        choices.add(original)
        if allow_forms:
            for c in list(choices):
                choices.update(k for k in variants().get(c,()) if counts[1][k]>=16)
        if allow_new:
            choices.update(c for c in page[max(0,i-radius):i+radius+1] if counts[1][c]>0)
        if len(choices)<2:continue
        def evidence(c):
            s=prior*math.log1p(votes[i][c])+.06*math.log1p(counts[1][c])
            for n in range(2,order+1):
                for j in range(max(0,i-n+1),min(i,len(out)-n)+1):
                    w="".join(out[j:i])+c+"".join(out[i+1:j+n])
                    s+=math.log1p(counts[n][w])/(n-1)
            return s
        best=max(sorted(choices),key=evidence)
        if best!=original and evidence(best)>evidence(original)+strength: out[i]=best
    return "".join(out)


def house_forms(text,counts):
    freq=counts[1]
    out=[]
    for c in text:
        choices=variants().get(c,())
        best=max(choices,key=lambda x:(freq[x],x),default=c)
        out.append(best if freq[best]>=max(16,6*freq[c]) else c)
    return "".join(out)


def parallels(pages,counts):
    # 两处五字锚都须出现在同一条外卷正文中，锚间异读须短；不跨行拼文。
    indexes=defaultdict(list)
    for p,page in enumerate(pages):
        for i in range(len(page)-4):
            indexes[page[i:i+5]].append((p,i))
    proposals=defaultdict(Counter)
    sources={}
    for f in corpus():
        for line_no,line in enumerate(f.read_text(encoding="utf-8-sig").splitlines(),1):
            line=house_forms(clean(line),counts)
            hits=defaultdict(list)
            for j in range(len(line)-4):
                for p,i in indexes.get(line[j:j+5],()):
                    hits[p].append((j,i))
            for p,pairs in hits.items():
                page=pages[p]
                for k,(j,i) in enumerate(pairs):
                    for end,target in pairs[k+1:]:
                        if end-j>14: break
                        if not (5<=end-j and 5<=target-i<=14 and abs((end-j)-(target-i))<=3): continue
                        old,new=page[i+5:target],line[j+5:end]
                        if old==new: continue
                        for tag,a,b,c,d in SequenceMatcher(None,old,new,autojunk=False).get_opcodes():
                            if tag=="equal" or max(b-a,d-c)>3: continue
                            key=(p,i+5+a,i+5+b)
                            value=new[c:d]
                            proposals[key][value]+=1
                            sources[key,value]=(f.name,line_no,line[j:end+5])
    records=[]
    out=list(pages)
    for p in range(len(pages)):
        last=len(pages[p])+1
        for key in sorted((q for q in proposals if q[0]==p),reverse=True):
            _,a,b=key
            if b>=last: continue
            votes=proposals[key].most_common()
            if len(votes)>1 and votes[0][1]<=votes[1][1]: continue
            value=votes[0][0]
            source,line,context=sources[key,value]
            records.append(dict(page=p+1,offset=a,old=pages[p][a:b],new=value,source=source,line=line,context=context))
            out[p]=out[p][:a]+value+out[p][b:]
            last=a
    return out,records
