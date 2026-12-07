"""整卷逐字符 Levenshtein 对齐。替换、漏字、多字都计一个错误。"""
from collections import Counter
import hashlib
import json
from pathlib import Path
import unicodedata

root = Path(__file__).resolve().parent / "结果"
columns = [(p,c) for p in range(1,6) for c in (range(1,15) if p<5 else (1,2,3,4,5,10))]


def clean(text):
    return "".join(c for c in text if not c.isspace() and not unicodedata.category(c).startswith("P"))


def alignment(ref, hyp):
    """回溯优先保留匹配，再依次考虑替换、遗漏、增字。"""
    w = len(hyp)+1
    choices = bytearray((len(ref)+1)*w)
    choices[1:w] = bytes([2])*(w-1)
    prev = list(range(w))
    for i,a in enumerate(ref,1):
        row = [i] + [0]*(w-1)
        offset = i*w
        choices[offset] = 1
        for j,b in enumerate(hyp,1):
            sub = prev[j-1] + (a != b)
            delete, insert = prev[j]+1, row[j-1]+1
            best = min(sub, delete, insert)
            row[j] = best
            choices[offset+j] = 0 if sub==best else (1 if delete==best else 2)
        prev = row
    i,j = len(ref),len(hyp)
    reverse = []
    while i or j:
        op = choices[i*w+j]
        if op == 0:
            i -= 1
            j -= 1
            tag = "=" if ref[i]==hyp[j] else "S"
        elif op == 1:
            i -= 1
            tag = "D"
        else:
            j -= 1
            tag = "I"
        reverse.append((tag, i, j))
    return reversed(reverse)


def source_lines(name):
    if name == "整页OCR":
        rows = [json.loads((root / f"原始整页/p{p:02d}.json").read_bytes())["text"] for p in range(1,6)]
        (root / f"{name}.txt").write_text("\n\n".join(f"〔影印第{p}页〕\n{s}"
                    for p,s in enumerate(rows,1))+"\n",encoding="utf-8")
        return rows
    if name == "影印校读稿":
        return [s for s in (root / f"{name}.txt").read_text(encoding="utf-8").splitlines()
                if s.strip() and not s.startswith("〔影印第")]
    folder = {"整栏OCR":"原始分栏", "细分OCR":"细分分栏"}[name]
    rows = []
    for page,column in columns:
        data = json.loads((root / folder / f"p{page:02d}-c{column:02d}.json").read_bytes())
        assert (data["page"], data["column"]) == (page,column)
        rows.append(data["text"])
    pages = ["〔影印第%d页〕\n" % p+"\n\n".join(s for (n,c),s in zip(columns,rows) if n==p)
             for p in range(1,6)]
    (root / f"{name}.txt").write_text("\n\n".join(pages)+"\n",encoding="utf-8")
    return rows


def evaluate(name, ref):
    lines = [clean(s) for s in source_lines(name)]
    loc = [(p,0) for p in range(1,6)] if name=="整页OCR" else columns
    assert len(lines)==len(loc)
    hyp = "".join(lines)
    pos = [col for col,line in zip(loc,lines) for _ in line]
    trace = list(alignment(ref,hyp))
    count = Counter(t for t,i,j in trace)
    errors = count["I"]+count["D"]+count["S"]
    details = []
    start = 0
    while start<len(trace):
        tag, i,j = trace[start]
        if tag=="=":
            start+=1
            continue
        end = start+1
        while end<len(trace) and trace[end][0]!="=":
            end+=1
        a,b = trace[end][1:] if end<len(trace) else (len(ref),len(hyp))
        page,column = pos[min(j,len(pos)-1)]
        locator = f"页{page}" + (f" 栏{column:02d}" if column else "")
        details.append(f"{locator}　对照位置{i+1}　{ref[i:a] or '∅'} → {hyp[j:b] or '∅'}"
                       f"　上下文　{ref[max(0,i-6):i]}【{ref[i:a]}】{ref[a:a+6]}")
        start=end
    (root / f"{name}_差异.txt").write_text(
        "左侧为第15版，右侧为本次输出。页栏号为对齐落点。栏号从右向左。∅ 表示该侧无字。\n"
        +"\n".join(details)+"\n",encoding="utf-8")
    return dict(reference_length=len(ref),output_length=len(hyp), matches=count["="],
                substitutions=count["S"],deletions=count["D"],insertions=count["I"],
                edit_distance=errors,CER=errors/len(ref),one_minus_CER=1-errors/len(ref))


if __name__ == "__main__":
    data = (root / "第15版点校稿.txt").read_bytes()
    meta = json.loads((root / "对照来源.json").read_bytes())
    assert meta["revision"]==15 and meta["sha256"]==hashlib.sha256(data).hexdigest()
    ref = clean(data.decode("utf-8"))
    report = {name:evaluate(name,ref) for name in ("整页OCR","整栏OCR","细分OCR","影印校读稿")}
    (root / "评测.json").write_text(json.dumps(report, ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
