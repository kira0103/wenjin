"""在相同分栏上获取三组独立图像读数，供后续多路择字。"""
import argparse
import faulthandler
import json
import cv2
import numpy as np
from 识别 import ROOT, PAGES, FRAMES, crop_column, PaddleOCRVL, paddle
from 细分识别 import regions,zones
from 重排 import horizontal,trim_edges


def pieces(region, view):
    image=trim_edges(region)
    gray=cv2.cvtColor(image,cv2.COLOR_BGR2GRAY)
    h,w=gray.shape
    if (gray[3:-3,5:-5]<120).mean()<.012:
        return
    if view=="横排" and w<85:
        yield horizontal(region)
        return
    if view=="去底":
        background=cv2.dilate(gray,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(25,25)))
        gray=cv2.divide(gray,background,scale=248)
        image=cv2.cvtColor(cv2.GaussianBlur(gray,(3,3),.45),cv2.COLOR_GRAY2BGR)
    if view=="短段" and h>420 and w<85:
        profile=(gray[:,4:-4]<150).sum(axis=1)
        targets=np.linspace(0,h,int(np.ceil(h/360))+1,dtype=int)[1:-1]
        cuts=[t-35+int(np.argmin(profile[t-35:t+36])) for t in targets]
        for part in np.split(image,cuts):
            yield cv2.resize(part,None,fx=1.6,fy=1.6,interpolation=cv2.INTER_CUBIC)
    else:
        yield image


def main():
    faulthandler.dump_traceback_later(120,repeat=True)
    parser=argparse.ArgumentParser()
    parser.add_argument("views",nargs="+",choices=["横排","去底","短段"])
    args=parser.parse_args()
    paddle.set_device("gpu:0")
    model=PaddleOCRVL(pipeline_version="v1.6",device="gpu:0",use_layout_detection=False,
                      use_doc_orientation_classify=False,use_doc_unwarping=False)
    for view in args.views:
        out=ROOT/"结果"/f"{view}分栏"
        out.mkdir(exist_ok=True)
        for p,halves in enumerate(FRAMES,1):
            page=cv2.imread(str(PAGES/f"{p}.png"))
            for column in range(1,15):
                filename=f"p{p:02d}-c{column:02d}.json"
                if not (ROOT/"结果/原始分栏"/filename).exists() or (out/filename).exists():
                    continue
                half,i=divmod(column-1,7)
                print(view,filename,flush=True)
                crop=crop_column(page,halves[half],i,117,1455)
                parts=[]
                for region in regions(crop,zones[p].get(column,[(60,726)])):
                    for piece in pieces(region,view):
                        padded=cv2.copyMakeBorder(piece,10,10,14,14,cv2.BORDER_CONSTANT,value=(246,246,246))
                        res=model.predict(padded,use_layout_detection=False,use_chart_recognition=False,
                                      use_queues=False,use_seal_recognition=False,max_pixels=1003520,max_new_tokens=150)[0].json
                        parts.append("\n".join(b["block_content"] for b in res["res"]["parsing_res_list"]))
                temp=(out/filename).with_suffix(".tmp")
                temp.write_text(json.dumps(dict(page=p,column=column,text="\n".join(parts),parts=parts),
                                           ensure_ascii=False,indent=1))
                temp.replace(out/filename)
            print(view,p,flush=True)
    faulthandler.cancel_dump_traceback_later()


if __name__=="__main__":
    main()
