"""按影印逐栏标出印作竖划的实际字位；仅在评分时投影到第15版。"""
from collections import Counter,defaultdict
import json, re
from 同字误差 import LAB,OUT,reference
from 评测 import source_lines,columns,clean,alignment

# 方括号内是原图竖划所代文字。括号外的字只用于在本栏唯一定位。
MARKS = {
 (1,6):["遲[有悔]","敢謝[不敏]","其行[趑趄]"],
 (1,7):["注[皐緩]也","言魯人[皐緩]","注[需疑]則"],
 (1,8):["性寬緩[佩弦]","後將[噬嚌]"],
 (1,9):["猶[拾瀋]也","大器[晚成]","後進[後進]於"],
 (1,10):["子路无[宿諾]","以先[覺]覺[後覺]","或[困]而[知]之"],
 (1,11):["[狷者]有所"],(1,12):["智士而[見事遲]"],(1,13):["遲頓[不及事]"],
 (2,3):["无恩澤[焦頭爛額]"],(2,4):["八字曰[黄絹幼婦]"],(2,10):["臨事[迃回]"],
 (3,1):["蓄疑[敗謀]","需疑則[害事]"],(3,2):["龜從[筮從]","卜决[卜]以[决]疑","不疑何[卜]"],
 (3,3):["龍戰野[龍戰]于[野]","見[豕負塗]"],(3,4):["人有亡鈇[意]其鄰"],
 (3,5):["其行[竊鈇]也"],(3,11):["及[三]人[告]之","其母[投杼]下機"],
 (3,13):["不决[毛遂按劒]歷階"],(4,1):["安步[孟賁]之[狐疑]"],
 (4,4):["迎立[代王]"],(4,6):["計[猶豫]未定"],(4,8):["亡將[腰]下當[有寶]"],
 (4,9):["覺亡[意]不[疑]不"],(4,10):["明月之[珠]","璧以[暗投]"],(5,5):["掇蜂[掇蜂]滅天性"],
}


def mask_reference(ref):
    positions={}
    offset=0
    lines=source_lines("影印校读稿")
    for (p,c),line in zip(columns,lines):
        text=clean(line)
        for expr in MARKS.get((p,c),()):
            snippet=expr.replace("[","").replace("]","")
            assert text.count(snippet)==1,(p,c,expr)
            i=offset+text.index(snippet)
            active=False
            for ch in expr:
                if ch=="[":active=True
                elif ch=="]":active=False
                else:
                    if active:positions[i]=(p,c,expr)
                    i+=1
        offset+=len(text)
    reviewed="".join(map(clean,lines))
    masked={}
    for tag,i,j in alignment(reviewed,ref):
        if tag in ("=","S") and i in positions:
            masked[j]=positions[i]
    return masked


def measure(pages,ref,mask):
    hyp="".join(map(clean,pages))
    groups=defaultdict(list)
    operations=Counter()
    excluded=Counter()
    for op,i,j in alignment(ref,hyp):
        if op=="=":continue
        if (op in ("S","D") and i in mask) or (op=="I" and (i in mask or i-1 in mask) and hyp[j] in "|丨〡"):
            excluded[op]+=1
            continue
        a=ref[i] if op!="I" else ""
        b=hyp[j] if op!="D" else ""
        groups[a or b].append(dict(ref=a,out=b,op=op,ref_pos=i+1,context=ref[max(0,i-6):i+7]))
        operations[op]+=1
    n=len(ref)-len(mask)
    return dict(N=n,placeholder_chars=len(mask),threshold=n//100,excluded_edits=sum(excluded.values()),
                edits=sum(operations.values()),types=len(groups),type_percent=100*len(groups)/n,
                cer_percent=100*sum(operations.values())/n,operations=dict(operations),groups=groups)


if __name__=="__main__":
    ref=reference()
    mask=mask_reference(ref)
    (LAB/"占位字位清单.json").write_text(json.dumps([dict(reference_position=i+1,page=p,column=c,context=s)
                        for i,(p,c,s) in sorted(mask.items())],ensure_ascii=False,indent=1),encoding="utf-8")
    for label in ("原最佳自动稿","通古复读","双模型重文展开","已有参照校读稿"):
        pages=json.loads((LAB/f"{label}.json").read_bytes())["pages"]
        report=measure(pages,ref,mask)
        (LAB/f"{label}_免占位评测.json").write_text(json.dumps(report,ensure_ascii=False,indent=1),encoding="utf-8")
        print(label,{k:v for k,v in report.items() if k not in ("groups","operations")})
