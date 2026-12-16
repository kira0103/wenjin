"""先定位点校稿的词条，再在各条内对齐。所有坐标均为去标点后的 Unicode 字位。"""
from 评测 import alignment, clean
from 字位判定 import FORM_SETS

# 只在预估分界时为异体字提供定位线索。条内读数、计分和页面均保留原字。
BOUNDARY_FORMS = str.maketrans({ch:forms[0] for forms in (*FORM_SETS,"修脩") for ch in forms})


def segments(raw):
    """一个题头和紧随的正文同属一段，缩进的篇、栏名另外保留。"""
    parts = []
    for line in raw.splitlines():
        text = clean(line)
        if not text:
            continue
        tokens = line.split(maxsplit=1)
        heading = line.startswith("　") and len(text) <= 30
        title = not heading and len(tokens) == 2 and len(clean(tokens[0])) <= 14
        if parts and not heading and not title and parts[-1]["kind"] != "栏题":
            parts[-1]["text"] += text
            continue
        kind = "词条" if title else "栏题" if heading else "正文"
        name = tokens[0] if title else text if heading else (
            parts[-1]["name"] if parts else text[:8])
        parts.append(dict(name=name,kind=kind,text=text,title_length=len(clean(name)) if title else 0))
    if not parts:
        raise ValueError("点校稿为空，不能生成对照")
    return parts


def align_part(a, b, mask):
    """漏掉竖划的代价低于漏掉实字。代价只选路径，不用于计算差错数。"""
    prev = [10*j for j in range(len(b)+1)]
    path = [bytearray([2]*(len(b)+1))]
    for i, ch in enumerate(a):
        gap = 2 if i in mask else 10
        cur = [prev[0]+gap]
        row = bytearray([1])
        for j, read in enumerate(b):
            sub = prev[j] + (0 if ch == read else 6 if i in mask else 10)
            drop, add = prev[j+1]+gap, cur[j]+10
            best = min(sub,drop,add)
            cur.append(best)
            row.append(0 if best == sub else 1 if best == drop else 2)
        prev = cur
        path.append(row)
    i,j = len(a),len(b)
    reverse = []
    while i or j:
        step = path[i][j]
        if step != 2:
            i -= 1
        if step != 1:
            j -= 1
        op = "D" if step == 1 else "I" if step == 2 else "=" if a[i] == b[j] else "S"
        reverse.append((op,i,j))
    return list(reversed(reverse))


def align_entries(raw,hyp,mask,headings=(),*,aligner=alignment):
    parts = segments(raw)
    ref = clean(raw)
    assert ref == "".join(p["text"] for p in parts)
    # 初对齐只给出分界候选。词头被漏读时依靠邻字，不能把别处同名引文强挪过来。
    rough = {}
    for op,i,j in aligner(ref.translate(BOUNDARY_FORMS),hyp.translate(BOUNDARY_FORMS)):
        rough.setdefault(i,j)
    starts = []
    i = 0
    for part in parts:
        part["start"] = i
        starts.append(rough[i])
        i += len(part["text"])
    starts.append(len(hyp))
    for k,part in enumerate(parts):
        if not k or part["kind"] != "词条":
            continue
        title = clean(part["name"])
        i,j = part["start"],starts[k]
        # 识别到完整题头时固定开头。重复题头只印一次时，优先对到实字。
        run = len(title)
        duplicate = ref.startswith(title*2,i) and all(x in mask for x in range(i+run,i+2*run))
        if run>=2 and not hyp.startswith(title,j):
            lo = max(starts[k-1],j-3)
            hi = min(starts[k+1]-run,j+3)
            found = [t for t in range(lo,hi+1) if hyp.startswith(title,t)]
            if len(found)==1 and (duplicate or hyp.startswith(part["text"][:run+2],found[0])):
                starts[k] = found[0]
    # 大字区域由影印版独立产生。只在当前分界附近唯一匹配时才固定题头。
    matched={}
    for k,part in enumerate(parts):
        if part["kind"]!="词条":
            continue
        candidates=[h for h in headings if abs(h["start"]-starts[k])<=4
                    and (not k or h["start"]>=starts[k-1]) and h["end"]<=starts[k+1]]
        exact=[h for h in candidates if h["start"]==starts[k]]
        if exact:
            candidates=exact
        if len(candidates)==1 and (k or candidates[0]["start"]==0):
            h=candidates[0]
            if k and k-1 in matched and matched[k-1]["end"]>h["start"]:
                continue
            matched[k]=h
            starts[k]=h["start"]
    trace = []
    for k,(part,j,end) in enumerate(zip(parts,starts,starts[1:])):
        i = part["start"]
        part.update(out_start=j,out_end=end,first=len(trace))
        h=matched.get(k)
        if h:
            a,b=part["title_length"],h["end"]
            part["heading"]=h
            title=align_part(part["text"][:a],hyp[j:b],set())
            trace.extend((op,x+i,y+j) for op,x,y in title)
            part["title_cells"]=len(title)
            i+=a
            j=b
        limit=part["start"]+len(part["text"])
        local = align_part(ref[i:limit],hyp[j:end],{n-i for n in mask if i<=n<limit})
        trace.extend((op,x+i,y+j) for op,x,y in local)
        part["last"] = len(trace)
    assert [i for op,i,j in trace if op!="I"] == list(range(len(ref)))
    assert [j for op,i,j in trace if op!="D"] == list(range(len(hyp)))
    return parts,trace
