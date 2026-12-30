"""将本轮 GPT 核图对应的短文、定位和建议打包给其他电脑。

在制作核验包的电脑上运行。只读取既有的对照缓存，不打开工作台或判读库。
影印图片另存。每个 doc 用 ' ' * doc['offset'] + doc['text'] 还原绝对字位。
"""
from collections import Counter
from functools import lru_cache
import gzip
import json
import os

import build
import triage
import visual_panel
from source import END, INDEX, OUT, PAGES, VOLS, digest, group, read

DEST = OUT / "跨机资料" / "核验.json.gz"
RADIUS = 24


@lru_cache(maxsize=8)
def document(k):
    doc = read(PAGES / "稿" / (k + ".json"))
    if doc["k"] != k or digest(doc["text"]) != doc["hash"] or len(doc["text"]) != doc["n"]:
        raise ValueError(f"{k} 稿本缓存校验失败")
    return doc


def fragments(doc, issues):
    """只收录核验所需的短文。省略范围用等长空格隔开，保留 Python 码点偏移。"""
    key, text = doc["k"], doc["text"]
    spans = []
    for item in sorted(issues, key=lambda x: x["a"]):
        if item["k"] != key:
            continue
        a, b = item["a"], item["b"]
        if (not 0 <= a <= b <= len(text) or text[max(0, a - 12):a] != item["before"]
                or text[b:b + 12] != item["after"]):
            raise ValueError(f"{item['id']} 原文或上下文与对照不符")
        left, right = max(0, a - RADIUS), min(len(text), b + RADIUS)
        if spans and spans[-1][2] >= left:
            spans[-1][2] = max(spans[-1][2], right)
        else:
            spans.append([key, left, right])
    offset = cursor = spans[0][1] if spans else 0
    chunks = []
    for _, left, right in spans:
        chunks.extend((" " * (left - cursor), text[left:right]))
        cursor = right
    public = {name: doc[name] for name in ("k", "t", "rev", "uid", "hash", "n")}
    return dict(public, offset=offset, text="".join(chunks)), spans


def make_page(g, pg, meta, expected):
    """沿用正式服务的核图和原页坐标，剪裁无关稿文，不读取任何判读。"""
    if pg["sig"] != meta["sig"] or pg["g"] != g or pg["k"] != INDEX[g]["k"]:
        raise ValueError(f"G{g} 对照已变化，请完成重建后再导出")
    docs = {k: document(k) for k in group(pg["k"]) if k != END}
    for key, doc in docs.items():
        if any(doc[k] != v for k, v in meta["key"]["vols"][key].items()):
            raise ValueError(f"{key} 对照索引与缓存不符")
    items = [q for q in pg["issues"] if q["id"] in expected]
    pg["docs"] = docs
    pg["issues"] = items
    triage.annotate(pg, {key: doc["text"] for key, doc in docs.items()})
    visual_panel.attach(pg)
    out = dict(INDEX[g], w=pg["w"], h=pg["h"], sig=pg["sig"],
               visualSig=visual_panel.signature(g), issues=items,
               counts=[len(items), 0, 0, 0], docs={}, parts=[], links=[],
               summaries=[], reviews={}, memo="" if items else "本页没有本轮核图条目。")
    for key, doc in docs.items():
        public, spans = fragments(doc, items)
        out["docs"][key] = public
        out["parts"].extend(spans)
    out["links"] = [link for link in pg["links"] if any(
        key == link[0] and a <= link[1] < b for key, a, b in out["parts"])]
    for q in items:
        ident = q["id"]
        v = q.get("visual")
        if not v:
            raise ValueError(f"{ident} 稿文变化或缺少核图建议")
        row = expected.pop(ident)
        doc = out["docs"][q["k"]]
        text = " " * doc["offset"] + doc["text"]
        target = v["target"] if v["action"] == "change" else q["second"]["target"]
        if (row[0] != g or row[8] != q["k"] or row[2] != v["action"]
                or text[q["a"]:q["b"]] != row[3] or row[4] != target
                or row[9:] != [v["reading"], v["why"], v["level"]]
                or text[max(0, q["a"] - 12):q["a"]] != q["before"]
                or text[q["b"]:q["b"] + 12] != q["after"]):
            raise ValueError(f"{ident} 打包后的字位或建议与清单不符")
    return out


def snapshot():
    visual = visual_panel.overview()
    expected = {row[1]: row for row in visual["rows"]}
    if (len(expected) != len(visual["rows"]) or len(expected) != 4524
            or set(expected) != set(visual_panel.BY_ID)
            or visual["progress"]["status"] != "已完成"):
        raise ValueError("本轮核图记录不齐或稿文已变化，请先检查当前清单。")
    catalog = dict(portable=True, vols=[], pages=[], available=[])
    pages = {}
    for key, numbers in VOLS.items():
        title = "全书封底" if key == END else document(key)["t"]
        catalog["vols"].append([key, title, numbers[0], len(numbers)])
        meta = read(build.pathmeta(key))
        for g in numbers:
            page = make_page(g, read(build.pathpage(g)), meta, expected)
            pages[str(g)] = page
            catalog["pages"].append([g, page["type"], *page["counts"]])
            if page["issues"]:
                catalog["available"].append(g)
    if (expected or list(map(int, pages)) != list(range(1, 5151))
            or len(catalog["available"]) != 2573):
        raise ValueError("缺页或有核图记录未装入资料包")
    return dict(schema=1, catalog=catalog, visual=visual, pages=pages)


def export():
    data = snapshot()
    DEST.parent.mkdir(parents=True, exist_ok=True)
    tmp = DEST.with_name(DEST.name + f".{os.getpid()}.tmp")
    try:
        with tmp.open("xb") as raw, gzip.GzipFile(
                filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=6) as stream:
            stream.write(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf8"))
        if tmp.stat().st_size > 30_000_000:
            raise ValueError("文件超过预定上限")
        with gzip.open(tmp, "rt", encoding="utf8") as stream:
            if json.load(stream) != data:
                raise ValueError("导出复读失败")
        tmp.replace(DEST)
    finally:
        tmp.unlink(missing_ok=True)
    print(DEST, DEST.stat().st_size, "bytes")
    print(len(data["catalog"]["available"]), "页", Counter(r[2] for r in data["visual"]["rows"]))


if __name__ == "__main__":
    export()
