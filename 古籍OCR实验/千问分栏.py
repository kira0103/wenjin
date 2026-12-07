"""逐栏读取本机 Qwen3-VL 服务。输入仅含原版栏图，结果按页栏缓存。"""
import base64
import json
import urllib.request
import argparse
from pathlib import Path

import cv2
import numpy as np
from 版框 import FRAMES, crop_column
from 评测 import columns, clean, alignment

ROOT = Path(__file__).resolve().parent
DEST = ROOT / "结果/卷三十三复验/千问分栏"
PROMPT = ("逐字转录图片里的古籍书栏。自上而下。遇双行夹注，在每组夹注中先读右行再读左行，"
          "然后接着读下面的大字。黑底白字也读。保留繁體與古字，竖划重文号录作丨。"
          "只输出连续的转录文字，不作说明。")


def read_column(crop, draft=None):
    img = cv2.copyMakeBorder(crop, 8, 8, 35, 35, cv2.BORDER_CONSTANT, value=(244, 244, 244))
    _, buf = cv2.imencode(".png", img)
    data = "data:image/png;base64," + base64.b64encode(buf).decode("ascii")
    prompt = PROMPT
    if draft is not None:
        prompt += ("下面是这一栏的初步 OCR，可能有误。请对照图像纠正漏字、讹字和读序，"
                   "初稿中已经展开且能确认的重文可以保留。只返回校正后的古籍正文。初稿：" + draft)
    body = dict(messages=[dict(role="user", content=[
        dict(type="image_url", image_url=dict(url=data)), dict(type="text", text=prompt)])],
        temperature=0, max_tokens=230, seed=42)
    req = urllib.request.Request("http://127.0.0.1:18461/v1/chat/completions",
                                 json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as response:
        answer = json.load(response)
    choice = answer["choices"][0]
    return dict(text=choice["message"]["content"], finish=choice["finish_reason"])


def drafts():
    pages=json.loads((DEST.parent/"异体互校候选.json").read_bytes())
    result={}
    for p,page in enumerate(pages,1):
        owners=[]
        pieces=[]
        for pn,c in columns:
            if pn!=p:
                continue
            src=ROOT/f"结果/原始分栏/p{p:02d}-c{c:02d}.json"
            s=clean(json.loads(src.read_bytes())["text"])
            pieces.append(s)
            owners.extend([c]*len(s))
            result[p,c]=""
        for tag,i,j in alignment("".join(pieces),page):
            if tag!="D":
                result[p,owners[min(i,len(owners)-1)]]+=page[j]
    return result


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--proof",action="store_true")
    args=parser.parse_args()
    dest=DEST.parent/"千问看图校字" if args.proof else DEST
    dest.mkdir(exist_ok=True)
    hints=drafts() if args.proof else {}
    for p, c in columns:
        path = dest / f"p{p:02d}-c{c:02d}.json"
        if path.is_file():
            continue
        buf = np.fromfile(ROOT / f"运行缓存/ocr-vl16/pages/{p}.png", dtype=np.uint8)
        half, index = divmod(c - 1, 7)
        crop = crop_column(cv2.imdecode(buf, cv2.IMREAD_COLOR), FRAMES[p-1][half], index, 117, 1455)
        record = read_column(crop,hints.get((p,c)))
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(dict(page=p, column=c, **record), ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
        print(p, c, record["text"][:12], flush=True)
