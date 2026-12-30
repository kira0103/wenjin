"""只读回归检查。先运行构建卷首.py，或先生成全书逐页对照。"""
from contextlib import closing
import json
import sqlite3

import pymupdf
from 构建卷首 import CACHE, DB, ORIGINAL, PAGES, PDF, UID, compare


def check_images():
    for num, gs in [("01", PAGES[:-1]), ("08", PAGES[-1:])]:
        with pymupdf.open(next(PDF.glob(f"*宋刻本{num}.pdf"))) as doc:
            for g in gs:
                pg = doc[g-1 if num == "01" else -1]
                embedded = doc.extract_image(pg.get_images()[0][0])
                assert (ORIGINAL/f"{g}.jpg").read_bytes() == embedded["image"], g


def check_spans(text):
    pages = compare(text)
    assert list(map(int, pages)) == list(PAGES)
    assert "".join(text[a:b] for p in pages.values() for a,b in p["parts"]) == text
    for n, p in pages.items():
        if int(n) not in range(3, 13):
            assert p["memo"] and not any(p[k] for k in ("parts", "issues", "links")), n
        for a,b,x,y,w,h,t in p["links"]:
            assert any(c <= a < b <= d for c,d in p["parts"]), (n, a, b)
            assert 0 <= x < x+w <= p["w"] and 0 <= y < y+h <= p["h"], n
        for item in p["issues"]:
            assert any(c <= item["a"] <= item["b"] <= d for c,d in p["parts"]), n
            assert item["confidence"] in {"高", "中", "低"} and item["rec"] and item["why"]
            for x,y,w,h in item["boxes"]:
                assert 0 <= x < x+w <= p["w"] and 0 <= y < y+h <= p["h"], n
    return pages


if __name__ == "__main__":
    check_images()
    with closing(sqlite3.connect(DB.as_uri()+"?mode=ro", uri=True)) as con:
        latest, raw = con.execute("SELECT revision,content FROM research_units WHERE id=?", (UID,)).fetchone()
        old = dict(con.execute("SELECT revision,content FROM unit_versions WHERE unit_id=? AND revision<=4", (UID,)))
    cached = json.loads((CACHE/"卷首.json").read_text("utf-8"))
    assert (cached["uid"], cached["rev"], cached["text"]) == (UID, latest, raw), "请先刷新卷首"
    assert cached["pages"] == check_spans(raw)
    for text in old.values():
        check_spans(text)
    if 4 in old:
        text = old[4]
        p = check_spans(text)["4"]
        assert [(text[i["a"]:i["b"]],i["o"]) for i in p["issues"]] == [("□","耶"), ("防","抽")]
        # 仅在内存改动。插字、脱字或统一换行后，后续页不应错位，修正处应从队列消失。
        for replacement in ("何所昉𠀀乎", "何所乎", "何所，昉乎"):
            revised = text.replace("何所昉乎", replacement).replace("\r\n", "\n")
            revised = revised.replace("防繹", "抽繹").replace("要□", "要耶")
            page = check_spans(revised)["4"]
            assert not page["issues"]
            assert [q[2:] for q in page["links"]] == [q[2:] for q in p["links"]]
    print(f"已校验 {len(PAGES)} 页内嵌原图、卷首 v{latest} 全文及 {len(old)} 个历史版的对照范围。")
