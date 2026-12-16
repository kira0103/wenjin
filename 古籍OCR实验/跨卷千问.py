"""只在推理期间启动本地千问，服务只绑定回环地址。"""
import subprocess,time,urllib.request,hashlib,concurrent.futures
from 跨卷分栏 import ROOT,CACHE,OUT,read,samples,key,save
from 跨卷折栏 import load
from 千问分栏 import read_column


def infer(pair):
    path,dest=pair
    sha=hashlib.sha256(path.read_bytes()).hexdigest()
    if dest.exists() and read(dest)["sha"]==sha:return
    for n in range(3):
        try:
            answer=read_column(load(path))
            save(dest,dict(sha=sha,model="Qwen3-VL-8B",**answer))
            return
        except Exception:
            if n==2:raise
            time.sleep(2)


def main():
    tasks=[]
    for v in samples():
        k=key(v)
        for r in read(CACHE/k/"版框.json"):
            for c in r["columns"]:
                n=f'p{r["page"]:02d}-c{c:02d}'
                tasks.append((OUT/k/"原图"/(n+".png"),CACHE/k/"千问"/(n+".json")))
    binary=ROOT/"运行缓存/llama-cuda-b9000/llama-server.exe"
    model=ROOT/"运行缓存/Qwen3VL"
    args=[str(binary),"-m",next(model.glob("Qwen*.gguf")).name,"--mmproj",next(model.glob("mmproj*.gguf")).name,
          "--host","127.0.0.1","--port","18461","-c","8192","-np","8","-ngl","99","-fa","on","--cache-ram","0"]
    with (CACHE/"千问服务.log").open("wb") as log:
        server=subprocess.Popen(args,stdout=log,stderr=log,cwd=model,creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            for _ in range(120):
                if server.poll() is not None:raise RuntimeError("请检查千问服务.log")
                try:
                    with urllib.request.urlopen("http://127.0.0.1:18461/health",timeout=2) as res:
                        if res.status==200:break
                except OSError:time.sleep(1)
            else:raise TimeoutError()
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                for i,_ in enumerate(pool.map(infer,tasks),1):
                    if i%20==0:print(i,len(tasks),flush=True)
        finally:
            server.terminate()
            server.wait()


if __name__=="__main__":
    main()
