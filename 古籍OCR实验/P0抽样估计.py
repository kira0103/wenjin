"""冻结抽样和初判，只读指定 P0 核验清单。"""
from collections import Counter
from pathlib import Path
from html import escape as esc
import hashlib,json,math,random,csv

ROOT=Path(__file__).resolve().parent
OUT=ROOT/"结果/跨卷复测"
SEED=20261213
# 保守的字形归并情景。台臺、已巳、揚楊、于於、歴曆、著着等不自动归并。
FAMILIES="""来來 既旣 蘂蕊 眀明 嵗歲歳 隠隱 説說 徃往 凡凢 盖蓋葢 圡土 嘗甞 艶艷 随隨 宫宮 寜寕寧 掲揭 夀壽 軰輩 瑶瑤 将將 毁毀 乘乗 歩步 覺斍 徳德 焼燒 减減 郷鄉 壊壞 壌壤 参參 属屬 増增 黒黑 争爭 真眞 萬万 緑綠 久乆 焕煥 晋晉 遠逺 醖醞 曾曽 黄黃 揺搖 聴聽 静靜 鳬鳧 呉吳 蚕蠶 贊賛 昻昂 關関 歸帰 體体躰 无無 强強 秃禿 遥遙 齊斉 舍舎 處処 答荅 高髙 様樣 世丗 𢃄帶帯 毎每 畧略 盗盜 㳂沿 學斈 懐懷 錄録 總揔摠緫 職聀 衞衛 劔劒劍 禄祿 悦恱悅 繼継 𤼵發 凉涼 廪廩 疏䟽 青靑 𫎇蒙 麤麄 髪髮 荆荊 陰隂 𤨏瑣 貎貌 富冨 迴廻 祕秘 緣縁 算筭 寳寶 鼔鼓 賴頼 收収 羌羗 溫温 溉漑 寇冦 歴歷 兖兗 鎮鎭 縕緼 内內 啟啓 龎龐 臯皐 濟済 塩鹽 穎頴 為爲 覧覽 覇霸 恵惠""".split()
SIZES={"防字":12,"其他异读":36,"漏位多位":12,"字形组":12}
def group(c):
    a,b=c["old"],c["options"][0]
    if b=="|":return "未展开"
    if not a or not b:return "漏位多位"
    if a=="防":return "防字"
    if any(a in g and b in g for g in FAMILIES):return "字形组"
    return "其他异读"


def get(k):
    p=OUT/k/"通用P0"
    m=json.loads((p/"直比清单.json").read_bytes())
    keys={g:[] for g in [*SIZES,"未展开"]}
    for c in m["cases"]:keys[group(c)].append(c)
    sample=[]
    for g,n in SIZES.items():
        drawn=random.Random(f"{SEED}-{k}-{g}").sample(keys[g],n)
        sample.extend(sorted(drawn,key=lambda c:c["out_pos"]))
    return p,m,keys,sample


def volumes():
    return [Path(v["pdf"]).stem for v in json.loads((OUT/"抽样.json").read_bytes())["volumes"]]

from 跨卷初析 import omissions, STYLE, csvfile

LABELS={"A":"稿本疑点或异文","B":"倾向 OCR 有误","X":"两边均存疑","G":"字形偏 OCR","F":"字形偏稿本","R":"按题头展开有据","E":"书目标签","U":"暂存疑"}
TIPS={
"bj-023":"先核“潔白可愛”两处和同卷多次出现的“茶防”。识别侧优先检查“瓊蘂”取错题头、栏边漏字和已巳混读。揚州与楊州要看木旁或手旁，不能整卷替换。",
"bj-068":"先按鸟名分组核对。鵁鶄在多栏复现，另一组鸂鶒却被识作鴻鵠或鵝。优先用同卷大字、框题与小字互证，再查“悒悒”之类短划被识成数字、重复插入子美等问题。",
"hj-060":"先查跨栏竖划和漏补题头。次王公、節度軍州三印有整组漏位，庭樹后应看戟架。再用上下文和字形复核已巳、傅傳。卷末书目标签单列，保留真实卷题差异。"}
def band(k,base,n,strata):
    # Jeffreys 先验，只对未抽中的字位模拟。已判字位保持固定。
    rng=random.Random(f"{SEED}/{k}")
    values=[]
    for _ in range(12000):
        extra=0
        for total,size,yes in strata:
            extra+=yes+rng.binomialvariate(total-size,rng.betavariate(yes+.5,size-yes+.5))
        values.append(100*(1-(base-extra)/n))
    values.sort()
    return [round(values[i],2) for i in (300,11699)]


def analyse(k,data):
    p,m,keys,sample=get(k)
    check=hashlib.sha256(json.dumps({a:b for a,b in m.items() if a!="pack"},ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    if data["seed"]!=SEED or check!=m["pack"] or check!=data["pack"]:
        raise ValueError(k+" 已换版，不能套用旧初判")
    assert [c['id'] for c in sample]==list(data['sample'])
    notes=data["sample"]|data["extra"]
    cases=m['cases']
    s=m['score']
    N,D=s["N"],s["edits"]
    assert len(cases)==D and len(m['reference'])==N
    cells={x[2]:x for e in m['entries'] for x in e['cells'] if x[2]}
    missing=set().union(*(omissions(e) for e in m['entries']))
    def tag(c):return notes.get(c["id"]," ")[0]
    def bucket(c):
        if c['old']=='丨':return "稿中竖划"
        if tag(c)=='E':return "书目标签"
        return group(c)
    exact={"稿中竖划","书目标签","防字"}
    assert set(notes)==({c['id'] for c in cases if bucket(c) in exact}|set(data["sample"]))
    rows=[]
    sizes=Counter()
    distribution={}
    for c in cases:
        g=bucket(c)
        sizes[g]+=1
        a,b=c['old'],c['options'][0]
        i=c['id']
        code=tag(c)
        x=cells[i]
        assert [a,b]==x[:2]
        issue=("仍是竖划" if b=="|" else "题头疑漏补" if i in missing else "展开后有差异" if x[3]=="竖划" else "")
        if code==" ":continue
        counter=distribution.setdefault(g,Counter())
        counter[code]+=1
        name=m['entries'][c['entry']]['name']
        path=f'{k}/通用P0/'
        assert (p/c['full']).is_file()
        rows.append(dict(id=i,code=code,group=g,issue=issue,name=name,note=notes[i][2:],page=c['page'],column=c['column'],
              a=a or '∅',b=b or '∅',left=c["left"],right=c["right"],ol=c["ocr_left"],orr=c["ocr_right"],
              link=path+'逐条核验.html#case='+i+'&pack='+m['pack'][:16],pic=path+c['full'],random=i in data["sample"]))
    assert len(rows)==len(notes)
    stats=Counter(r['code'] for r in rows)
    exclude=stats["E"]
    assert not exclude or (m["reference"].endswith("<子部類書類古今合璧事類備要>") and
        [c["start"] for c in cases if tag(c)=="E"]==list(range(N-exclude,N)) and
        all(not c["options"][0] for c in cases if tag(c)=="E"))
    n=N-exclude
    def project(normal):
        fixed=0
        strata=[]
        for g,total in sizes.items():
            if g in ("未展开","书目标签"):continue
            counts=distribution[g]
            size=sum(counts.values())
            yes=sum(counts[t] for t in ("AGRF" if normal else "AGR"))
            if g in exact:
                assert total==size
                fixed+=yes
            elif normal and g=="字形组":fixed+=total
            else:strata.append((total,size,yes))
        pending=D-exclude-fixed
        mistakes=pending-sum(total*yes/size for total,size,yes in strata)
        return dict(percent=round(100*(1-mistakes/n),2),interval=band(k+str(normal),pending,n,strata),
                    residual=round(mistakes,1),to99=math.ceil(mistakes)-n//100)
    def real(c):return bucket(c) not in {"书目标签","稿中竖划","防字","字形组"}
    def restored(c):return cells[c['id']][3]=="竖划" and c['options'][0]!="|"
    marked=[c for c in cases if real(c) and (restored(c) or c['id'] in missing or c['options'][0]=="|")]
    focus=Counter("仍是竖划" if c["options"][0]=="|" else "题头疑漏补" if c["id"] in missing else "展开待查" for c in marked)
    assert focus['仍是竖划']==sizes['未展开']
    summary=dict(key=k,title=m['title'],version=m['revision'],pack=m['pack'],N=N,D=D,n=n,raw=round(100*(1-D/N),2),
                 seen=len(rows),stats=stats,distribution=distribution,sizes=sizes,scan=project(False),content=project(True),
                 onlyA=round((1-(D-stats['A'])/N)*100,2),focus=focus,focus_max=round(100*len(marked)/n,2),
                 sample=sum(r['random'] for r in rows))
    work=[[c['id'],m['entries'][c['entry']]['name'],c['old'],c["options"][0],c['page'],c['column'],
           "未展开" if c["options"][0]=="|" else "题头疑漏补" if c["id"] in missing else "展开待查",
           LABELS.get(tag(c),'未初判'),notes.get(c["id"],"")[2:],
           c['left']+'【'+(c['old'] or '∅')+'】'+c['right'],c['ocr_left']+'【'+(c['options'][0] or '∅')+'】'+c['ocr_right']] for c in marked]
    return summary,rows,work

def pct(v):return f'{v:.2f}%'


def render(results):
    parts=['''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>三卷影印初判与预计准确率</title><style>''',STYLE,'''
main{max-width:1200px}.wide{overflow:auto}.wide table{min-width:880px}
strong,mark{color:#803a1e}mark{background:#ffe0b6;padding:1px 3px}
strong{font-size:19px}summary{font-weight:600}#filter{position:sticky;top:0;background:#f7f5ef;padding:8px 0;border-bottom:1px solid #9e907a}
#items article{display:block;background:transparent;border-bottom:1px solid #d7d1c3;padding:16px 0}
#items article[hidden]{display:none}.meta{display:flex;gap:6px 18px;flex-wrap:wrap;align-items:baseline}
.line{font:21px/1.65 SimSun,serif;overflow-wrap:anywhere}.line small{display:inline-block;width:5em}
.preview{max-height:60vh;overflow:auto;background:#eae6de;text-align:center}.preview img{width:196px;vertical-align:top}
#items p{margin:5px 0}a{cursor:pointer}small{font-family:"Microsoft YaHei",sans-serif}
@media(max-width:640px){#filter{position:static}.line{font-size:19px}.line small{display:block}}
</style><main><nav><a href="跨卷对照.html">返回跨卷对照</a><a href="#review">查看稿本疑点</a><a href="#method">估算方法</a><a href="通用P1复测.html">查看 P1 分轮复测与最新估算</a></nav>
<h1>三卷影印初判与预计准确率</h1>
<p>2026 年 12 月 13 日 · 通用 P0 快照。逐卷估算，所有判断仅供复核。工作台正文、人工判读和 OCR 输出均保持原样。每个差异字位单独计数。</p>
<div class="wide"><table><tr><th>卷次</th><th>直比差异 / 字数</th><th>直比相符率</th><th>已看字位</th><th>稿本疑点</th><th>只采纳这些疑点</th><th>预计近印本</th><th>预计内容相符</th></tr>''']
    for s,rows,work in results:
        parts.append(f"""<tr><td>{s['title']} v{s['version']}</td><td>{s['D']} / {s['N']}</td>
<td>{pct(s['raw'])}</td><td>{s['seen']}</td><td><a href="#review" data-choose="{s['key']}">{s['stats']['A']} 位</a></td>
<td>{pct(s['onlyA'])}</td><td>{pct(s['scan']['percent'])}</td><td><strong>{pct(s['content']['percent'])}</strong></td></tr>""")
    parts.append('''</table></div>
<p>“只采纳这些疑点”只抵扣逐位看过、影印更支持 OCR 的稿本疑点，保持原字数。“预计近印本”按影印和题头估算。“预计内容相符”还允许指定字形互通。后两项包含外推，不能当作人工复评或模型提分。</p>
<h2>先查哪些问题</h2><p>下表将未展开、疑似整段漏补、展开仍有差异分开，已移出稿中竖划、书目标签、防字和字形组。上限假设表中每一位都能修对。与上面的预计分数有重叠，不能相加。</p>
<div class="wide"><table><tr><th>卷次</th><th>仍是竖划</th><th>题头疑漏补</th><th>展开待查</th><th>最多影响</th><th>复查重点</th></tr>''')
    for s,rows,work in results:
        k=s['key']
        parts.append(f"""<tr><td><a href="{k}/通用P0/重文复查.csv" download>{s['title']} · {len(work)} 位</a></td>
<td>{s['focus']['仍是竖划']}</td><td>{s['focus']['题头疑漏补']}</td><td>{s['focus']['展开待查']}</td><td>{s['focus_max']:.2f} 个百分点</td><td>{TIPS[k]}</td></tr>""")
    parts.append('''</table></div><p>点击卷名下载复查表。通用流程可先用原图定位竖划，核对同条题头、划数与前后实字，跨栏时接续，再用同卷重复字形复核。点校稿仅供评估，避免把答案带进识别。</p>
<details id="method"><summary>各卷估算、区间与抽样明细</summary>
<p>每卷按固定种子 20261213 分层无放回抽取 72 位，防字 12、其他异读 36、漏位多位 12、字形组 12。再补看所有剩余防字、稿中竖划与卷尾书目标签。三类按实数计，移出其他层的样本与总体。后集卷六十的书目标签 15 位从两种预计口径的差异和分母中同时去掉，卷题本身仍参与。25 个稿中竖划中 22 个与题头相符，另 3 个涉及御字错位，仍扣分。OCR 单独留下的竖划一律扣分。</p>
<p>预计相符率 = 1 −（正文差异 − 预计可接受字位）÷ 正文字数。每层预计可接受字位 = 该层总数 × 已看可接受比例。近印本接受稿本疑点、字形偏 OCR 和有据展开。内容口径再接受字形偏稿本，并假设预设字形组全部可通用，包括组内未辨清的字形。其他暂存疑、两边均存疑和倾向 OCR 有误均扣分。全卷相同位置假设正确，不能检出两边同错。重复字、连带错位按字位计，修订后重新对齐可能改变差异数。</p>
<p>括号内为约 95% 模型区间。每个抽样层以 Jeffreys 先验建立二项模型，仅对未看字位模拟 12,000 次。区间未包含初判失误、版本差异、同组连错或字形政策带来的不确定性。距 99% 为按点估计仍需消除的差异数。</p>''')
    for s,rows,work in results:
        parts.append(f'<h3>{s["title"]} · 正文 {s["n"]} 字</h3>')
        for t,lab in [('scan','近印本'),('content','内容相符')]:
            v=s[t]
            parts.append(f'<p>{lab} {pct(v["percent"])}（{pct(v["interval"][0])} 至 {pct(v["interval"][1])}），预计仍有 {v["residual"]:.1f} 位差异，距 99% 约 {v["to99"]} 位。</p>')
        parts.append('<div class="wide"><table><tr><th>分层</th><th>总位数</th><th>已看</th>'+''.join(f'<th>{name}</th>' for name in LABELS.values())+'</tr>')
        for groupname,total in s["sizes"].items():
            counts=s["distribution"].get(groupname,{})
            parts.append(f'<tr><td>{groupname}</td><td>{total}</td><td>{sum(counts.values())}</td>'+''.join(f'<td>{counts.get(code,0)}</td>' for code in LABELS)+'</tr>')
        parts.append('</table></div>')
    parts.append('<h3>字形组假设</h3><p>'+'　'.join(FAMILIES)+'</p></details><section id="review"><h2>按影印逐条复查</h2><nav>')
    for s,rows,work in results:
        parts.append(f'<a href="{s["key"]}/通用P0/抽样初判.csv" download>{s["title"]} · 初判 CSV</a>')
    parts.append('''</nav><p>默认显示原图更支持 OCR 的读法。异文、校改及署名省略需要结合点校体例取舍。∅ 表示该位为空。点击编号在核验页定位，跨栏时需连看前后栏。</p>
<div id="filter"><select aria-label="选择卷次" id="vol"><option value="">全部卷次</option>''')
    parts.extend(f'<option value="{s["key"]}">{s["title"]}</option>' for s,_,_ in results)
    parts.append('</select><select aria-label="初判分类" id="tag">'+''.join(f'<option value="{t}">{l}</option>' for t,l in LABELS.items())+
                 '''<option value="">所有初判</option></select><input type="search" aria-label="检索" id="q" placeholder="字、词条或编号"><span id="total"></span></div><div id="items">''')
    for s,rows,work in results:
        for r in rows:
            a={k:esc(v) if isinstance(v,str) else v for k,v in r.items()}
            parts.append(f"""<article data-vol="{s['key']}" data-tag="{a['code']}"><div class="meta"><b>{s['title']}</b>
<a href="{a['link']}" target="_blank">{a['id']} · {a['name']}</a><small>第 {a['page']} 页右起第 {a['column']} 栏　{LABELS[a['code']]}　{a['issue']}</small></div>
<div class="line"><small>点校稿</small>{a['left']}<mark>{a['a']}</mark>{a['right']}</div>
<div class="line"><small>OCR</small>{a['ol']}<mark>{a['b']}</mark>{a['orr']}</div>
<p>{a['note']}</p><details><summary>查看影印原栏</summary><a target="_blank" href="{a['pic']}">单独打开</a>
<div class="preview"><img data-src="{a['pic']}" alt="{a['id']} 影印原栏"></div></details></article>""")
    parts.append('''</div></section></main><script>
const el=id=>document.getElementById(id),articles=[...document.querySelectorAll('#items article')];
function update(){
 let n=0;
 for(const a of articles){
   a.hidden=(el('vol').value&&el('vol').value!==a.dataset.vol)||(el('tag').value&&el('tag').value!==a.dataset.tag)||!a.textContent.toLowerCase().includes(el('q').value.trim().toLowerCase());
   if(!a.hidden)n++;
 }
 el('total').textContent=n+' 个字位';
}
for(const id of ['q','tag','vol'])el(id).oninput=update;
for(const a of document.querySelectorAll('[data-choose]'))a.onclick=()=>{el('vol').value=a.dataset.choose;el('tag').value='A';el('q').value='';update()};
for(const d of document.querySelectorAll('#items details'))d.ontoggle=()=>{let img=d.querySelector('img');if(d.open&&!img.src)img.src=img.dataset.src};
document.querySelector('a[href="#method"]').onclick=()=>el('method').open=true;
update();
</script></html>''')
    return ''.join(parts)


def main():
    evidence=json.loads((ROOT/'P0影印初判.json').read_bytes())
    results=[analyse(k,evidence[k]) for k in volumes()]
    report=render(results)
    for s,rows,work in results:
        d=OUT/s["key"]/"通用P0"
        csvfile(d/"重文复查.csv",["编号","词条","稿","OCR","页","右起栏","问题","初判","理由","稿上下文","OCR上下文"],work)
        csvfile(d/"抽样初判.csv",["卷","版本","编号","来源","初判","理由","页","右起栏","词条","点校稿","OCR","稿上下文","OCR上下文","影印原栏","分组","重文"],[
            [s["title"],s["version"],r["id"],"随机" if r["random"] else "补查",LABELS[r["code"]],r["note"],r["page"],r["column"],r["name"],r["a"],r["b"],
             r["left"]+"【"+r["a"]+"】"+r["right"],r["ol"]+"【"+r["b"]+"】"+r["orr"],r["pic"].split("通用P0/")[1],r["group"],r["issue"]] for r in rows])
        print(s['title'],s['seen'],s['scan'],s['content'])
    (OUT/"初判摘要.json").write_text(json.dumps([s for s,_,_ in results],ensure_ascii=False,indent=2),encoding="utf8")
    (OUT/"通用P0初判.html").write_text(report,encoding="utf8")


if __name__=="__main__":main()
