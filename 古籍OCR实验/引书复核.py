"""仅检索影印所引的独立古籍。保存来源哈希、卷文件名、前后锚及替换内容。"""
import argparse
import concurrent.futures
import hashlib
import io
import json
import re
import urllib.request
import zipfile
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

from 释读同形字 import common
from 同字误差 import LAB, ROOT

BOOKS = {"KR2a0001":"史記","KR2a0007":"前漢書","KR2a0015":"晉書","KR2e0003":"戰國策",
         "KR3c0005":"韓非子","KR4c0045":"五百家注昌黎文集","KR1b0003":"尚書正義","KR1h0003":"孟子注疏"}
CACHE=ROOT/"运行缓存/引书"
CJK=re.compile(r"[\u3400-\u9fff\U00020000-\U000323af]")


def download(book):
    CACHE.mkdir(exist_ok=True)
    path=CACHE/(book+".zip")
    if not path.exists():
        for branch in ("WYG","master"):
            url=f"https://codeload.github.com/kanripo/{book}/zip/refs/heads/{branch}"
            try:
                with urllib.request.urlopen(url,timeout=90) as r:
                    data=r.read()
                with zipfile.ZipFile(io.BytesIO(data)) as archive:
                    assert any(n.endswith(".txt") for n in archive.namelist())
                path.write_bytes(data)
                break
            except urllib.error.HTTPError as ex:
                if ex.code!=404:raise
        assert path.is_file(),book
    return dict(title=BOOKS[book],url=f"https://github.com/kanripo/{book}",sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def bodies(data):
    data=re.sub(r"(?m)^\s*#.*$|(?m:^\s*\*+[^\n]*$)|<[^>]+>", "",data)
    stripped=re.sub(r"\([^()]*\)|（[^（）]*）","",data)
    yield "".join(CJK.findall(stripped))
    if stripped!=data:yield "".join(CJK.findall(data))


def proposals(pages):
    anchors=defaultdict(list)
    for p,s in enumerate(pages):
        normalized="".join(map(common,s))
        for i in range(len(s)-3):
            anchors[normalized[i:i+4]].append((p,i))
    matches=defaultdict(set)
    for book in BOOKS:
        with zipfile.ZipFile(CACHE/(book+".zip")) as archive:
            for f in sorted(archive.namelist()):
                if not re.search(r"/KR\w+_\d+\.txt$",f):continue
                for body in bodies(archive.read(f).decode("utf-8-sig")):
                    s="".join(map(common,body))
                    recent=defaultdict(list)
                    for j in range(len(s)-3):
                        found=anchors.get(s[j:j+4])
                        if not found:continue
                        for p,i in found:
                            recent[p]=[(t,k) for t,k in recent[p] if j-t<=18]
                            for t,k in recent[p]:
                                if not (5<=j-t and 5<=i-k<=18 and abs((j-t)-(i-k))<=3):continue
                                old,new=pages[p][k+4:i],body[t+4:j]
                                a,b="".join(map(common,old)),"".join(map(common,new))
                                for tag,u,v,w,z in SequenceMatcher(None,a,b,autojunk=False).get_opcodes():
                                    if tag=="equal" or max(v-u,z-w)>3:continue
                                    anchor=(p,k+4+u,k+4+v,new[w:z])
                                    matches[anchor].add((book,Path(f).name,body[t:j+4]))
                            recent[p].append((j,i))
    return matches


def apply(pages,hits,mode,views):
    from 留页择字 import slots
    result=list(pages)
    applied=[]
    for p,s in enumerate(pages):
        conf=defaultdict(set)
        for q,a,b,w in hits:
            if p==q:conf[a,b].add(w)
        aligned=[slots(s,v[p]) for v in views]
        limit=len(s)+1
        for (a,b),options in sorted(conf.items(),reverse=True):
            if b>=limit or len(options)!=1:continue
            w=next(iter(options))
            lo,hi=(2*a,2*a+1) if a==b else (2*a+1,2*b)
            seen=sum("".join(map(common,"".join(v[lo:hi])))=="".join(map(common,w)) for v in aligned)
            if mode=="实证" and seen==0:continue
            if mode=="单字" and max(len(w),b-a)>1:continue
            evidence=sorted(hits[p,a,b,w])
            applied.append(dict(page=p+1,index=a,old=s[a:b],new=w,visual_views=seen,sources=evidence))
            result[p]=result[p][:a]+w+result[p][b:]
            limit=a
    return result,applied


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("input",nargs="?")
    args=parser.parse_args()
    if not args.input:
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            catalog=dict(zip(BOOKS,pool.map(download,BOOKS)))
        (LAB/"引书目录.json").write_text(json.dumps(catalog,ensure_ascii=False,indent=1),encoding="utf-8")
    else:
        from 三读复核 import load_columns
        pages=json.loads((LAB/f"{args.input}.json").read_bytes())["pages"]
        hits=proposals(pages)
        views=[[load_columns(name,p) for p in range(1,6)] for name in ("千问分栏","千问看图校字")]
        views.extend(json.loads((LAB/f"{name}.json").read_bytes())["pages"] for name in ("通古复读","原最佳自动稿"))
        for mode in ("实证","单字","短句"):
            result,audit=apply(pages,hits,mode,views)
            (LAB/f"{args.input}引书{mode}.json").write_text(json.dumps(dict(pages=result,changes=audit),ensure_ascii=False,indent=1),encoding="utf-8")
