"""以原样本的版面标记学习单/双行切分，不需要测试卷文字。"""
from 跨卷分栏 import OUT,CACHE,ROOT,samples,key,read,save,write_image
from 版框 import zones
from 重排 import trim_edges,bands
import cv2
import numpy as np


def load(path):
    return cv2.imdecode(np.fromfile(path,np.uint8),1)


def features(im):
    ink=cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)
    gray=cv2.resize(ink,(112,round(len(ink)*112/ink.shape[1])))
    g=(gray[:,8:-8]<140).astype(np.float32)
    features=[]
    for height in (32,72,136):
        prof=cv2.blur(g,(1,height))[::6]
        s=prof.reshape(len(prof),12,8)
        cut=prof[:,34:62]
        feats=[s.mean(2),s.max(2),s.std(2),cut.max(1)[:,None],cut.min(1)[:,None]]
        for mask in [g,g[:,8:40],g[:,56:88]]:
            vec=mask.sum(1)
            feats.append(cv2.blur((vec<2).astype(np.float32)[:,None],(1,height))[::6])
        features.extend(feats)
    return np.ascontiguousarray(np.hstack(features)),6*im.shape[1]/112


def train():
    cv2.setRNGSeed(33)
    xs=[];ys=[]
    for path in sorted((ROOT/"结果/卷三十三复验/人工核验/原图").glob("p??-c??.png")):
        p,c=int(path.stem[1:3]),int(path.stem[5:])
        pairs=zones[p].get(c,[(60,726)])
        im=load(path)
        for shift in (0,7,-7):
            x,scale=features(np.roll(im,shift,axis=1))
            xs.append(x)
            ys.extend(int(any(2*a-117<=i*scale<2*b-117 for a,b in pairs)) for i in range(len(x)))
    import sys
    sys.path.append(str(ROOT/"运行缓存/分区依赖"))
    from sklearn.ensemble import RandomForestClassifier
    clf=RandomForestClassifier(n_estimators=40,max_depth=13,min_samples_leaf=4,random_state=33,n_jobs=4)
    clf.fit(np.vstack(xs),np.array(ys,np.int32))
    clf.n_jobs=1
    return clf


def layout(im,clf):
    x,scale=features(im)
    votes=40*clf.predict_proba(x)[:,1]
    smooth=cv2.blur(votes[:,None],(1,13))[:,0]
    small=smooth>20
    for b,e in bands(~small):
        if e-b<10:small[b:e]=True
    for b,e in bands(small):
        if e-b<10:small[b:e]=False
    ink=(cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)<140).astype(float)
    prof=ink[:,6:-6].sum(1)
    cuts=[0]
    for i in np.flatnonzero(np.diff(small)):
        pos=int((i+.5)*scale)
        a,b=max(cuts[-1]+14,pos-28),min(len(im)-12,pos+29)
        if a>=b:continue
        cuts.append(a+int(np.argmin(prof[a:b]+abs(np.arange(a,b)-pos)*.25)))
    cuts.append(len(im))
    pieces=[]
    for j,(a,b) in enumerate(zip(cuts,cuts[1:])):
        mid=im.shape[1]//2
        if bool(small[0])^(j%2==1):
            prof=ink[a:b].mean(0)
            offset=round(mid*.17)
            n=mid-offset+int(prof[mid-offset:mid+offset+1].argmax())
            if prof[n]<.39:n=mid
            for l,r in [(n+1,im.shape[1]-1),(1,n)]:
                pieces.append([l,a,r,b,False])
        else:
            pieces.append([0,a,im.shape[1],b,True])
    return pieces


def fold(im,pieces):
    lanes=[]
    for l,a,r,b,_ in pieces:
        crop=trim_edges(im[a:b,l:r])
        if not crop.size:continue
        scaled=cv2.resize(crop,(66,max(1,round(len(crop)*66/crop.shape[1]))),interpolation=cv2.INTER_CUBIC)
        prof=(cv2.cvtColor(scaled,cv2.COLOR_BGR2GRAY)[:,5:-5]<145).sum(axis=1)
        ix=np.flatnonzero(prof>2)
        if len(ix)<8:continue
        a=max(0,ix[0]-4);b=min(len(prof),ix[-1]+5)
        while b-a>540:
            lo=a+380;hi=a+510
            target=lo+int(np.argmin(prof[lo:hi]))
            lanes.append(scaled[a:target]);a=target
        lanes.append(scaled[a:b])
    if not lanes:return im
    canvas=np.full((max(len(v) for v in lanes)+24,len(lanes)*82+20,3),247,np.uint8)
    for n,lane in enumerate(reversed(lanes)):
        canvas[12:12+len(lane),10+n*82:76+n*82]=lane
    return canvas


def render():
    clf=train()
    for v in samples():
        k=key(v);directory=CACHE/k
        geometry={}
        for row in read(directory/"版框.json"):
            for c in row["columns"]:
                f=f'p{row["page"]:02d}-c{c:02d}'
                im=load(OUT/k/"原图"/(f+".png"))
                pieces=layout(im,clf)
                geometry[f]=pieces
                write_image(directory/"折栏"/(f+".png"),fold(im,pieces))
        save(directory/"分区.json",geometry)
        print(k,len(geometry),sum(t[-1] for p in geometry.values() for t in p))


if __name__=="__main__":
    render()
