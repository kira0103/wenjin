"""只汇总本次试读的 token 事件，不导出任何会话内容。"""
import json,os,collections
from pathlib import Path
base=Path(__file__).resolve().parent
folder=base.parent/'结果/全书防字核验/GPT试读'
read=lambda p:json.loads(p.read_bytes())
ids=read(folder/'样本.json')
data=read(base/'全书底表.json')
by={x['key']:x for x in data['rows']}
a=[by[r['key']] for r in ids]

from html import escape
raw=read(folder/'盲读原始记录.json')
assert all(x['page'] and x['key'] in raw for x in a)
notes={
1:'框内近真。洞真記与洞冥記需核版本。',
2:'山貙搏人，左豸右區，支持貙。',3:'框位靠近栏首，字形跨框。',4:'图形近驅，貙劉为另一读法，需核左旁。',5:'图上近徵，两轮旧识别亦作徵，需辨微、徵。',
6:'青是目标前字。需下移查青冥。',7:'后字鳴与目标相接，不能径改。',8:'上下部挤在一起，不能确认。',9:'两个相邻字形相近，应核煢煢与重文。',10:'圖形近更，宜核須臾的臾。',
11:'影印附近见縣樓，点校稿为樓防，需连同上一字核对。',12:'位置在新栏开头，框内笔画不完整。',13:'暴勃，字形与㪍相近。',14:'愛弛，右旁似也，拟作弛。',15:'影印似聽，聽事与廳事需定录字规则。',
16:'提手旁可辨，推与㩁需结合官名核对。',17:'左僕射，支持僕。',18:'提手旁右部不清。',19:'接䍦需复查字头。',20:'初读滅，旧读減，右旁需放大。',
21:'玉旁可辨，人名暂不定。',22:'言旁可辨，右部不清。',23:'黑旁可辨，右部不清。',24:'影印似有指，点校稿为稱防，连同前字核对。',25:'人名用字，需辨下部。',
26:'影印作陰形，四库本作䕃。',27:'框内似圖，音由提示需辨囗内下部。',28:'笔画断开，不能确认。',29:'孟与盂易混，需核上部。',30:'筋骨，支持筋。',
31:'生僻字，偏旁需复辨。',32:'整栏文字与目标有出入，需重新定位。',33:'豕旁，右部需复查。',34:'大字与双行交界，框内為不能对应目标。',35:'读到謙遜附近，目标在本栏前文。',
36:'大字鼠可辨，正文重复处另核。',37:'所伏，支持伏。',38:'鱼旁与邻字相接，需重看。',39:'附近有多字出入，先核整句。',40:'左旁近人，犬名需复辨。',
41:'影印點二，二在此承前，点校可还原點點。',42:'字下部不清，待核。',43:'下部似石，需核磬与㲈。',44:'特旨附近有省略或串字，需重新定位。',45:'鹽豉，支持豉。',
46:'字形近家，需核蒙的上部。',47:'上部靠近框外，需核全字。',48:'右阝可辨，左部未定。',49:'冒署，影印与两轮旧读相合，建议优先复核。',50:'左部与界栏相接，不能确认。'}
import sys
usage=read(folder/'用量.json')
d=usage['有效样图']
alluse=usage['本轮截至记录点']
def desc(t):
 return f"输入 {t['input_tokens']:,}，其中缓存 {t['cached_input_tokens']:,}，非缓存 {t['uncached']:,}。输出 {t['output_tokens']:,}，合计 {t['total_tokens']:,}。"
assert len(a)==50
cnt=collections.Counter('未辨' if g=='?' else '存疑' if g.endswith('?') else '有初读' for g in raw.values())
s=f"""<!doctype html><html lang="zh"><meta charset=utf-8><title>防字影印 · GPT 试读</title>
<style>body{{max-width:1260px;margin:auto;padding:1.5rem;color:#203330;background:#f8f7f2;font:16px/1.65 system-ui}}img,table{{width:100%}}table{{background:white;border-collapse:collapse}}th,td{{padding:.5em;border-bottom:1px solid #ddd;text-align:left}}th{{position:sticky;top:0;background:#23574e;color:white}}td:nth-child(3){{color:#96532b;font-size:21px}}a{{color:#17675c}}p{{max-width:76em}}</style>
<h1>「防」字影印试读 · 50 处</h1>
<p>五集各抽十处。只抽有左右位置、标为字位较稳、参校字非竖划的自动待核项。样本图只显示编号和框位。GPT 先照录，再看上下文和旧结果。小图取自原 PDF，定位沿用上轮。结果仅供复查，未覆盖核验页。</p>
<p>有初读 {cnt['有初读']} 处，带问号的暂读 {cnt['存疑']} 处，未辨 {cnt['未辨']} 处。初读可能对应邻字。尚无人工作准，无法据此计算准确率。</p>
<h2>本地会话实测用量</h2>
<p>有效样图所在调用　{desc(d)}</p><p>本轮截至记录点　{desc(alluse)}</p>
<p>周用量显示从 {usage['开始周用量']}% 到 {usage['结束周用量']}%。统计含重复上下文。整轮另含准备、一次排版失败的图片、比对和编写报告，未含记录点之后的调用和最终答复。百分比显示精度有限，无法据此换算剩余额度。<a href="用量.json">查看统计</a></p>
<a href="盲读.png"><img src="盲读.png" alt="五集五十处待核字位，点击查看原大小"></a>
<h2>逐字结果</h2><p>点编号可到原核验页看整栏。「—」表示旧识别没有对应字。最后一列在识图后补记。</p>
<table><thead><tr><th>序</th><th>原页编号</th><th>GPT 初读</th><th>旧整栏</th><th>四库本</th><th>旧拟字及上下文</th><th>复查提示</th></tr></thead><tbody>"""
for i,x in enumerate(a,1):
 k=x['key']
 s+=f"""<tr><td>{i}</td><td><a href="../全书防字核验.html#{k}">{k}</a></td><td>{raw[k]}</td><td>{x.get('vl') or '—'}</td><td>{x['ref'] or '—'}</td><td>{escape(x['word'])}</td><td>{notes[i]}</td></tr>"""
(folder/'试读报告.html').write_text(s+'</tbody></table></html>','utf8')
print(cnt)
