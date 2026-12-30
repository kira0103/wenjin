"""阅读和判读与正文分离。仅显式确认的合入请求可修改工作台。"""
import datetime, json, re, sqlite3, sys, time
from contextlib import closing
from threading import RLock
from functools import lru_cache
from review_exchange import import_reviews
import portable

PORTABLE='--portable' in sys.argv
if PORTABLE:
    OUT=portable.OUT
    VERSION="snapshot-1"
    LOCK=RLock()
    INDEX=set(portable.snapshot()["catalog"]["available"])
else:
    from build import *
    import triage
    import visual_panel
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from urllib.request import urlopen
from threading import Thread
import traceback, webbrowser

PORT=18185 if PORTABLE else 18183
ADDRESS='127.0.0.1'
URL=f'http://{ADDRESS}:{PORT}'
RECORD=OUT/'判读记录'/('跨机.sqlite' if PORTABLE else '历史.sqlite')
HTML=OUT/'逐页校对.html'
def reviewdb():
    RECORD.parent.mkdir(exist_ok=True,parents=True)
    db=sqlite3.connect(RECORD,timeout=8)
    db.execute('create table if not exists log(n integer primary key, id text not null, data text not null)')
    return db

def history(g=None):
    with closing(reviewdb()) as db:
        rows=db.execute('select data from log where n in (select max(n) from log group by id) order by n')
        items=[json.loads(v) for (v,) in rows]
    if g:return {r['id']:r for r in items if r['g']==g}
    return items

def latest(keys):
    result={}
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=4)) as db:
        db.execute('begin')
        for k in keys:
            if k==END:continue
            i,_,t,_,_,uid=BASELINE[k]
            r,s=db.execute('select revision,content from research_units where id=?',(uid,)).fetchone()
            result[k]=(i,k,t,r,s,uid)
    return result

def page(g,check=False):
    if PORTABLE:
        if check:
            pg=portable.snapshot()['pages'][str(g)]
            return dict(sig=pg['sig'],visualSig=pg['visualSig'])
        pg=portable.for_display(g)
        pg['reviews']=history(g)
        return pg
    keys=group(INDEX[g]['k'])
    with LOCK:
        u=latest(keys)
        info=current(keys,u,force=not pathpage(g).exists())
        vs=visual_panel.signature(g)
        if check:return dict(sig=info['sig'],visualSig=vs)
        data=read(pathpage(g))
        if data['sig']!=info['sig']:
            info=current(keys,u,force=True);data=read(pathpage(g))
        data['docs']={k:dict(**revision(t),text=t[4]) for k,t in u.items()}
        triage.annotate(data,{k:t[4] for k,t in u.items()})
        data['visualSig']=vs
        visual_panel.attach(data)
        data['reviews']=history(g)
        data['summaries']=info['pages']
        return data

LABELS={'change':'建议改','check':'需复核','keep':'可保留','variant':'版本异读'}
def review_basis(pg,x):
    second=x.get('second')
    doc=pg['docs'][x['k']]
    item=dict(id=x['id'],g=pg['g'],page=pg['p'],pdf=pg['f'],pdfPage=pg['fp'],k=x['k'],title=doc['t'],
        uid=doc['uid'],rev=doc['rev'],line=x['line'],start=x['a'],end=x['b'],before=x['before'],after=x['after'],
        original=doc['text'][x['a']:x['b']],reading=x['o'],suggestion=x['rec'],confidence=x['confidence'],
        kind=x['kind'],hash=doc['hash'])
    if second:
        item.update(firstSuggestion=x['rec'],suggestion=second['suggestion'],
                    secondAction=(LABELS if PORTABLE else triage.LABELS)[second['action']],basis=second['reason'])
    if x.get('visual'):
        item.update(visual=x['visual'],confidence=x['visual']['level'])
    return item

def exchange(payload):
    if not isinstance(payload,dict) or not isinstance(payload.get('items'),list):
        raise ValueError('请选择核验页面导出的判读文件。')
    # 两端只接收同一批核图的判读。由本机重建原字、拟字、位置和依据。
    items=payload['items']
    raw=portable.snapshot()
    pages=set(raw['catalog']['available'])
    if not PORTABLE:
        keys={q['k'] for x in items if isinstance(x,dict) and type(x.get('g'))==int and x['g'] in pages
              for q in raw['pages'][str(x['g'])]['issues']}
        current_docs={k:revision(t) for k,t in latest(keys).items()} if keys else {}
    @lru_cache(16)
    def packed(g):
        return portable.page(g)
    def lookup(g,ident):
        if g not in pages:return None
        pg=packed(g)
        q=next((item for item in pg['issues'] if item['id']==ident),None)
        if not q:return None
        if not PORTABLE:
            doc=pg['docs'][q['k']]
            now=current_docs[q['k']]
            if any(doc[k]!=now[k] for k in ('rev','hash','uid')):
                raise ValueError('工作台已有新版本，请在主机对照最新稿文重新判读')
            v=visual_panel.result(ident)
            if not v or any(v[k]!=q['visual'][k] for k in ('target','action','reading')):
                raise ValueError('主机的核图意见已更新，请重新核对')
        return review_basis(pg,q)
    return import_reviews(RECORD,items,lookup,confirm=payload.get('confirm',False),token=payload.get('token'))

def save_review(d):
    if not isinstance(d,dict) or type(d.get('g'))!=int or d['g'] not in INDEX:raise ValueError('原页无效')
    pg=page(d['g'])
    x=next((x for x in pg['issues'] if x['id']==d.get('id')),None)
    if not x or (pg['sig']!=d.get('sig') and pg['docs'][x['k']]['hash']!=d.get('hash')):
        raise ValueError('稿本或识读已经更新。请刷新后重新核对。')
    note=d.get('note','');decision=d.get('decision')
    if decision not in ['同意建议','保留原稿','暂存疑','另改',''] or not isinstance(note,str) or len(note)>2000:
        raise ValueError('判读无效或备注超过 2000 字')
    if decision=='另改' and not note.strip():raise ValueError('请在备注里填入拟改文字')
    second=x.get('second')
    if second and decision=='同意建议':
        if second['action']!='change' or d.get('suggestion')!=second['suggestion']:
            raise ValueError('此处没有可直接同意的修改，或建议已更新。请刷新页面后再核对。')
    item=dict(review_basis(pg,x),decision=decision,note=note,
              at=datetime.datetime.now().astimezone().isoformat(timespec='seconds'))
    if decision=='同意建议' and d.get('suggestion')!=item['suggestion']:
        raise ValueError('建议已经变化，请更新页面后再判读。')
    if decision=='同意建议' and x.get('visual') and d.get('visualSig')!=pg['visualSig']:
        raise ValueError('本页核图结果已变化，请更新页面后再判读。')
    with closing(reviewdb()) as db, db:
        db.execute('insert into log(id,data) values(?,?)',(x['id'],json.dumps(item,ensure_ascii=False)))
    return item

def catalog():
    if PORTABLE:return portable.snapshot()["catalog"]
    pages=[];vols=[]
    for k in VOLS:
        vols.append([k,BASELINE[k][2] if k!=END else '全书封底',VOLS[k][0],len(VOLS[k])])
        if k!=group(k)[0]:continue
        f=pathmeta(k)
        if f.exists():pages.extend(read(f)['pages'])
        else:pages.extend([g,INDEX[g]['type'],0,0,0,0] for kk in group(k) for g in VOLS[kk])
    return dict(vols=vols,pages=sorted(pages))

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def reply(self,obj,typ='application/json; charset=utf-8',status=200,download=None):
        b=obj if isinstance(obj,bytes) else json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode()
        self.send_response(status);self.send_header('Content-Type',typ)
        self.send_header('Content-Length',str(len(b)))
        self.send_header('Cache-Control','private,max-age=86400' if typ=='image/jpeg' else 'no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        if download:self.send_header('Content-Disposition',f'attachment; filename="{download}"')
        self.end_headers();self.wfile.write(b)
    def handle_call(self,post=False):
        if self.headers.get('Host')!=URL[7:]:return self.reply({},status=403)
        uri=urlsplit(self.path).path
        if post:
            n=int(self.headers.get('Content-Length','0'))
            mx={'/api/merge/apply':2_000_000,'/api/import':67_108_864}.get(uri,20_000)
            if uri not in ('/api/review','/api/merge/apply','/api/import') or self.headers.get('Origin')!=URL or not 1<=n<=mx or self.headers.get_content_type()!='application/json':
                return self.reply({},status=403)
            payload=json.loads(self.rfile.read(n))
            with LOCK:
                if uri=='/api/review':response=save_review(payload)
                elif uri=='/api/import':response=exchange(payload)
                elif not PORTABLE and RECORD==OUT/'判读记录/历史.sqlite' and PORT==18183:
                    import review_merge
                    response=review_merge.apply(payload)
                else:return self.reply({},status=403)
            return self.reply(response)
        if uri=='/':return self.reply(HTML.read_bytes(),'text/html; charset=utf-8')
        if uri=='/health':return self.reply(dict(app='hebi-page',version=VERSION,portable=PORTABLE))
        if uri=='/api/catalog':return self.reply(catalog())
        if PORTABLE:
            if uri=='/api/visual':return self.reply(portable.snapshot()['visual'])
            if uri=='/api/medium':return self.reply([])
            if uri=='/api/progress':return self.reply(dict(status='核验快照',done=4524,total=4524))
            m=re.fullmatch(r'/(crop|prev)/([a-f0-9]+-[0-9]+)',uri)
            if m:return self.reply(portable.crop(m[2],m[1]=='prev'),'image/webp')
        if uri=='/api/medium':return self.reply(triage.overview())
        if uri=='/api/visual':return self.reply(visual_panel.overview())
        if uri=='/api/merge/preview':
            if RECORD!=OUT/'判读记录/历史.sqlite' or PORT!=18183:
                return self.reply(dict(token='',ready=[],skipped=[],total=0,counts={}))
            import review_merge
            with LOCK:response=review_merge.preview()
            return self.reply(response)
        if uri=='/api/progress':
            s=GPT/'进度.json'
            obj=read(s) if s.exists() else dict(status='尚未启动',done=0,total=5150)
            result={k:v for k,v in obj.items() if k not in ('pages','empty','error')}
            result['localDone']=len(read(VL.parent/'已完成.json')) if (VL.parent/'已完成.json').exists() else 0
            cap=GPT/'本周暂停线.txt'
            if cap.is_file() and cap.read_text('utf8').strip().isdigit():
                result['cap']=int(cap.read_text('utf8').strip())
            if (GPT/'用量检查.json').exists():
                r=read(GPT/'用量检查.json')
                result['quota']=next((w for w in [r['primary'],r['secondary']] if w and w['windowDurationMins']==10080),None)
            return self.reply(result)
        if uri=='/api/reviews':return self.reply(history())
        if uri=='/export':
            return self.reply(history(),download='hebi-reviews-'+time.strftime('%Y%m%d-%H%M%S')+'.json')
        if uri=='/favicon.ico':return self.reply(b'','image/x-icon',204)
        m=re.fullmatch(r'/(image|api/page|api/check)/([1-9]\d{0,3})',uri)
        if m and int(m[2]) in INDEX:
            g=int(m[2])
            if PORTABLE and m[1]=='image':
                pg=portable.page(g)
                if not portable.has_full(pg):return self.reply(dict(error='此页仅提供核验局部'),status=404)
                return self.reply(portable.full_path(pg).read_bytes(),'image/jpeg')
            if m[1]=='image':return self.reply(image(g).read_bytes(),'image/jpeg')
            return self.reply(page(g,m[1]=='api/check'))
        return self.reply(dict(error='页号无效'),status=404)
    def wrap(self,post):
        try:self.handle_call(post)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
        except ValueError as e:self.reply(dict(error=str(e)),status=409)
        except Exception:
            traceback.print_exc()
            self.reply(dict(error='读取失败。请检查工作台数据库、原图和识别缓存，再重试。'),status=500)
    def do_GET(self):self.wrap(False)
    def do_POST(self):self.wrap(True)

def background():
    # 补读过程中已完成卷会逐步更新；打开任意页时始终同步检查稿文和整栏版本。
    while True:
        try:
            u=units()
            for k in u:
                if k==group(k)[0]:
                    f=pathmeta(k)
                    if f.exists() and read(f)['key']==metadata(group(k),u):continue
                    with LOCK:
                        live=latest(group(k))
                        current(group(k),live)
                    time.sleep(.04)
        except Exception:traceback.print_exc()
        time.sleep(90)

if __name__=='__main__':
    start='--no-browser' not in sys.argv
    home=URL+('/?visual=change' if PORTABLE else '/')
    if PORTABLE:portable.gallery()
    try:
        with urlopen(URL+'/health',timeout=1) as response:active=json.load(response)
    except OSError:active=None
    if active:
        if active.get('app')!='hebi-page' or bool(active.get('portable'))!=PORTABLE:raise RuntimeError('端口已占用')
        if start:webbrowser.open(home)
        sys.exit()
    if not PORTABLE:BASELINE=units()
    with ThreadingHTTPServer((ADDRESS,PORT),Handler) as server:
        print('跨机复核已启动' if PORTABLE else '逐页校对已启动',home,'。请保留窗口。按 Ctrl+C 可停止。',flush=True)
        if not PORTABLE:Thread(target=background,daemon=True).start()
        if start:webbrowser.open(home)
        try:server.serve_forever()
        except KeyboardInterrupt:pass
