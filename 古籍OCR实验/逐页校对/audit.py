"""只读核查 build.py 的已发布结果，不生成页面或改写判读。

直接运行检查全量，生成中加 --partial，只检查索引已提交的卷组。
--verify-bytes 另逐页比较缓存 JPEG 和原始 PDF 的图像流。
"""
import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
import datetime
import json
import re
import unicodedata

import pymupdf
from PIL import Image
try:
    from orjson import loads
except ImportError:
    from json import loads

from source import BASE, CACHE, END, INDEX, INTRO, PAGES, ROOT, VOLS, group, image, revision, units, write
from evidence import curated


def load(path):
    return loads(path.read_bytes())


# 仅这四处有已核查的异卷稿文。装订次序与文字次序不同。
CROSS = {3011: {"xj-020", "xj-021"}, 3012: {"xj-020", "xj-021"},
         3882: {"bj-045", "bj-046"}, 3883: {"bj-045"}}
MARKS = re.compile(r"[□■○〇×�丨亅|〃々〻〆=＝?？<>…\uE000-\uF8FF]")


def kept_cases(text):
    """独立检查旧人工判为保留的全部字位，包含 OCR 多识的空位和未能投框者。"""
    root = ROOT / "结果/卷三十三复验/人工核验"
    old = load(root / "直比清单.json")
    review = load(root / "第107版标注分析/续集第三十三卷_第107版_直比判读.json")
    if (old["pack"], old["unit"]) != (review["pack"], review["unit"]):
        raise ValueError("人工判读和旧直比清单不配套")
    pos = [i for i, c in enumerate(text) if not c.isspace() and not unicodedata.category(c).startswith("P")]
    current = "".join(text[i] for i in pos)
    pos.append(len(text))
    mapping = defaultdict(list)
    for case in old["cases"]:
        if review["decisions"].get(case["id"], {}).get("mode") != "keep":
            continue
        a, b = case["start"], case["end"]
        j = max(0, a - 7)
        context = old["reference"][j:b + 7]
        p = current.find(context)
        if p >= 0 and current.find(context, p + 1) < 0:
            mapping[p + a - j].append(case)
    return pos, mapping


class Audit:
    def __init__(self, partial=False, verify=False):
        self.partial, self.verify = partial, verify
        self.count = defaultdict(Counter)
        self.errors, self.review = Counter(), Counter()
        self.examples = defaultdict(list)
        self.detail = {}
        self.spans = defaultdict(list)
        self.expected = {}
        self.special = set()
        self.ids = set()
        self.image_sizes = {}
        self.texts = {}
        self.kept = {}
        self.kept_pos = []
        self.longest = []
        self.by_volume = defaultdict(Counter)

    def record(self, name, sample, warn=False):
        (self.review if warn else self.errors)[name] += 1
        if len(self.examples[name]) < 10:
            self.examples[name].append(sample)

    def images(self):
        """按原八个大 PDF 的物理顺序逐页核实。缓存原图即使同宽高也另核文件长度。"""
        g = 0
        for f in range(1, 9):
            src, = BASE.glob(f"*宋刻本{f:02}.pdf")
            with pymupdf.open(src) as pdf:
                self.count["原始PDF页数"][f] = len(pdf)
                for fp, page in enumerate(pdf, 1):
                    g += 1
                    if g not in INDEX or (INDEX[g]["f"], INDEX[g]["fp"]) != (f, fp):
                        self.record("原本页序不符", [g, f, fp])
                        continue
                    try:
                        obj = max(page.get_images(), key=lambda r: r[2] * r[3])
                        xref, shape = obj[0], tuple(obj[2:4])
                        path = image(g)
                        with Image.open(path) as im:
                            size = im.size
                        self.image_sizes[g] = size
                        if shape != size:
                            self.record("原图宽高不符", [g, shape, size])
                        typ, value = pdf.xref_get_key(xref, "Length")
                        n = path.stat().st_size
                        self.count["影印"]["JPEG字节"] += n
                        if obj[8] == "DCTDecode" and typ == "int" and n != int(value):
                            self.record("原图字节长度不符", [g, n, value])
                        if self.verify:
                            expected = (pdf.xref_stream_raw(xref) if obj[8] == "DCTDecode"
                                        else pdf.extract_image(xref)["image"])
                            if path.read_bytes() != expected:
                                self.record("原图内容不符", g)
                            else:
                                self.count["影印"]["逐字节一致"] += 1
                    except (OSError, ValueError, RuntimeError) as error:
                        self.record("缺图或原图不可读", [g, str(error)])
        self.count["影印"]["可读原图"] = len(self.image_sizes)
        if g != len(INDEX):
            self.record("原本总页数不符", [g, len(INDEX)])

    def collect(self):
        latest = units()
        groups = {group(k)[0]: group(k) for k in VOLS}
        for key, books in groups.items():
            path = PAGES / "索引" / (key + ".json")
            if not path.exists():
                self.record("缺卷组索引", key, self.partial)
                continue
            data = load(path)
            self.count["构建版本"][data["key"]["version"]] += 1
            expected = sorted(g for k in books for g in VOLS[k])
            if expected != [r[0] for r in data["pages"]]:
                self.record("索引页数或次序不符", key)
            for row in data["pages"]:
                self.expected[row[0]] = (row, data["sig"])
            for k in books:
                if k == END:
                    continue
                src = PAGES / "稿" / (k + ".json")
                if not src.exists():
                    self.record("缺稿快照", k)
                    continue
                d = load(src)
                raw = self.texts[k] = d["text"]
                rev = revision(latest[k])
                if rev != data["key"]["vols"].get(k) or latest[k][4] != raw or any(
                        d.get(field) != value for field, value in rev.items()):
                    self.record("稿文与工作台不同步", [k, d["rev"], rev["rev"]])
                if k == "xj-033":
                    self.kept_pos, self.kept = kept_cases(raw)
                    self.count["人工保留"]["上下文仍匹配"] = sum(map(len, self.kept.values()))
                for r in curated(k, raw, d["uid"]):
                    where = tuple(r["at"][:2])
                    self.special.add((where, k, r["a"], r["b"], r["kind"]))
        self.count["覆盖"].update({"应有页": len(INDEX), "已索引页": len(self.expected),
                                   "稿件": len(self.texts), "专项候选": len(self.special)})

    def manual(self, g, item, a, b):
        if item["kind"] == "已判保留":
            self.count["人工保留"]["已标记"] += 1
            if item["tier"] != "ignore":
                self.record("已判保留被列入复核", [g, a, item["id"]])
            return
        if item["tier"] == "ignore":
            return
        i, j = bisect_left(self.kept_pos, a), bisect_left(self.kept_pos, b)
        for n in range(i, max(i + 1, j)):
            for old in self.kept.get(n, []):
                if bool(old["old"]) != (a != b):
                    continue
                same = (j == i + 1 and item["o"] == old["options"][0]) or (
                    not old["old"] and old["options"][0] in item["o"])
                name = "人工保留重复报同一错" if same else "人工保留处另有异读"
                self.record(name, [g, a, old["id"], old["old"], old["options"][0],
                                   item["o"][:24], item["tier"], item["id"]],
                            warn=item["tier"] != "main" or not same)

    def page(self, g):
        pg = load(PAGES / "页" / f"{g}.json")
        info = INDEX[g]
        k, p, w, h = pg["k"], pg["p"], pg["w"], pg["h"]
        self.count["覆盖"]["已核页"] += 1
        self.count["页类"][pg["type"]] += 1
        if any(pg[field] != val for field, val in info.items()
               if field != "type" or info["k"] not in (INTRO, END)):
            self.record("页元数据错位", [g, k, p])
        if self.image_sizes.get(g) != (w, h):
            self.record("框坐标基准与原图尺寸不同", [g, w, h])
        row, sig = self.expected[g]
        if sig != pg["sig"]:
            self.record("页面版本与索引不符", g)
        parts, links, issues = pg["parts"], pg["links"], pg["issues"]
        c = self.count
        c["覆盖"]["文字链接"] += len(links)
        c["覆盖"]["差异条目"] += len(issues)
        body = pg["type"] == "正文"
        holes = any(item["kind"] == "缺稿" for item in issues)
        auto_gap = (not links and all(a == b for _, a, b in parts)
                    and any(item["kind"] == "稿缺长段" for item in issues))
        if body:
            if auto_gap:
                self.detail.setdefault("整页仅识读长段", []).append(g)
                c["无文字链接页"]["自动判稿缺长段"] += 1
            elif holes and not links:
                c["无文字链接页"]["确认缺稿"] += 1
            elif not parts or not links:
                c["无文字链接页"]["页有稿文需复看"] += 1
                self.record("正文缺稿段或无链接", [g, k, p, parts, pg["memo"][:40]], True)
            if [t[0] for t in pg.get("columns", [])] != list(range(1, 15)):
                self.record("正文分栏不全", g)
            c["识读"]["正文栏"] += len(pg.get("columns", []))
            c["识读"]["整栏复读"] += pg.get("nvl", 0)
        elif (k not in (INTRO, END) or not 3 <= g <= 12) and (parts or links or issues):
            self.record("空白图版或附页混入正文", [g, pg["type"]])
        if pg["type"] == "深衣图式":
            self.detail.setdefault("插图位置", []).append([g, k, p])
        if holes:
            self.detail.setdefault("整页缺稿", []).append(g)
        for q, a, b in parts + ([pg["unpaired"]] if pg.get("unpaired") else []):
            if q not in CROSS.get(g, {k}) or q not in self.texts:
                self.record("稿段错卷", [g, k, q])
                continue
            if not 0 <= a <= b <= len(self.texts[q]):
                self.record("稿段越界", [g, q, a, b])
            if a < b:
                self.spans[q].append((a, b, g))
            if q != k:
                self.detail.setdefault("错简对应", []).append([g, k, q, a, b])
        if pg.get("unpaired"):
            self.detail.setdefault("稿文无对应页", []).append([g, *pg["unpaired"]])
        if g in CROSS and {r[0] for r in parts} != CROSS[g]:
            self.record("已知错简稿段不全", [g, parts])

        def inside(q, a, b):
            return any(t == q and i <= a <= b <= j for t, i, j in parts)

        def valid(x, y, dx, dy):
            return 0 <= x < x + dx <= w and 0 <= y < y + dy <= h

        for q, a, b, x, y, dx, dy, loc in links:
            if not inside(q, a, b) or a == b:
                self.record("链接未落在稿段", [g, q, a, b, parts])
            if not valid(x, y, dx, dy) or loc not in (0, 1, 2):
                self.record("链接框越界", [g, q, a, x, y, dx, dy, loc])
            c["链接定位"][loc] += 1
        tiers = Counter()
        for item in issues:
            q, a, b = item["k"], item["a"], item["b"]
            kind, level, tier = item["kind"], item["confidence"], item["tier"]
            box, o, ident = item["boxes"], item["o"], item["id"]
            high = tier == "main" and level == "高"
            tiers[tier] += 1
            tiers["high"] += high
            c["差异类别"][kind] += 1
            c["处理分组"][tier] += 1
            c["差异来源"][item.get("source", "未标来源")] += 1
            c["定位"][str(item["loc"]) if box else "无框"] += 1
            self.by_volume[q][tier] += 1
            if tier == "main":
                c["建议置信度"][level] += 1
                self.by_volume[q]["high"] += high
            sample = [g, q, a, b, kind, o[:28], ident]
            if item.get("source") == "专项复核":
                c["专项分类"][kind] += 1
                self.special.discard(((k, p), q, a, b, kind))
            if ident in self.ids:
                self.record("差异ID重复", sample)
            self.ids.add(ident)
            if not inside(q, a, b):
                self.record("差异未落在稿段", sample)
            raw = self.texts.get(q, "")
            if raw[max(0, a - 12):a] != item["before"] or raw[b:b + 12] != item["after"]:
                self.record("差异上下文不符", sample)
            if not box:
                c["无框原因"][kind] += 1
                self.detail.setdefault("无框位置", []).append([g, q, a, b, kind])
                if kind not in ("缺稿", "影印未对上") or item["loc"]:
                    self.record("意外缺框", sample)
            elif any(not valid(*rect) for rect in box):
                self.record("差异框越界", sample)
            if item["loc"] not in (0, 1, 2) or (high and not item["loc"] and kind != "缺稿"):
                self.record("高置信无定位或定位值异常", sample)
            if q == "xj-033":
                self.manual(g, item, a, b)
            if high and kind != "缺稿" and (MARKS.search(o) or MARKS.search(item["rec"])):
                self.record("高置信建议含占位或符号", [*sample, item["rec"][:54]], True)
            length = max(len(o), b - a)
            if length >= 48:
                c["48字以上长段"][kind] += 1
                self.longest.append((length, sample))
                if kind not in ("缺稿", "稿缺长段", "影印未对上", "疑似藏书印"):
                    self.record("长段仍按局部异读", [length, *sample], True)
        counts = [tiers[key] for key in ("main", "review", "ignore", "high")]
        if counts != pg["counts"] or [g, pg["type"], *counts] != row:
            self.record("索引计数不符", [g, row, counts])

    def run(self):
        self.images()
        self.collect()
        for g in sorted(self.expected):
            try:
                self.page(g)
            except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
                self.record("页文件异常", [g, repr(error)])
        for k, text in self.texts.items():
            cursor = 0
            for a, b, g in sorted(self.spans[k]):
                if a != cursor:
                    self.record("稿段有缺口" if a > cursor else "稿段重叠", [k, g, cursor, a])
                cursor = max(b, cursor)
            if cursor != len(text):
                self.record("稿尾未覆盖", [k, cursor, len(text)])
            self.count["覆盖"]["稿文字数含标点"] += len(text)
        self.detail["最长20段"] = sorted(self.longest, reverse=True)[:20]
        for entry in sorted(self.special):
            self.record("专项候选未进页", entry, True)
        return dict(时间=datetime.datetime.now().isoformat(timespec="seconds"),
                    范围="索引已发布子集" if self.partial else "全量",
                    逐字节核图=self.verify, 统计=self.count, 数据错误=self.errors,
                    需复看=self.review, 示例=self.examples, 明细=self.detail, 逐卷=self.by_volume)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--partial", action="store_true")
    parser.add_argument("--verify-bytes", action="store_true")
    opt = parser.parse_args()
    result = Audit(opt.partial, opt.verify_bytes).run()
    dest = CACHE / "质量检查.json"
    write(dest, result)
    print(dest)
    print(json.dumps({k: result[k] for k in ("统计", "数据错误", "需复看")}, ensure_ascii=False, indent=2))
    raise SystemExit(bool(result["数据错误"]))
