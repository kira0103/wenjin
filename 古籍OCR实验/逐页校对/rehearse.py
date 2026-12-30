"""隔离演练。只读当前项目，把本轮核图在临时库内按「假设全选建议改」测试。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
from collections import Counter,defaultdict
from unittest.mock import patch
import argparse,json,sqlite3,time,sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))

import review_merge as merge
import visual_panel as visual
from source import CACHE, read, write, digest

def snapshot(tmp):
    """只带入该项目的现稿和同号历史，临时库不复制服务或账户表。"""
    clone=tmp/'clone.sqlite'
    with closing(sqlite3.connect(merge.DATABASE.as_uri()+'?mode=ro',uri=True)) as source, closing(sqlite3.connect(clone)) as db, db:
        source.execute('BEGIN')
        db.execute("CREATE TABLE projects(id TEXT PRIMARY KEY,archived INTEGER,deleted INTEGER)")
        db.execute("INSERT INTO projects VALUES(?,0,0)",(merge.PROJECT,))
        for table,query in (
            ("research_units","SELECT * FROM research_units WHERE project_id=?"),
            ("unit_versions","SELECT v.* FROM unit_versions v JOIN research_units u ON u.id=v.unit_id AND u.revision=v.revision WHERE u.project_id=?")):
            db.execute(source.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone()[0])
            values=source.execute(query,(merge.PROJECT,))
            db.executemany('INSERT INTO '+table+' VALUES('+','.join(['?']*len(values.description))+')',values)
        db.execute('CREATE INDEX test_idx ON unit_versions(unit_id,revision)')
    return clone

def fetch(clone):
    with closing(sqlite3.connect(clone)) as db:
        db.row_factory=sqlite3.Row
        return {r['id']:dict(r) for r in db.execute('SELECT * FROM research_units')}

def verify(export=False):
    with TemporaryDirectory() as d:
        root=Path(d)
        clone=snapshot(root)
        assert clone.resolve()!=merge.DATABASE.resolve()
        before=fetch(clone);keys={v[0]:k for k,v in merge._identities().items()}
        log=root/'isolated.sqlite'
        expected=defaultdict(list);counts=Counter()
        with closing(sqlite3.connect(log)) as local, local:
            local.execute("CREATE TABLE log(n INTEGER PRIMARY KEY,id TEXT NOT NULL,data TEXT NOT NULL)")
            for key,r in visual.BY_ID.items():
                v=visual.result(key)
                if not v:continue
                uid=keys[r['k']]
                old,new=r['old'],v['target']
                option={"change":"同意建议","keep":"保留原稿","check":"暂存疑"}[v['action']]
                counts[option]+=1
                suggestion=(('改为' if old else '补入')+'「'+new+'」') if new else '删去「'+old+'」'
                item=dict(id=key,g=r['g'],uid=uid,title=r['title'],rev=r['rev'],k=r['k'],start=r['a'],
                          end=r['b'],original=old,hash=digest(before[uid]['content']),visual=v,kind=r['kind'],
                          before=r['before'],after=r['after'],decision=option,suggestion=suggestion)
                local.execute("INSERT INTO log(id,data) VALUES(?,?)",(key,json.dumps(item)))
        with patch.object(merge,"DATABASE",clone),patch.object(merge,"RECORD",log),patch.object(merge,"BACKUP",root/'backup'):
            def isolated(batch):
                assert merge.DATABASE==clone and clone.parent==root
                return merge._transaction(clone,batch)
            with patch.object(merge,"_commit",isolated):
                plan=merge.preview()
                ids=[q['id'] for q in plan['ready']]
                for q in plan['ready']:expected[q['uid']].append((q['start'],q['old'],q['target']))
                assert len(ids)+len(plan['skipped'])==counts['同意建议']
                if export and sum(counts.values())!=4524:
                    raise ValueError('尚未完成 4,524 处核图，不导出演练清单')
                if not ids:raise ValueError('演练没有改字项目')
                done=merge.apply(dict(confirm=True,token=plan['token'],ids=ids))
                assert done['applied']==len(ids)
                assert len(done['versions'])==len(expected)
                # 再做一次预览，不能把同一条同意重复使用。
                again=merge.preview()
                assert {q['id'] for q in again['skipped'] if '已合入' in q['reason']}==set(ids)
                assert not set(ids).intersection(q['id'] for q in again['ready'])
                backup=read(Path(done['backup']))
                assert set(backup['before'])==set(expected)
                after=fetch(clone)
                assert before.keys()==after.keys()
                notes=0;formats=0;marks=0
                for uid,doc in before.items():
                    if uid not in expected:
                        assert doc==after[uid]
                        continue
                    assert backup['before'][uid]['current']==doc
                    text=doc['content']
                    for i,old,new in sorted(expected[uid],reverse=True):
                        assert text[i:i+len(old)]==old
                        text=text[:i]+new+text[i+len(old):]
                    newdoc=after[uid]
                    assert newdoc['content']==text
                    assert newdoc['original_text']==doc['original_text']
                    assert newdoc['revision']==doc['revision']+1
                    assert json.loads(doc['notes_json'])==json.loads(newdoc['notes_json'])
                    notes+=len(json.loads(doc['notes_json']))
                    formats+=len(json.loads(newdoc['formats_json']))
                    marks+=len(json.loads(newdoc['pua_marks_json']))
                result=dict(演练说明='在只读抽取的临时库模拟勾选。正式稿与真实判读均未写入。',初始记录=counts,
                         总稿数=len(before),模拟合入条数=len(ids),涉及稿件数=len(expected),未改动稿件数=len(before)-len(expected),
                         跳过=Counter(x['reason'] for x in plan['skipped']),已核校记=notes,已核格式区间=formats,
                         已核私用码区间=marks,重复入选=0,时间=time.strftime('%Y-%m-%d %H:%M:%S'))
                write(visual.WORK/'演练需单独处理.json',plan['skipped'])
                if export:
                    from visual_audit import context,save_csv
                    rows=[['全书页','卷名','卷内页','稿本修订号','原字','拟改字','稿本上下文','原图依据',
                           '合入演练中跳过原因','本机原页','核图编号']]
                    for x in plan['skipped']:
                        r=visual.BY_ID[x['id']]
                        rows.append([r['g'],r['title'],r['p'],r['rev'],r['old'] or '〔空位〕',
                            x['target'] or '〔删去〕',context(r),visual.result(x['id'])['why'],x['reason'],
                            f"http://127.0.0.1:18183/#{r['g']}/{r['id']}",r['index']])
                    save_csv('合入演练需单独核对.csv',rows)
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--export',action='store_true',help='将临时库演练中需单独处理的条目导出到结果目录')
    report=verify(parser.parse_args().export)
    write(visual.WORK/'合入演练.json',report)
    print(report)
