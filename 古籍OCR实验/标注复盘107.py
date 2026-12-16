"""用本卷第107版的标注快照复算结果，不读写浏览器、工作台或核验页面。"""
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path

from 评测 import alignment, clean


ROOT=Path(__file__).resolve().parent
LAB=ROOT/"结果/卷三十三复验"
DEST=LAB/"人工核验"
OUT=DEST/"第107版标注分析"
VIEWS=("原始分栏","折栏","版面块")


def read(path):
    return json.loads(path.read_bytes())


def aligned(text,reference):
    trace=list(alignment(reference,text))
    return sum(op!="=" for op,_,_ in trace),{i:(op,j) for op,i,j in trace if op!="I"}


def evidence(text,positions,i):
    op,j=positions[i]
    # 同一实字两侧各要求在三字范围内至少有一字相合，降低重复字错配的影响。
    anchored=all(any(positions.get(i+d*step,("",))[0]=="=" for step in (1,2,3)) for d in (-1,1))
    return ("∅" if op=="D" else text[j]),(op=="=" and anchored)


def main():
    data=read(OUT/"续集第三十三卷_第107版_直比判读.json")
    paths=[DEST/"直比清单.json",*sorted((DEST/"直比归档").glob("第107版-*.json"))]
    meta=next(m for m in map(read,paths) if m["pack"]==data["pack"])
    assert meta["unit"]==data["unit"] and meta["revision"]==data["revision"]==107
    raw=(ROOT/"结果/第107版点校稿.txt").read_bytes()
    assert sha256(raw).hexdigest()==meta["raw_sha256"]
    ref=clean(raw.decode("utf8"))
    assert meta["reference"]==ref
    entries=meta["entries"]
    final="".join(c[1] for e in entries for c in e["cells"])
    assert sha256(final.encode()).hexdigest()==meta["restored_sha256"]
    cases=meta["cases"]
    decisions=data["decisions"]
    assert set(decisions)=={c["id"] for c in cases}
    assert Counter(x["mode"] for x in decisions.values())=={"keep":60,"defer":14}
    assert aligned(final,ref)[0]==len(cases)==74
    n=len(ref)
    assert n==2368
    keep=[c for c in cases if decisions[c["id"]]["mode"]=="keep"]
    defer=[c for c in cases if decisions[c["id"]]["mode"]=="defer"]
    assert all(c["old"] for c in defer)
    valid=n-len(defer)
    types=Counter(c["char"] for c in keep)
    pairs=Counter((c["old"],c["options"][0]) for c in keep)
    assert len(types)==47 and len(pairs)==51
    assert Counter(c["category"] for c in keep)=={"异读待核":23,"字形待核":18,"漏字":9,"多字":10}
    model=(DEST/meta["ocr"]).parent
    assert sha256("".join(map(clean,read(DEST/meta["ocr"])["pages"])).encode()).hexdigest()==meta["ocr_sha256"]
    views={}
    for name in VIEWS:
        text="".join(map(clean,read(model/(name+".json"))["pages"]))
        count,pos=aligned(text,ref)
        views[name]=(text,pos,count)
    flags=data["damage"]
    quality={"suspect":"疑似污损","clear":"可辨","unreadable":"标记无法辨认","none":"未标记"}
    assert Counter(flags.get(c["id"]) for c in defer)=={"suspect":12,"unreadable":2}
    tally=Counter()
    rows=[]
    for c in cases:
        key=c["id"]
        e=entries[c["entry"]]
        confirmed=decisions[key]["mode"]=="keep"
        cell=next(cell for cell in e["cells"] if cell[2]==key)
        found=[]
        reads=[]
        for name,(text,pos,_) in views.items():
            if not c["old"]:
                reads.append("—")
                continue
            letter,hit=evidence(text,pos,c["start"])
            reads.append(letter)
            if hit:
                found.append(name)
        if confirmed and c["old"]:
            tally[len(found)]+=1
        section="题头" if key in e.get("title_ids",[]) else "释文" if e["kind"]=="词条" else e["kind"]
        assert (DEST/c["full"]).is_file()
        context=c["left"][-8:]+"【"+(c["old"] or "∅")+"】"+c["right"][:8]
        verdict="保留点校稿" if confirmed else "暂存疑"
        rows.append([key,e["name"],section,c["page"],c["column"],verdict,decisions[key].get("from",107),
                     c["category"],quality[flags.get(key,"none")],c["old"] or "∅",cell[4] or "∅",cell[1] or "∅",
                     *reads,"、".join(found) or "—",context,"../"+c["full"]])
    with (OUT/"逐字证据.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f)
        w.writerow(["编号","词条","分区","页","右起栏","判读","判读版本","差异类型","影印状况","点校稿","还原前","还原后",*VIEWS,"与点校稿相符的视图","上下文","整栏原图"])
        w.writerows(rows)
    assert sum(tally.values())==50
    supported=sum(tally.values())-tally[0]
    repeated="、".join(f"{x}（{k} 次）" for x,k in types.most_common() if k>1)
    source=views["原始分栏"][2]
    base=meta["baseline"]["edits"]
    report=f"""# 续集第三十三卷 · 第 107 版人工标注复盘

工作台保存于 {meta['saved']}。PaddleOCR-VL 1.8 合并稿已进行读序校正和重文还原。对照时忽略标点、空白，保留原字形。依据 [74 条判读快照](续集第三十三卷_第107版_直比判读.json) 和 [逐字证据](逐字证据.csv) 复算。判读快照限本版，不包含更早版本已消失的差异。

## 准确率

|统计范围|错误或差异|分母|结果|
|---|---:|---:|---:|
|全卷与点校稿严格比较|74|2368|一致率 {1-74/n:.2%}|
|排除 14 个暂存疑字位，按人工确认计|60|2354|逐字准确率 {1-60/valid:.2%}|
|同一字只算一次，排除暂存疑|47|2354|去重错误率 {47/valid:.2%}|
|同一字只算一次，沿用全卷分母|47|2368|去重错误率 {47/n:.2%}|

逐字准确率按 1 −（替换＋漏字＋多字）÷ 参考字数计算。全部 74 处都已标注，60 处保留点校稿，14 处暂存疑（8 处漏字、6 处异读）。暂存疑都有对应的参考字位。只复核了存在差异的字位，两个文本同时出错仍可能漏检。若仅改变 14 处存疑的归属，全卷准确率介于 {1-74/n:.2%} 和 {1-60/n:.2%}。

重复出错的字有{repeated}。按点校稿字去重，多出的字按 OCR 字去重。若按具体的「原字 → 误读」组合统计，则有 51 种。例如「三」既漏过，也被读成「二」。达到 1% 目标，现有分母最多允许 23 处，逐字还需减少 37 处，按字种还需减少 24 种。

## 识别环节

|阶段|差异数|与点校稿一致率|
|---|---:|---:|
|1.8 原始分栏，符号未展开、体例未处理|{source}|{1-source/n:.2%}|
|合并稿，按页面原规则对已确认的叠字符作等价处理|{base}|{1-base/n:.2%}|
|读序校正和重文还原后，全部字位计分|74|{1-74/n:.2%}|

原始分栏含版面及符号差异，不能据此推断纯字形识别能力。后两阶段合计减少 {base-74} 处差异，包含读序修正。人工复盘没有更改 OCR 输出。

## 已确认的 60 处

|类型|数量|占比|例子|
|---|---:|---:|---|
|现有字形表命中的替换|18|30.0%|决 → 決 5 次，皐 → 臯、龐 → 龎、曽 → 曾、説 → 說各 2 次|
|其余替换|23|38.3%|晝 → 書、臼 → 曰、三 → 二，也含字形表尚未覆盖的差别|
|漏字|9|15.0%|拾瀋漏「注」，三告投杼漏「三」，楊敞猶與漏「楊敞」|
|多字|10|16.7%|一卷十、明當千里公篇、子|

以上四类互斥。字形候选仍按你的判读计错。即便单独放宽这 18 处，仍有 42 处，错误率 {42/valid:.2%}。以下原因可重叠。

1. **已有正确读数在合并或后处理中丢失。** 在 41 个替换和 9 个漏字中，{supported} 处至少有一种 1.8 视图与点校稿相符，其中 {tally[3]} 处三种视图均相符。其余 {tally[0]} 处没有找到满足条件的正确候选。原始分栏、折栏、版面块各自与整卷对齐，要求左右三字内各有一字匹配。它们来自同一模型，不能当作三次独立判读。对齐仍有误配风险。
   - [A008 拾瀋](../原图/p01-c09.png) 三份读数都保留「注」，合并稿漏掉。[A052 三告投杼](../原图/p03-c12.png) 原始分栏与版面块均作「非特三人」，最终成了「非特二人」。
2. **连续多字集中在两个局部。** [A034–036 迃回](../原图/p02-c10.png) 原图「臨事」后是竖划，合并稿混入「一卷十」，还原后仍残留。[A068–073 周茂叔通書](../原图/p05-c04.png) 原始分栏只读一遍，版面块重复「明何啻千里公明篇」，合并后残留「明當千里公篇」。两个片段占 10 个多字中的 9 个。
3. **字形保真与细笔画。** [A001 晝 → 書](../原图/p01-c04.png) 三种视图同误。部分差别源于字形选择，另一些会改变文义。应保留原字形，另设通读对照层。不要全局替换「三、二」等实字。
4. **残损和小字。** 14 个暂存疑字位中 12 个带疑似污损提示、2 个标为无法辨认。它们全部集中在焦頭爛額（4）、黄絹幼婦（8）、毛遂按劒（2）。[题头残损](../原图/p02-c03.png) 还会影响[后文竖划展开](../原图/p02-c04.png)。另有 5 处保留点校稿的字位带疑似污损提示，仍计错。污损提示含程序预标，不等同于人工认定。
5. **跨栏题头。** [A049 第 3 页右起第 9 栏](../原图/p03-c09.png) 末尾有「三」，[下一栏](../原图/p03-c10.png) 从「告投杼」开始。若只看下一栏，题头会缺首字。41 个词条题头共 120 个字位，其中 5 处确认差异，2 处存疑。

## 下一轮建议

先用原始分栏和版面块交叉核对成段多字，再对有原始正确候选的位置检查合并时的取舍。只有缺乏正确候选的字位才优先重切图、放大和复识。用另一卷验证规则，避免把本卷点校稿直接写回识别流程。存疑位置应另查同版影本，保留人工判读。

## 全部差异与原图

原图按栏定位。∅ 表示空位。三种原始读数的对应位置取自自动对齐，最终多字没有参考字位，留作片段复核。

|编号|词条|点校稿 → OCR|原始分栏 / 折栏 / 版面块|人工判读|影印状况|页 · 右起栏|
|---|---|---|---|---|---|---|
"""
    for row in rows:
        report+=f"|{row[0]}|{row[1]}|{row[9]} → {row[11]}|{' / '.join(row[12:15])}|{row[5]}|{row[8]}|[{row[3]} · {row[4]}]({row[-1]})|\n"
    (OUT/"准确率与错因.md").write_text(report,encoding="utf8")
    print("三种视图中有几种能读对",tally,"已生成",OUT)


if __name__=="__main__":
    main()
