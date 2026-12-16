import sys,os,time,cv2,json,csv
import numpy as np
from pathlib import Path
import pymupdf as fitz
from concurrent.futures import ProcessPoolExecutor
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE.parent))
from 跨卷分栏 import edges,line,PDF,crop_column
from 版框 import FRAMES
CACHE=BASE.parent/'运行缓存/全书防'
CACHE.mkdir(exist_ok=True)
OUT=BASE.parent/'结果/全书防字核验'
books=list(csv.DictReader((PDF/'卷表_切分清单.csv').read_text(encoding='utf-8-sig').splitlines()))
cv2.setNumThreads(1)
def frame(src):
    gray=cv2.cvtColor(src,cv2.COLOR_BGR2GRAY) if src.ndim==3 else src
    mask=gray<143
    y=mask.sum(1); top=line(y,180,145);bottom=line(y,1390,130)
    w=mask.shape[1]
    try:
        fs=[edges(mask,top,bottom,k) for k in range(2)]
        if any(not (695<f[1]-f[0]<980 and min(f)>0 and max(f)<w) for f in fs):raise ValueError()
    except (ValueError,IndexError):
        fs=[[round(x*w/2006) for x in f] for f in FRAMES[0]]
    return [int(top),int(bottom),[[int(q) for q in f] for f in fs]]
def getpage(doc,no,color=0):
    page=doc[no-1]
    ids=page.get_images()
    if ids:
        obj=max(ids,key=lambda o:o[2]*o[3])
        im=cv2.imdecode(np.frombuffer(doc.extract_image(obj[0])['image'],np.uint8),color)
    else:
        pix=page.get_pixmap();im=cv2.imdecode(np.frombuffer(pix.tobytes('png'),np.uint8),color)
    if len(im)!=1536:im=cv2.resize(im,(2006,1536))
    return im
def prepare(v):
    k=v['文件'][:-4]
    dst=CACHE/(k+'.npy')
    if dst.exists():return
    meta=[];ims=[]
    with fitz.open(PDF/v['文件']) as doc:
        for i in range(len(doc)):
            im=getpage(doc,i+1)
            top,bottom,fs=frame(im)
            meta.append([top,bottom,fs])
            # 两行小字自右而左。每行独立送入识别模型。
            for f in fs:
                for j in range(7):
                    col=crop_column(im,f,j,top+4,bottom-4)
                    m=col.shape[1]//2
                    for sub in [col[:,m+1:-2],col[:,2:m-1]]:
                        ims.append(cv2.resize(np.rot90(sub),(768,48)))
    (CACHE/(k+'.frame')).write_text(json.dumps(meta),'utf8')
    tmp=dst.with_suffix('.tmp')
    with tmp.open('wb') as s:np.save(s,np.stack(ims))
    tmp.replace(dst)
if __name__=='__main__':
    t=time.time()
    with ProcessPoolExecutor(6) as pool:
        for i,x in enumerate(pool.map(prepare,books)):
            if i%10==0:print(i,round(time.time()-t,2),flush=True)
