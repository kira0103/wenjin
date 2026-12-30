"""高风险字另取完整栏位独立再读，不提供前次结论。"""
from visual_run import *
from visual_audit import risks,NUM,NEG

REDO=WORK/'再审'
def want(r,v):
    if v['level']!='高' or v['action']=='check' or r['loc']<2:return True
    if any(rank<2 for rank,flag in risks(r,v)):return True
    if r['kind']=='版本待核' and v['reading']!=r['target']:return True
    if r['method'] in ['数字或专名','竖划还原','疑涉专名','增删待核','原图复看']:return True
    if v['action']=='change' and (v['target']!=r['target'] or set(v['target']+r['old'])&(NUM|NEG)):return True
    return False

def monitor():
    rows=read(MANIFEST);seen=set();done=set();queue=deque()
    status='运行中';active={};last=None;count=0;error=''
    totals=Counter();second_usage=Counter()
    for f in REC.glob('*.json'):
        e=read(f)
        if e.get('second'):second_usage.update(e.get('usage',{}))
    def stats(final=False):
        first=read(WORK/'进度.json')
        if final or first['status']=='已完成':
            if final:
                totals.clear()
                for f in REC.glob('*.json'):totals.update(read(f).get('usage',{}))
        if not totals:
            cost=Counter(first['usage'])+second_usage
        else:cost=totals
        w=last or first['quota']
        v=dict(status=status if status!='运行中' else '逐条核图及重点再审中',usage=dict(cost),quota=w,cap=CAP,
               done=len(done),total=count,updated=now(),active=len(active),error=error)
        write(WORK/'再核进度.json',v)
    with ThreadPoolExecutor(max_workers=2) as pool:
        while True:
            first=read(WORK/'进度.json')
            for r in rows:
                key=r['id']
                if key in seen:continue
                f=DONE/(key+'.json')
                if not f.is_file():continue
                seen.add(key)
                if not want(r,read(f)):continue
                count+=1
                if (REDO/f.name).exists():done.add(key)
                else:queue.append((r,0))
            if first['status'] not in ('运行中','已完成'):status=first['status']
            if (WORK/'暂停').exists():status='手动暂停'
            ongoing=first['status']=='运行中'
            if status=='运行中' and queue and (len(queue)>=10 or not ongoing):
                last=safe_quota()
                if not last:status='未能核实周用量'
                elif last['usedPercent']>=CAP:status='达到本周暂停线'
                elif last.get('limit'):status='账号限额暂停'
                if last:
                    with (WORK/'再审周用量.jsonl').open('a',encoding='utf8') as f:
                        f.write(json.dumps([now(),len(done),last])+'\n')
            slots=1 if not last or last['usedPercent']>=55 else 2
            while len(active)<slots and status=='运行中' and queue and (len(queue)>=10 or not ongoing):
                group=[queue.popleft() for _ in range(min(10,len(queue)))]
                active[pool.submit(run_batch,[q for q,n in group],True,True)]=group
            stats()
            if not active:
                if status!='运行中':break
                if len(seen)==len(rows) and not queue and not ongoing:
                    status='已完成';last=safe_quota() or last;break
                time.sleep(7)
                continue
            ready,_=wait(active,return_when=FIRST_COMPLETED)
            for fut in ready:
                group=active.pop(fut)
                try:result=fut.result()
                except Exception as exc:result=dict(error=repr(exc)[:350],usage={})
                second_usage.update(result['usage'])
                if result['error']:
                    error=result['error']
                    print('再审异常',error,flush=True)
                    if any(n>=2 for q,n in group) or any(s in error.lower() for s in ('limit reached','usage limit','quota','429','auth','unauthorized')):
                        status='请求中断'
                    else:queue.extend((q,n+1) for q,n in group)
                else:
                    done.update(q['id'] for q,n in group)
                    if len(done)%100<10:print(now(),len(done),count,last,flush=True)
    stats(True)
    print(read(WORK/'再核进度.json'))

if __name__=='__main__':
    with (WORK/'再审.lock').open('a+b') as lock:
        lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        monitor()
