"""按影印栏内的字号和读序分块，再独立调用同一 GPU 模型。"""
import json
import cv2
from 识别 import FRAMES, ROOT, PAGES, PaddleOCRVL, crop_column, paddle

from 版框 import zones, regions


def main():
    out = ROOT / "结果/细分分栏"
    out.mkdir(exist_ok=True)
    paddle.set_device("gpu:0")
    model = PaddleOCRVL(pipeline_version="v1.6", device="gpu:0", use_layout_detection=False,
                        use_doc_orientation_classify=False, use_doc_unwarping=False)
    for p, halves in enumerate(FRAMES, 1):
        page = cv2.imread(str(PAGES / f"{p}.png"))
        for column in range(1,15):
            src = ROOT / f"结果/原始分栏/p{p:02d}-c{column:02d}.json"
            if not src.exists():
                continue
            dest = out / src.name
            if dest.exists():
                continue
            half, index = divmod(column-1, 7)
            crop = crop_column(page, halves[half], index, 117,1455)
            spans = zones[p].get(column, [(60,726)])
            parts = []
            for region in regions(crop, spans):
                gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
                if (gray[3:-3, 6:-6] < 120).mean() < .012:
                    continue
                padded = cv2.copyMakeBorder(region, 8,8,12,12,cv2.BORDER_CONSTANT,value=(245,245,245))
                res = next(iter(model.predict(padded, use_layout_detection=False,
                                use_chart_recognition=False, use_seal_recognition=False,
                                max_pixels=1003520, max_new_tokens=160))).json
                parts.append("\n".join(b["block_content"] for b in res["res"]["parsing_res_list"]))
            temp = dest.with_suffix(".tmp")
            temp.write_text(json.dumps(dict(page=p,column=column,text="\n".join(parts),
                                           parts=parts),ensure_ascii=False,indent=1))
            temp.replace(dest)
            print(dest.stem, flush=True)


if __name__ == "__main__":
    main()
