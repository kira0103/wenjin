"""导出中档逐条证据和按字对汇总。与原始索引分开，不读取或写入用户判读。"""
from collections import Counter, defaultdict
import csv
from datetime import date

import build
import triage as t
from source import INDEX, OUT, read, units, group

def output(filename, header, rows):
    with (OUT / filename).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for row in rows:
            w.writerow(["'"+v if isinstance(v,str) and v.startswith(("=","+","-","@")) else v
                        for v in row])

def export():
    u = units()
    docs = {k:x[4] for k,x in u.items()}
    ids, rows, pairs = set(), [], defaultdict(list)
    count, reasons = Counter(), Counter()
    for g in INDEX:
        pg = read(build.pathpage(g))
        t.annotate(pg, docs)
        for x in pg["issues"]:
            if not t.medium(x):
                continue
            ident, k, a = x['id'], x['k'], x['second']
            assert ident not in ids
            ids.add(ident)
            old = docs[k][x['a']:x['b']]
            target = a['target']
            if a['action']=='change':
                assert old and target and old!=target and x['loc'] and x['boxes']
                assert '丨' not in target and '亅' not in target
            url = f"http://127.0.0.1:18183/#{g}/{ident}"
            pairs[old,target].append((a['action'],url,k))
            count[a['action']] += 1
            reasons[a['method']] += 1
            context = (x['before']+'〔'+old+'〕'+x['after']).replace('\r','').replace('\n',' ')
            other = '、'.join(f"{p[0]}（G{p[1]} 等 {p[2]} 页）" for p in a['parallels'] or [] if p)
            rows.append([t.LABELS[a['action']], a['method'], old, target, a['suggestion'], a['reason'],
                         u[k][2], u[k][3], g,pg['p'], x.get('col',''),x['line'],context, x['kind'], x['o'],
                         x.get('direct',x['o'] if x.get("source")=="GPT 直读" else ''),x.get('local',''),
                         x.get('ref',''),other,x['rec'],x['why'],url])
    for k in u:
        if k==group(k)[0]:
            assert read(build.pathmeta(k))['key']==build.metadata(group(k),u), k+" 需重新对照"
    ui=t.overview()
    assert len(ui)==len(ids) and ids=={r[1] for r in ui}
    assert Counter(r[2] for r in ui)==count
    summary=[]
    for (old,target),grouped in sorted(pairs.items(), key=lambda item:-len(item[1])):
        stats=Counter(item[0] for item in grouped)
        summary.append([old,target,len(grouped),len(set(item[2] for item in grouped)),
                        *[stats[act] for act in t.LABELS],grouped[0][1]])
    output("中档复核.csv",["复核意见","主要依据","点校稿","候选字（勿批量替换）","建议","理由","卷名","修订号","全书页",
           "卷内页","右起栏","行号","上下文","首轮类型","影印读法","GPT","本机","参校","别卷同文","首轮建议","首轮理由","本机原页"],rows)
    output("中档按字对汇总.csv",["点校稿","对照候选","出现次数","涉及卷数",*t.LABELS.values(),"首处原页"],summary)
    print(date.today(),len(ids),len(pairs),count,reasons)
    print("原图复看",len(t.INSPECTED.keys() & ids),"两种语境",sum(bool(z and all(z)) for i,z in t.LM.items() if i in ids),
          "别卷有同文",len(t.PARALLELS.keys() & ids))

if __name__ == "__main__":
    export()
