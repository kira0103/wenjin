"""提取 PDF 内嵌原图供本地离线核验，保留整页以便左右移栏。"""
from 全书切栏 import *
def extract(v):
    k=v['文件'][:-4]
    d=OUT/'影印'/k
    d.mkdir(exist_ok=True,parents=True)
    with fitz.open(PDF/v['文件']) as doc:
        for i,page in enumerate(doc,1):
            f=d/f'{i}.jpg'
            if f.exists():continue
            obj=max(page.get_images(),key=lambda x:x[2]*x[3])
            pic=doc.extract_image(obj[0])
            tmp=f.with_suffix('.tmp')
            tmp.write_bytes(pic['image'])
            tmp.replace(f)
if __name__=='__main__':
    OUT.mkdir(parents=True,exist_ok=True)
    (OUT/'.gitignore').write_text('影印/\n*.zip\n',encoding='utf8')
    front = OUT/'影印/intro'
    front.mkdir(parents=True,exist_ok=True)
    with fitz.open(next(PDF.parent.parent.glob('*宋刻本01.pdf'))) as doc:
        for i in range(3,8):
            f=front/f'{i}.jpg'
            if not f.exists():
                f.write_bytes(doc.extract_image(doc[i-1].get_images()[0][0])['image'])
    with ProcessPoolExecutor(3) as pool:
        for i,_ in enumerate(pool.map(extract,books)):
            if i%50==0:print(i,flush=True)
