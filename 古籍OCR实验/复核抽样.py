"""只读核对抽样过程，永远不自动替换已选的卷。"""
import csv
import random
import sqlite3
from contextlib import closing
from 导出对照 import path,uid
from 跨卷分栏 import OUT,PDF,read


def cn(n):
    ds="零一二三四五六七八九"
    a,b=divmod(n,10)
    return (("" if a==1 else ds[a])+"十" if a else "")+(ds[b] if b else "")


def main():
    batch=read(OUT/"抽样.json")
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        names=dict(db.execute("select title,id from research_units where project_id=(select project_id from research_units where id=?) and length(content)>0",(uid,)))
    pool=[]
    for row in csv.DictReader((PDF/'卷表_切分清单.csv').read_text(encoding='utf-8-sig').splitlines()):
        title=row['集'].translate(str.maketrans("續後別","续后别"))+'第'+cn(int(row["卷次"]))+'卷'
        if title in names and (PDF/row["文件"]).exists() and names[title]!=uid:
            pool.append(dict(title=title,unit=names[title],pdf=row['文件'],pages=int(row['页数']),boundary=row['卷界置信']))
    selected=random.Random(batch["seed"]).sample(pool,3)
    if len(pool)!=batch["eligible"] or selected!=batch["volumes"]:
        raise ValueError("候选卷已变动，保留原始抽样清单")
    print(len(pool),[r["title"] for r in selected])


if __name__=="__main__":
    main()
