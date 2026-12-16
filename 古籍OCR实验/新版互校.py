"""对 1.6 和 1.8 使用相同的读序、视觉票数和外卷用字。此处不载入本卷点校稿。"""
import argparse
import json
from pathlib import Path

from 评测 import clean, columns
from 异体互校 import choose, glyph_table
from 融合 import lattice, decode, language_counts
from 外卷复核 import house_forms, title_check
from 三读复核 import edit_format, load_columns

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "结果/卷三十三复验/VL1.8"
VIEWS = ("版面块", "原始分栏", "折栏")
POST = ("三视图","三视图体例","三模型","三模型体例","版面择字","原栏择字","校对旧稿","校对旧稿保留卷首")


def views(version):
    products = {}
    hashes = {}
    for mode in VIEWS:
        folder = OUT / f"模型{version}" / mode
        pages = []
        for p in range(1,6):
            if mode == "版面块":
                layout = json.loads((ROOT / f"结果/原始整页/p{p:02d}.json").read_bytes())
                positions = range(1,len(layout["raw"]["res"]["parsing_res_list"])+1)
            else:
                positions = [c for page,c in columns if page==p]
            parts = []
            for c in positions:
                path = folder / f"p{p:02d}-c{c:02d}.json"
                row = json.loads(path.read_bytes())
                assert (row["model"],row["page"],row["column"]) == (version,p,c)
                assert row["tokens"] < (1024 if mode == "版面块" else 512), path
                assert row.get("use_cache", False) == (mode == "版面块"), path
                hashes[mode,p,c] = (row["pixels_sha256"],row["transformers"])
                parts.append(clean(row["text"]))
            pages.append("".join(parts))
        products[mode] = pages
    return products,hashes


def process(version, counts):
    products, hashes = views(version)
    combined = []
    multi = []
    for p in range(1,6):
        parts = [products[mode][p-1] for mode in VIEWS]
        for values,weights,target in [
            (parts,[1.6,1,1],combined),
            (parts+[load_columns("折栏通古",p),load_columns("千问分栏",p)],[1.6,1,1,.95,.8],multi)
        ]:
            text = decode(lattice(values),counts,weights=weights,order=3,lm=.55,variant=.25)
            target.append(house_forms(text,counts))
    for name,pages in [("三视图",combined),("三模型",multi)]:
        products[name] = title_check(pages,Path("xj-033.pdf"))
        products[name+"体例"] = edit_format(products[name],keep_scan_headings=True)
    # 保留字数和读序，只在对应的实字位比较单字和异体。旧稿来自无本卷训练的自动分支。
    links = glyph_table()
    old = json.loads((OUT.parent/"脱稿古文择读.json").read_bytes())["pages"]
    for key,source,alternate in [("版面择字",products["版面块"],products["原始分栏"]),
                                 ("原栏择字",products["原始分栏"],products["版面块"]),
                                 ("校对旧稿",old,products["版面块"])]:
        pages = [choose(s,t,counts,links,.4) for s,t in zip(source,alternate)]
        products[key] = edit_format(pages,keep_scan_headings=True)
        if key=="校对旧稿":
            # 卷首按影印读数保留，卷尾仍沿用原有编辑格式。
            products["校对旧稿保留卷首"] = [pages[0], *products[key][1:]]
    for name,pages in products.items():
        path = OUT / f"模型{version}" / f"{name}.json"
        path.write_text(json.dumps(dict(pages=pages), ensure_ascii=False, indent=1),encoding="utf-8")
    return hashes


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--compare",action="store_true")
    args = parser.parse_args()
    counts = language_counts()
    current = process("1.8",counts)
    if args.compare:
        previous = process("1.6",counts)
        assert previous == current, "两次测试使用了不同的图像或运行库"
        print(len(current), "组输入已逐一核对像素哈希和运行库")
