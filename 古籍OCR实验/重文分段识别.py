"""在独立检测的竖划两侧重读小字，保留竖划位置。"""
from pathlib import Path
import json,os
os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK","True")
from paddleocr import PaddleOCRVL

root=Path(__file__).resolve().parent
source=root/"运行缓存/重文分段"
out=root/"结果/卷三十三复验/重文分段读数"
out.mkdir(parents=True,exist_ok=True)
model=PaddleOCRVL(pipeline_version="v1.6",device="gpu:0",use_layout_detection=False,
                  use_doc_orientation_classify=False,use_doc_unwarping=False)
for f in sorted(source.glob("*.png")):
    target=out/f.with_suffix(".json").name
    if target.exists():continue
    data=model.predict(str(f),use_queues=False,max_new_tokens=90,use_layout_detection=False,
                       use_chart_recognition=False,use_seal_recognition=False)[0].json["res"]
    text="\n".join(b["block_content"] for b in data["parsing_res_list"])
    tmp=target.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(image=f.name,text=text),ensure_ascii=False),encoding="utf-8")
    tmp.replace(target)
