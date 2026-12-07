"""提取竖排小字的字间空隙，重排为横向短行。图像坐标均来自原图。"""
import cv2
import numpy as np


def trim_edges(block):
    gray = cv2.cvtColor(block,cv2.COLOR_BGR2GRAY)
    height,width = gray.shape
    mask = gray < 155
    # 外侧细版线往往贯穿全高，避开与文字重合的内侧区域。
    left,right = 0,width
    for col in range(min(9,width//5)):
        if mask[:,col].mean()>.40:
            left=col+1
        if mask[:,width-1-col].mean()>.40:
            right=width-1-col
    return block[:,left:right]


def bands(mask):
    points = np.flatnonzero(mask)
    if not len(points):
        return []
    return [(v[0],v[-1]+1) for v in np.split(points,np.flatnonzero(np.diff(points)>1)+1)]


def horizontal(block):
    image = trim_edges(block)
    gray = cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    H,W = gray.shape
    profile = (gray[:,3:-3]<158).sum(axis=1)
    typical = max(22,int(W*.75))
    chunks=[]
    for a,b in bands(cv2.dilate((profile>2).astype("uint8")[:,None],
                               np.ones((int(typical*.46)|1,1),np.uint8)).ravel()):
        ink = np.flatnonzero(profile[a:b]>2)
        if not len(ink):
            continue
        start,end = a+ink[0],a+ink[-1]+1
        if end-start<8:
            continue
        # 动态规划：字高近似统一，优先在暗像素较少的位置切分。
        L=end-start
        if L<=typical*1.5:
            chunks.append(image[start:end])
            continue
        cost=np.full(L+1,np.inf)
        back=np.zeros(L+1,dtype=int)
        cost[0]=0
        for y in range(max(8,typical//2),L+1):
            x=np.arange(max(0,y-int(typical*1.56)),y-max(7,int(typical*.5))+1)
            d=(y-x)/typical
            options=cost[x]+2.5*(d-1)**2
            idx=int(np.argmin(options))
            cut=0 if y==L else min(profile[start+y-1],profile[start+y])/max(W,1)
            cost[y]=options[idx]+6*cut
            back[y]=x[idx]
        y=L
        glyphs=[]
        while y:
            x=back[y]
            glyphs.append(image[start+x:start+y])
            y=x
        chunks.extend(reversed(glyphs))
    if not chunks:
        return image
    size=60
    cols=min(12,len(chunks))
    canvas=np.full((((len(chunks)+cols-1)//cols)*size+12,cols*size+12,3),246,np.uint8)
    for i,glyph in enumerate(chunks):
        h,w=glyph.shape[:2]
        scale=min(53/h,53/w)
        nw,nh=max(1,round(w*scale)),max(1,round(h*scale))
        glyph=cv2.resize(glyph,(nw,nh),interpolation=cv2.INTER_CUBIC)
        y=6+i//cols*size+(size-nh)//2
        x=6+i%cols*size+(size-nw)//2
        canvas[y:y+nh,x:x+nw]=glyph
    return canvas
