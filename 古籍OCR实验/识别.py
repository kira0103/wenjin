"""在 WSL 中用 PaddleOCR-VL-1.6 逐栏识别《续集》第三十三卷。"""
import hashlib
import json
import os
from pathlib import Path

os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")

import cv2
import numpy as np
import paddle
from paddleocr import PaddleOCRVL

ROOT = Path(__file__).resolve().parent
PAGES = ROOT / "运行缓存/ocr-vl16/pages"
OUT = ROOT / "结果/原始分栏"
from 版框 import FRAMES, crop_column


def main():
    assert paddle.device.is_compiled_with_cuda()
    paddle.set_device("gpu:0")
    print("GPU", paddle.device.cuda.get_device_name(), flush=True)
    model = PaddleOCRVL(pipeline_version="v1.6", device="gpu:0", use_layout_detection=False,
                        use_doc_orientation_classify=False, use_doc_unwarping=False)
    OUT.mkdir(parents=True, exist_ok=True)
    for page_no, halves in enumerate(FRAMES, 1):
        page = cv2.imread(str(PAGES / f"{page_no}.png"))
        for half, frame in enumerate(halves):
            for i in range(7):
                column = half * 7 + i + 1
                # 末页左半叶仅卷尾题（自右数第三栏）。
                if page_no == 5 and column not in (1, 2, 3, 4, 5, 10):
                    continue
                path = OUT / f"p{page_no:02d}-c{column:02d}.json"
                crop = crop_column(page, frame, i, 117, 1455)
                key = hashlib.sha256(crop.tobytes()).hexdigest()
                if path.exists() and json.loads(path.read_text())["crop_sha256"] == key:
                    continue
                result = next(iter(model.predict(crop, use_layout_detection=False,
                              use_chart_recognition=False, use_seal_recognition=False,
                              max_pixels=1003520)))
                raw = result.json
                blocks = raw.get("res", raw)["parsing_res_list"]
                record = dict(page=page_no, column=column, crop_sha256=key,
                              text="\n".join(b["block_content"] for b in blocks), raw=raw)
                temp = path.with_suffix(".tmp")
                temp.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
                temp.replace(path)
                print(path.stem, record["text"][:70], flush=True)


if __name__ == "__main__":
    main()
