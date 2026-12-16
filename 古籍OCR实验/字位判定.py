"""书写方式与正文编辑分别计数。规则只用于评分，不回填识别结果。"""
from collections import Counter, defaultdict

from 评测 import alignment, clean

# 每个定位串均来自已核实的版面。只接受定位串中第二个叠字的符号读法。
REPEATS = (
    (1, 4, "去魯曰遲遲吾行", "遲", "D004"),
    (4, 3, "年報楊敞敞驚懼", "敞", "D095"),
)

# 仅作复核提示，不据此免分。形近、通用、通假均可能涉及具体语境。
FORM_SETS = ("内內", "臯皐皋", "決决", "寬寛", "録錄", "脱脫", "説說", "髙高",
             "牆墻", "恥耻", "曽曾", "龐龎", "劒劍", "寶寳", "既旣", "隂陰",
             "黙默", "久乆", "答荅", "葢蓋", "厮廝", "歴歷", "乗乘", "逺遠", "為爲")


def repeat_sites(ref):
    sites = {}
    for page, column, phrase, char, case in REPEATS:
        if ref.count(phrase) == 1:
            offset = ref.index(phrase) + phrase.index(char * 2) + 1
            sites[offset] = dict(page=page, column=column, case=case)
    return sites


def duplicate_omissions(ref, mask, trace):
    """相同的题头及竖划展开词只读到一次时，把漏位归到竖划上。"""
    matched = {i: (op,j) for op,i,j in trace if op != "I"}
    shifted = set()
    for start in sorted(mask):
        if start - 1 in mask:
            continue
        end = start + 1
        while end in mask:
            end += 1
        left = start - (end-start)
        if left < 0 or ref[left:start] != ref[start:end]:
            continue
        j = matched[start][1]
        if all(matched[k] == ("D",j) for k in range(left,start)) and all(
                matched[k] == ("=",j+k-start) for k in range(start,end)):
            shifted.update(range(left,start))
    return shifted


def evaluate(pages, ref, mask, *, trace=None, require_restored=False):
    hyp = "".join(map(clean, pages))
    if trace is None:
        trace = list(alignment(ref, hyp))
    if require_restored:
        # 还原稿按成文结果逐字验收。即使原位印有符号，错填和漏填也要计分。
        mask=set()
    sites = {} if require_restored else repeat_sites(ref)
    shifted = duplicate_omissions(ref, mask, trace)
    groups = defaultdict(list)
    operations, categories = Counter(), Counter()
    ignored = []
    previous = None
    for op,i,j in trace:
        last = previous
        previous = (op,i,j)
        if op == "=":
            continue
        a = ref[i] if op != "I" else ""
        b = hyp[j] if op != "D" else ""
        row = dict(op=op, ref=a, out=b, ref_pos=i+1, out_pos=j+1,
                   context=ref[max(0,i-7):i]+"【"+a+"】"+ref[i+len(a):i+len(a)+7])
        if op != "I" and i in mask:
            reason = "竖划占位"
        elif op == "I" and (i in mask or i-1 in mask) and b in "|丨〡":
            reason = "竖划符号"
        elif op == "D" and i in shifted:
            reason = "题头与竖划展开词重合"
        elif (op == "S" and i in sites and b in "二〻々" and
              last == ("=",i-1,j-1) and hyp[j-1] == a):
            reason = "重文号等价"
            row.update(sites[i])
        else:
            reason = None
        if reason:
            ignored.append(dict(row, reason=reason))
            continue
        category = {"D":"漏字", "I":"多字", "S":"异读待核"}[op]
        if op == "S" and any(a in forms and b in forms for forms in FORM_SETS):
            category = "字形待核"
        groups[a or b].append(dict(row, category=category))
        operations[op] += 1
        categories[category] += 1
    n = len(ref)-len(mask)
    edits = sum(operations.values())
    assert edits+len(ignored) == sum(op != "=" for op,_,_ in trace)
    return dict(N=n, threshold=n//100, placeholder_chars=len(mask),
                edits=edits, types=len(groups), type_percent=100*len(groups)/n,
                cer_percent=100*edits/n, operations=dict(operations), categories=dict(categories),
                exclusions=dict(Counter(x["reason"] for x in ignored)), ignored=ignored,
                groups=dict(sorted(groups.items(), key=lambda x:(-len(x[1]),x[0]))))
