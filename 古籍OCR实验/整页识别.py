"""第一轮基线：每张完整扫描页直接交给官方文档解析管线。"""
import json
from 识别 import ROOT, PAGES, PaddleOCRVL, paddle

if __name__ == "__main__":
    paddle.set_device("gpu:0")
    model = PaddleOCRVL(pipeline_version="v1.6", device="gpu:0")
    dest = ROOT / "结果/原始整页"
    dest.mkdir(exist_ok=True)
    for p in range(1,6):
        path = dest / f"p{p:02d}.json"
        if path.exists():
            continue
        raw = next(iter(model.predict(str(PAGES / f"{p}.png")))).json
        blocks = raw["res"]["parsing_res_list"]
        record = dict(page=p,text="\n".join(b["block_content"] for b in blocks),raw=raw)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(record,ensure_ascii=False,indent=1))
        temp.replace(path)
        print(path.stem,len(record["text"]),flush=True)
