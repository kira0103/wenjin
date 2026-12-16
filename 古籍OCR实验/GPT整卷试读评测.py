from pathlib import Path
import sys,json,re,hashlib
from collections import Counter
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
from 评测 import clean,alignment
from P0复测 import load_benchmark,refresh
folder=root/'结果/卷三十三复验/GPT直读'
data=json.loads((folder/'冻结识别.json').read_bytes())
assert hashlib.sha256((folder/'冻结识别.json').read_bytes().replace(b'\r\n',b'\n')).hexdigest()=='1721928ace4796cc52bd937c0fc85ed1dff7479138299f3fad2645ef7daa31ef'
m,d=load_benchmark()
refresh(m,d)
ref=m['reference']
def fill(t):
 vals=iter(t['fill'])
 def repl(match):
  v=next(vals);assert len(v)==len(match[0]),v
  return v
 out=re.sub('丨+',repl,t['raw']).replace('遲二吾行','遲遲吾行')
 assert next(vals,None)==None
 return out
pages=[fill(t) for t in data]
hyp=clean(''.join(pages))
from 字位判定 import FORM_SETS
from rapidfuzz.distance import Levenshtein
import pymupdf
assert m['revision']==114
p0=folder.parent/'P0优化'
src=root.parent/'中华再造善本_合璧事类备要/02_影印/按卷_v6/xj-033.pdf'
imgs=[]
with pymupdf.open(src) as pdf:
 for i,p in enumerate(pdf,1):
  img=pdf.extract_image(p.get_images()[0][0])
  name=f"书影{i}."+img['ext']
  (folder/name).write_bytes(img['image'])
  imgs.append(name)
old=clean((p0/'合并优化.txt').read_text(encoding='utf8'))
defer={c['start'] for c in m['cases'] if d['decisions'][c['id']]['mode']=='defer'}
assert len(defer)==14
table=str.maketrans({c:g[0] for g in FORM_SETS for c in g})
raw=clean(''.join(t['raw'] for t in data))
loc=[(t['page'],n) for t in data for n,line in enumerate(t["raw"].splitlines(),1) for c in clean(line)]
assert len(loc)==len(hyp)==len(raw)
def save(name,s):
 (folder/name).write_text(s,encoding='utf8')
save('GPT还原稿.txt','\n\n'.join(pages))
save('GPT影印直读.txt','\n\n'.join(t['raw'] for t in data))
def calc(h,variant=False,details=False):
 a,b=(ref.translate(table),h.translate(table)) if variant else (ref,h)
 edits=[]
 for op,i,j in alignment(a,b):
  if op=='=':continue
  x=ref[i] if op!='I' else ''
  y=h[j] if op!='D' else ''
  p,col=loc[min(j,len(loc)-1)]
  def frag(s,idx,c):
   return s[max(0,idx-7):idx]+'【'+(c or '∅')+'】'+s[idx+len(c):idx+len(c)+7]
  edits.append(dict(pos=i+1,op=op,ref=x,gpt=y,page=p,col=col,defer=i in defer and op!='I',
    variant=bool(x and y and x.translate(table)==y.translate(table)),
    refctx=frag(ref,i,x),gptctx=frag(h,j,y)))
 assert len(edits)==Levenshtein.distance(a,b)
 def count(ex):
  e=[r for r in edits if not(ex and r['defer'])]
  k=len(a)-len(defer)*ex
  return dict(n=k,errors=len(e),accuracy=1-len(e)/k,ops=dict(Counter(r['op'] for r in e)),unique=len({r['ref'] or r['gpt'] for r in e}))
 return dict(all=count(False),valid=count(True)),edits if details else []
res={}
edits=[]
for name,h in [('GPT',hyp),('P0',old)]:
 for v in (False,True):
  tag=name+('异体' if v else '逐字')
  res[tag],rows=calc(h,v,True)
  if name=='GPT' and not v:edits=rows
  print(tag,res[tag])
assert res['P0逐字']['valid']['errors']==12
print('原样',Levenshtein.distance(ref,raw),'forms',Counter(x['ref']+x['gpt'] for x in edits if x['variant']))
save('比对.json',json.dumps(dict(revision=m['revision'],ref_hash=m['raw_sha256'],pdf_hash=hashlib.sha256(src.read_bytes()).hexdigest(),forms=FORM_SETS,images=imgs,raw_distance=Levenshtein.distance(ref,raw),results=res,edits=edits),ensure_ascii=False,indent=1))

usage=json.loads((folder/'用量.json').read_bytes())
template=(root/'GPT整卷试读模板.html').read_text('utf8')
save('复测报告.html',template.replace('const data=DATA,usage=METER,','const data='+(folder/'比对.json').read_text('utf8')+',usage='+json.dumps(usage,ensure_ascii=False)+','))
