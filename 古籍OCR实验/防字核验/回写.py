"""离线核验记录 → 工作台。默认只读预检，显式 --apply 才创建新版本。"""
import argparse
from collections import defaultdict
from contextlib import closing
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import secrets
import sqlite3
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from 导出对照 import path as DATABASE

BASE = json.loads((HERE / '底表.json').read_bytes())
HAN = re.compile(
    r'[\u3400-\u4dbf\u4e00-\u9fff\ufa0e\ufa0f\ufa11\ufa13\ufa14\ufa1f\ufa21\ufa23\ufa24\ufa27-\ufa29'
    r'\U00020000-\U0002a6df\U0002a700-\U0002b81d\U0002b820-\U0002cead\U0002ceb0-\U0002ebe0'
    r'\U0002ebf0-\U0002ee5d\U00030000-\U0003134a\U00031350-\U00033479]'
)


def accepted(payload, base=BASE):
    rows = base['rows']
    if (payload.get('schema') != 'fang-review/1' or payload.get('batch') != base['batch']
            or payload.get('src') != base['src']):
        raise ValueError('核验批次或点校稿版本不符')
    entries = payload['records']
    by_key = {d['key']: d for d in entries}
    if len(entries) != len(rows) or set(by_key) != {x['key'] for x in rows}:
        raise ValueError('记录缺失或编号重复')
    groups = defaultdict(list)
    for x in rows:
        d = by_key[x['key']]
        action, value = d['action'], d['value']
        if (any(d[k] != x[k] for k in ('line', 'pos', 'tab', 'ctx'))
                or d['original'] != '防' or d['suggested'] not in (x['c'],x.get('before',x['c']))):
            raise ValueError(f"{x['key']} 原文定位信息不符")
        if action in ('unsure', 'pending', 'keep'):
            if value != ('防' if action == 'keep' else ''):
                raise ValueError(f"{x['key']} 决定和定字冲突")
            continue
        if (action not in ('approve', 'custom') or not d['time'] or value == '防'
                or not HAN.fullmatch(value)
                or (action == 'approve' and (value != d['suggested'] or d['draft']))
                or (action == 'custom' and d['draft'] != value)):
            raise ValueError(f"{x['key']} 无有效的改字确认")
        groups[x['tab']].append((x,value))
    return groups


def revised(text, edits):
    lines = text.split('\n')
    positions = set()
    for x, value in edits:
        i, j = x['line']-1, x['pos']-1
        line = lines[i]
        context = (line[max(0,j-10):j] + '【防】' + line[j+1:j+11]).strip()
        if (i,j) in positions or line[j] != '防' or context != x['ctx']:
            raise ValueError(f"{x['key']} 原字或上下文不符，已停止")
        positions.add((i,j))
    # 先验证全部上下文，再替换，避免相邻两字互相影响。
    for x, value in edits:
        i, j = x['line']-1, x['pos']-1
        lines[i] = lines[i][:j] + value + lines[i][j+1:]
    return '\n'.join(lines)


def process(payload, apply=False, database=DATABASE, backup_dir=None):
    base = BASE
    if str(payload.get('batch','')).startswith('all-fang-'):
        base = json.loads((HERE/'全书底表.json').read_bytes())
    groups = accepted(payload, base)
    result = {'模式': '回写' if apply else '只读预检', '同意修改':sum(map(len,groups.values())),
              '可修改':{}, '跳过':{}}
    if not groups:
        return result
    uri = database.as_uri() + ('?mode=rw' if apply else '?mode=ro')
    with closing(sqlite3.connect(uri, uri=True, timeout=8)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
        for tab, edits in groups.items():
            src = base['src'][tab]
            uid = src['unit']
            row = db.execute('SELECT * FROM research_units WHERE id=?',(uid,)).fetchone()
            if not row or row['title'] != src['title']:
                raise ValueError(f'{tab} 工作台卷名或编号不符')
            rev = row['revision']
            original = row['content']
            if hashlib.sha256(original.encode()).hexdigest() != src['hash']:
                result['跳过'][tab] = {'原因':f'当前 v{rev} 正文与底表不同，需重新定位',
                                      '编号':[x['key'] for x,_ in edits]}
                continue
            # 部分卷曾只在当前正文整理卷首，同版快照仍含旧题名、撰者行。
            # 以核验时的当前正文哈希为准，从当前记录继承校记和区间。
            new = revised(original, edits)
            latest = db.execute('SELECT MAX(revision) FROM unit_versions WHERE unit_id=?',
                                (uid,)).fetchone()[0]
            if latest != rev:
                raise ValueError(f'{tab} 历史版本序号异常，已停止')
            result['可修改'][tab] = {'原版':rev,'新版':rev+1,
                                    '修改':{x['key']:v for x,v in edits}}
            if not apply:
                continue
            folder = backup_dir or HERE.parent / '运行缓存/防字回写备份'
            folder.mkdir(parents=True,exist_ok=True)
            backup = folder / f"{uid}-v{rev}-{secrets.token_hex(6)}.json"
            with backup.open('x',encoding='utf8') as f:
                json.dump({'before':dict(row),'batch':payload['batch'],
                           'decisions':[r for r in payload['records'] if r['tab']==tab]},
                          f,ensure_ascii=False,indent=2)
            if json.loads(backup.read_bytes())['before'] != dict(row):
                raise ValueError('原稿备份校验失败，未回写')
            result['可修改'][tab]['原稿备份'] = str(backup)
            ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            status = 'review' if row['status']=='approved' else row['status']
            changed = db.execute('UPDATE research_units SET content=?,revision=?,updated_at=?,status=? '
                                 'WHERE id=? AND revision=?',(new,rev+1,ts,status,uid,rev))
            if changed.rowcount != 1:
                raise RuntimeError('工作台版本发生变化，已回滚')
            db.execute('INSERT INTO unit_versions '
                       '(id,unit_id,revision,content,notes_json,formats_json,pua_marks_json,status,created_at) '
                       'SELECT ?,id,revision,content,notes_json,formats_json,pua_marks_json,status,updated_at '
                       'FROM research_units WHERE id=?',(secrets.token_hex(12),uid))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('record',type=Path)
    parser.add_argument('--apply',action='store_true',help='将明确同意修改的字位写为工作台新版本')
    args = parser.parse_args()
    report = process(json.loads(args.record.read_bytes()),apply=args.apply)
    print(json.dumps(report,ensure_ascii=False,indent=2))
