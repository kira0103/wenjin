"""第15版白名单勘误，只改用户确认的具体位置，保留原库与标点。"""
import json
from 同字误差 import LAB, OUT, reference
from 评测 import clean

CASES=[
    (1,3,"性行門遲鈍","事","理發揮遲者速之對","性","栏目题"),
    (1,6,"事類有悔六","二","盱豫悔遲有悔","四","六四"),
    (2,12,"種種遲后山疑惑","事","理發揮疑生于不明","性","栏目题"),
]


def reviewed(ref):
    result=list(ref)
    audit=[]
    for p,c,left,old,right,new,label in CASES:
        phrase=left+old+right
        if phrase not in ref:
            # 工作台已采纳，或编辑改写了这一段，均按工作台现文保留。
            continue
        assert ref.count(phrase)==1,(p,c,phrase)
        pos=ref.index(phrase)+len(left)
        result[pos]=new
        audit.append(dict(page=p,column=c,reference_position=pos+1,old=old,new=new,
                          context=phrase,label=label,authority="用户确认影印读法",image=f"版面异文/p{p}c{c}.png"))
    return "".join(result),audit


if __name__=="__main__":
    ref=reference()
    revised,audit=reviewed(ref)
    original=(OUT/"第15版点校稿.txt").read_text(encoding="utf-8")
    positions=[i for i,ch in enumerate(original) if clean(ch)]
    assert "".join(original[i] for i in positions)==ref
    chars=list(original)
    for row in audit:
        chars[positions[row["reference_position"]-1]]=row["new"]
    assert clean("".join(chars))==revised
    (LAB/"第15版_用户确认勘误副本.txt").write_text("".join(chars),encoding="utf-8")
    (LAB/"用户确认勘误.json").write_text(json.dumps(audit,ensure_ascii=False,indent=1),encoding="utf-8")
