"""同书跨卷入口。新批次从 PDF 起跑，已有批次复用原始冻结稿与按图片摘要校验的 GPU 读数。"""
import argparse
import os
import sys
import hashlib
import subprocess
from 跨卷分栏 import ROOT,OUT,CACHE,PDF,samples,key,read
from 通用复核 import run as refine,digest

GPU=ROOT.parent/"中华再造善本_合璧事类备要/_analysis/ocr_pilot/venv/Scripts/python.exe"


def launch(script,*args,gpu=False):
    env=os.environ.copy()
    if gpu:
        env["PYTHONPATH"]=os.pathsep.join(str(ROOT/"运行缓存"/name) for name in ("VL18依赖","通古依赖"))
    print("运行",script,*args,flush=True)
    subprocess.run([str(GPU if gpu else sys.executable),"-X","utf8","-u",str(ROOT/script),*args],
                   cwd=ROOT.parent,env=env,check=True)


def matches(v,kind,view):
    k=key(v)
    work=CACHE/k
    if view=="大字":
        names=read(work/"大字目录.json")
    else:
        names=list(read(work/"校栏分区.json"))
        if view.endswith("半叶"):
            names=sorted({n[:5]+f'{(int(n[-2:])-1)//7+1:02d}' for n in names})
    folder=OUT/k/"通用P0/原图" if view=="校栏" else work/view
    for n in names:
        dest=work/(kind+view)/(n+".json")
        if not dest.exists():return False
        rec=read(dest)
        if (rec["model"]!=kind or rec["view"]!=view or
                rec["sha"]!=hashlib.sha256((folder/(n+".png")).read_bytes()).hexdigest()):
            return False
    return bool(names)


def main():
    opt=argparse.ArgumentParser(description=__doc__)
    opt.add_argument("--open",action="store_true",help="结束后打开核验总览")
    args=opt.parse_args()
    volumes=samples()
    if not volumes or len({key(v) for v in volumes})!=len(volumes):
        raise ValueError("卷清单为空或有重复卷")
    needed=[]
    for v in volumes:
        k=key(v)
        if not (PDF/v["pdf"]).is_file():raise FileNotFoundError(v["pdf"])
        base=OUT/k/"冻结识别.json"
        if not base.exists():
            needed.append(v)
        else:
            original=read(base)
            if original["volume"]!=v or digest(original["text"])!=original["sha256"]:
                raise ValueError("首轮基线不一致 "+k)
    if needed:
        from 跨卷合并 import exclusions,language_counts,assemble
        # 已冻结的批次不得悄悄改变留出卷集合。
        blocked=exclusions()
        for v in volumes:
            if v not in needed and set(read(OUT/key(v)/"冻结识别.json")["exclude"])!=set(blocked):
                raise ValueError("抽样批次改变，请将新批次与历史冻结稿分目录保存")
        launch("跨卷分栏.py")
        launch("跨卷折栏.py")
        for version in ("1.8","通古","1.6"):
            modes=["折栏","半叶"] if version=="通古" else ["原栏","折栏","半叶"]
            launch("跨卷识别.py",version,*modes,gpu=True)
        launch("跨卷千问.py")
        counts=language_counts(exclude=blocked)
        for v in needed:assemble(v,counts,blocked)
        del counts
    else:
        print("已校验首轮冻结稿，保留原文和判读。",flush=True)
    launch("通用校栏.py")
    for version,views in (("1.8",["校栏","大字"]),("通古",["校半叶","校栏"])):
        tasks=[view for view in views if not all(matches(v,version,view) for v in volumes)]
        if tasks:launch("跨卷识别.py",version,*tasks,gpu=True)
        else:print(version,"已核对校栏图像摘要，复用读数。",flush=True)
    for v in volumes:refine(v)
    launch("同卷复核.py")
    launch("跨卷核验.py",*(["--open"] if args.open else []))


if __name__=="__main__":main()
