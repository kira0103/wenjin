"""核验每轮保存的全文，生成可离线查看的报告、最佳文本和逐页差异。"""
import base64
from collections import Counter
from datetime import datetime
from hashlib import sha256
from html import escape
from io import BytesIO
import json
from pathlib import Path
from PIL import Image
from 评测 import alignment,clean

ROOT=Path(__file__).resolve().parent
OUT=ROOT/"结果"
PDF=ROOT.parent/"中华再造善本_合璧事类备要/02_影印/按卷_v6/xj-033.pdf"


def independent_distance(a,b):
    # Myers 位向量算法，独立核对评测脚本逐格动态规划的距离。
    if not a:return len(b)
    bits={}
    for i,ch in enumerate(a): bits[ch]=bits.get(ch,0)|(1<<i)
    pos,neg,score=-1,0,len(a)
    top=1<<(len(a)-1)
    for c in b:
        mask=bits.get(c,0)
        x=mask|neg
        h=(((mask&pos)+pos)^pos)|mask
        up=neg|~(h|pos)
        down=pos&h
        score+=bool(up&top)-bool(down&top)
        up=(up<<1)|1
        down<<=1
        pos=down|~(x|up)
        neg=up&x
    return score


def figure(page,box,caption):
    with Image.open(ROOT/f"运行缓存/ocr-vl16/pages/{page}.png") as im:
        image=im.crop(box).convert("RGB")
        buf=BytesIO()
        image.save(buf,format="PNG")
    src=base64.b64encode(buf.getvalue()).decode("ascii")
    return f'<figure><img alt="{caption}" src="data:image/png;base64,{src}"><figcaption>{caption}</figcaption></figure>'


def build():
    reference=(OUT/"第15版点校稿.txt").read_bytes()
    meta=json.loads((OUT/"对照来源.json").read_bytes())
    ref=clean(reference.decode("utf-8"))
    assert meta["revision"]==15 and sha256(reference).hexdigest()==meta["sha256"]
    log=json.loads((OUT/"逐轮记录.json").read_bytes())
    best=None
    streak=0
    rows=[]
    for step in log:
        k=step["round"]
        candidate=json.loads((OUT/f"逐轮/R{k:02d}.json").read_bytes())
        assert len(candidate["pages"])==5 and all(candidate["pages"])
        full="".join(candidate["pages"])
        d=independent_distance(ref,full)
        assert step["N"]==len(ref) and d==step["S"]+step["D"]+step["I"]==step["distance"]
        assert len(full)==len(ref)-step["D"]+step["I"]
        better=best is None or d<best["distance"]
        if better:best=candidate
        streak=0 if better else streak+1
        assert streak==step["stagnant"] and best["distance"]==step["best_distance"]
        delta=(log[k-2]["distance"]-d)*100/len(ref) if k>1 else None
        link=f"逐轮/R{k:02d}.json"
        rows.append(f'<tr class="{"record" if better else ""}"><td><a href="{link}">{k:02d}</a></td>'
          f'<td><b>{escape(step["name"])}</b><small>{escape(step["method"])}</small></td>'
          f'<td>{100*(1-d/len(ref)):.2f}%</td><td>{delta:+.2f}</td>'
          f'<td>{step["S"]}</td><td>{step["D"]}</td><td>{step["I"]}</td><td>{streak}</td></tr>'
          if k>1 else f'<tr class="record"><td><a href="{link}">01</a></td><td><b>{step["name"]}</b>'
          f'<small>{step["method"]}</small></td><td>{100*(1-d/len(ref)):.2f}%</td><td>—</td>'
          f'<td>{step["S"]}</td><td>{step["D"]}</td><td>{step["I"]}</td><td>0</td></tr>')
    assert best and (streak>=10 or best["distance"]==0), "未到停止条件"
    text="\n\n".join(f"〔影印第{i}页〕\n{s}" for i,s in enumerate(best["pages"],1))
    (OUT/"最佳自动识别.txt").write_text(text+"\n",encoding="utf-8")
    hyp="".join(best["pages"])
    owner=[i for i,s in enumerate(best["pages"],1) for _ in s]
    trace=list(alignment(ref,hyp))
    diffs=[]
    i=0
    while i<len(trace):
        if trace[i][0]=="=":
            i+=1
            continue
        _,a,b=trace[i]
        j=i+1
        while j<len(trace) and trace[j][0]!="=": j+=1
        end1,end2=trace[j][1:] if j<len(trace) else (len(ref),len(hyp))
        diffs.append(f"页{owner[min(b,len(owner)-1)]}　对照第{a+1}字　{ref[a:end1] or '∅'} → {hyp[b:end2] or '∅'}"
                     f"　{ref[max(0,a-6):a]}【{ref[a:end1]}】{ref[end1:end1+6]}")
        i=j
    (OUT/"最佳自动识别_差异.txt").write_text("第15版 → 最佳自动识别。∅ 表示该侧为空。\n"+"\n".join(diffs)+"\n",encoding="utf-8")
    assisted=[s for s in (OUT/"影印校读稿.txt").read_text(encoding="utf-8").splitlines() if s and not s.startswith("〔影印第")]
    sd=independent_distance(ref,clean("".join(assisted)))
    assert sd==json.loads((OUT/"评测.json").read_bytes())["影印校读稿"]["edit_distance"]
    n=len(ref)
    rate=lambda d:f"{(1-d/n)*100:.2f}%"
    date=datetime.fromisoformat(meta["created_at"]).astimezone().strftime("%Y-%m-%d %H:%M")
    evidence=figure(1,(1160,305,1289,727),"第 1 页 ·「有悔」下列「六四」，其后竖线代替重复文字。")
    style="""body{margin:0 auto;max-width:1040px;padding:40px 5vw 80px;color:#24231e;background:#fdfbf6;font:16px/1.65 'Microsoft YaHei',sans-serif}
    h1,h2{font-family:'Songti SC',SimSun,serif}h1{font-size:34px;line-height:1.3}h2{margin-top:2em;border-bottom:1px solid #aaa290}
    a{color:#155854;text-underline-offset:3px}table{width:100%;border-collapse:collapse;font-size:14px}th,td{padding:8px 7px;text-align:right;vertical-align:top;border-bottom:1px solid #ddd8cc}
    th{white-space:nowrap}td:nth-child(2),th:nth-child(2){text-align:left;min-width:170px}small{display:block;color:#55564d;font-size:13px}.record{background:#eaf1e7}
    .links a{display:inline-block;margin:0 1.2rem .4rem 0}figure{margin:0}figure img{max-height:260px;max-width:100%}figcaption{font-size:14px}
    summary{cursor:pointer;color:#155854}code{overflow-wrap:anywhere}pre{white-space:pre-wrap;overflow-wrap:anywhere;padding:14px;background:#f0eee6}.scroll{overflow:auto}
    @media print{body{padding:0;background:white}tr,figure{break-inside:avoid}summary{display:none}}"""
    report=f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>《合璧事類備要》续集卷三十三 · OCR 逐轮实验报告</title><style>{style}</style>
    <h1>《合璧事類備要》续集卷三十三<br>OCR 逐轮实验报告</h1>
    <p>5 页宋刻影印 · 第 15 版点校稿 · {n:,} 个计分字符 · NVIDIA GeForce RTX 4070 Ti</p>
    <p>整页直接识别为 <b>{rate(log[0]['distance'])}</b>。第 {best['round']} 轮「{best['name']}」取得最佳自动成绩
    <b>{rate(best['distance'])}</b>，较基线减少 {log[0]['distance']-best['distance']} 次字符编辑。最佳稿对照第 15 版仍有
    {best['S']} 处替换、{best['D']} 个漏字、{best['I']} 个多字。第 {len(log)} 轮结束时连续 {streak} 轮未超过最佳成绩。</p>
    <p class="links"><a href="最佳自动识别.txt">最佳自动识别全文</a><a href="最佳自动识别_差异.txt">最佳稿逐处差异</a>
    <a href="影印校读稿.txt">影印校读稿</a><a href="第15版点校稿.txt">第 15 版原文</a></p>
    <h2>每一轮改了什么</h2><p>浅绿色行首次取得更高成绩。变化列为与上一轮相差的百分点；最后一列累计连续未超最佳的轮数。
    点击轮次可查看当轮的五页识别全文。</p><div class="scroll"><table><thead><tr><th>轮次</th><th>处理方法</th>
    <th>准确率</th><th>变化</th><th>替换</th><th>漏字</th><th>多字</th><th>连续轮数</th></tr></thead>
    <tbody>{''.join(rows)}</tbody></table></div>
    <h2>这些分数怎么读</h2><p>影印原图大小为 2006 × 1536。第 1 轮将五张完整扫描页交给 PaddleOCR-VL-1.6 和官方版面模型。
    分栏实验使用本卷版框和大小字交界坐标，覆盖 62 个有字栏，卷尾题计入。独立的 GPU 读数保留在各轮输入目录中。
    融合和参数试验复用这些读数，在 CPU 上重新选字。涉及外卷的步骤只使用 366 份其他卷文件。
    各轮利用本卷得分选择方案，成绩适用于这五页；其他卷尚待独立验证。</p>
    <p>整卷按页顺序拼接，去掉两侧文本中的 Unicode 标点与空白。以第 15 版为分母，准确率 = 1 −（替换数 + 漏字数 + 多字数）÷ {n}。
    评分保留书名、署名、异体字、版本异文与代字竖线。首尾题的语序差别也会产生编辑距离。报告已用另一种算法逐轮复算距离。</p>
    <h2>回到影印核字</h2><p>例如第 1 页「有悔」，第 15 版作「六二」，影印作「六四」。按约定分母，识成「四」仍计一处差异。
    同栏「遲」下两条竖线承前文「有悔」，模型漏读竖线时会比展开写的点校稿少两个字。这两类差异需要不同的校读判断。</p>{evidence}
    <p>参照第 15 版、逐栏回看原图并展开代字后的校读稿，与第 15 版一致率为 <b>{rate(sd)}</b>，相差 {sd} 次字符编辑。
    校读时采用可编码的通行字形，部分古字和版刻字形仍宜查原图。<a href="影印校读稿_差异.txt">按页栏查校读稿差异</a></p>
    <h2>复核与复现</h2><p>问津点校单元 <code>{meta['unit_id']}</code>，修订 {meta['revision']}，保存时间 {date}。
    导出时 <code>research_units.content</code> 与 <code>unit_versions.content</code> 的第 15 版逐字符相同。
    <a href="对照来源.json">库路径与 SHA-256</a> · <a href="逐轮记录.json">逐轮数值</a> · <a href="跨卷引文依据.json">跨卷候选出处</a> ·
    <a href="../../中华再造善本_合璧事类备要/02_影印/按卷_v6/xj-033.pdf">打开影印 PDF</a></p>
    <details><summary>在项目根目录用 PowerShell 复现</summary><pre>{escape(REPRO)}</pre></details></html>"""
    (OUT/"逐轮实验报告.html").write_text(report,encoding="utf-8")
    print(f"{len(log)} rounds; R{best['round']} {rate(best['distance'])}; {streak} rounds without a record; reviewed {rate(sd)}")


REPRO="""$env:PYTHONUTF8='1'
.venv/Scripts/python.exe 古籍OCR实验/导出对照.py
.venv/Scripts/python.exe 古籍OCR实验/提取原图.py
wsl -d Ubuntu-22.04 -- /root/paddleocr-venv/bin/python /mnt/e/写作软件/古籍OCR实验/整页识别.py
wsl -d Ubuntu-22.04 -- /root/paddleocr-venv/bin/python /mnt/e/写作软件/古籍OCR实验/识别.py
wsl -d Ubuntu-22.04 -- /root/paddleocr-venv/bin/python /mnt/e/写作软件/古籍OCR实验/细分识别.py
wsl -d Ubuntu-22.04 -- env FLAGS_allocator_strategy=auto_growth /root/paddleocr-venv/bin/python /mnt/e/写作软件/古籍OCR实验/多视图识别.py 短段 去底 横排
.venv/Scripts/python.exe 古籍OCR实验/评测.py
.venv/Scripts/python.exe 古籍OCR实验/逐轮实验.py
.venv/Scripts/python.exe 古籍OCR实验/生成报告.py

已完成的识别与逐轮结果会复用。需要从头运行时，把实验代码和影印校读稿复制到新的平行实验目录，
在上述脚本路径中换成新目录名，保持原项目的 PDF、点校库和外卷语料位置。"""

if __name__=="__main__":
    build()
