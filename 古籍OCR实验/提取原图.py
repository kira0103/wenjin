"""逐页提取这个按卷 PDF 内嵌的单幅扫描原图。"""
from pathlib import Path
from io import BytesIO
from PIL import Image
import pymupdf

root = Path(__file__).resolve().parent
source = root.parent / "中华再造善本_合璧事类备要/02_影印/按卷_v6/xj-033.pdf"
out = root / "运行缓存/ocr-vl16/pages"
out.mkdir(parents=True, exist_ok=True)
with pymupdf.open(source) as doc:
    assert len(doc) == 5
    for index, page in enumerate(doc, 1):
        (scan,) = page.get_images()
        image = Image.open(BytesIO(doc.extract_image(scan[0])["image"]))
        assert image.size == (2006, 1536) and page.rotation == 0
        image.save(out / f"{index}.png")
