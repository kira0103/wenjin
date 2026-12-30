"""从已有核验材料中取出仍能在当前稿、当前书影唯一定位的局部证据。

不修改工作台或旧判读。a、b 是未清洗 Python 字符串中的半开区间。
at 是卷号、分卷 PDF 页、右起栏、小行、栏内高度百分比。
"""
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import re
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
XJ33 = ROOT / "结果/卷三十三复验/人工核验"


def _read(path):
    return json.loads(path.read_bytes()) if path.is_file() else {}


@lru_cache(maxsize=1)
def _sources():
    volumes = defaultdict(list)
    for filename in ("防字核验/全书底表.json", "PUA核验/底表.json"):
        data = _read(ROOT / filename)
        rows = defaultdict(list)
        for r in data.get("rows", []):
            rows[r["tab"]].append(r)
        for title, meta in data.get("src", {}).items():
            volumes[Path(meta["file"]).stem].append((meta, rows[title]))
    return volumes


@lru_cache(maxsize=1)
def _inspected():
    # 抽看.py 只定义静态样例，不运行排查任务或连接数据库。
    src = ROOT / "对齐排查/抽看.py"
    if not src.is_file():
        return {}
    spec = spec_from_file_location("inspected_cases", src)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return {r["id"]: r for r in module.cases()}


def _unique(text, phrase):
    start = text.find(phrase)
    if start >= 0 and text.find(phrase, start + 1) < 0:
        return start
    return None


def _inspected_edits(k, raw):
    # 文字锚点、原字、拟字、取第几幅定位。跨行的「十」在左行，重查「沙」两处。
    edits = [
        ("xianhu", "門闗，□防草竊", "□防", "閑護", 0),
        ("xing", "御史大夫，□蹇諤", "□", "性", 0),
        ("shao", "辭□而受多", "□", "少", 0),
        ("ji", "李勣孫、大理", "、", "及", 0),
        ("shi", "太尉二，大將軍", "，", "十", 1),
        ("bars", "不類□蝌", "□", "隸", 0),
        ("sha", "沙\ue5f0 《春秋》", "\ue5f0", "𧌒", 0),
        ("sha", "莊公十八年有\ue5f0", "\ue5f0", "𧌒", 1),
    ]
    for key, phrase, old, new, pic in edits:
        item = _inspected().get(key)
        if not item or item["k"] != k:
            continue
        start = _unique(raw, phrase)
        if start is None:
            continue
        a = start + phrase.index(old)
        at = item["pics"][pic][1]
        if at[0] != k:
            continue
        insert = key in {"ji", "shi"}
        kind = "漏字" if insert else "私用区字" if key == "sha" else "缺字"
        action = f"补「{new}」，复核句读" if insert else f"改为「{new}」"
        yield dict(a=a, b=a if insert else a + len(old), o=new, rec=action,
                   why=item["why"], confidence="中" if key == "sha" else "高",
                   kind=kind, at=list(at))


def _table_location(k, meta, row):
    if row.get("alternate") or not (1 <= row["page"] <= meta["pages"]):
        return None
    if not (1 <= row["col"] <= 14 and 0 <= row["y"] <= 100):
        return None
    if row["quality"] not in ("字位较稳", "题头核图", "原三卷定位", "约在此处"):
        return None
    if row.get("audit") in ("未可靠对齐", "空栏待定位", "异卷参校"):
        return None
    if row["quality"] == "约在此处":
        # 只接受整栏二读能以两侧邻字复定位的近似框。
        anchors = row.get("anchors")
        if not anchors or min(anchors[:2]) < 3 or sum(anchors[:2]) < 12:
            return None
    return [k, row["page"], row["col"], row["side"], row["y"]]


def _table_edits(k, raw, meta, rows, digest, starts):
    same = meta["hash"] == digest
    for r in rows:
        if r["state"] == "保留":
            continue
        at = _table_location(k, meta, r)
        if not at:
            continue
        old = r.get("original", "防")
        if same:
            a = starts[r["line"] - 1] + r["pos"] - 1
        else:
            # 改稿后不能再按旧行号定位。核实原字及两旁唯一的带标点上下文。
            before, mark, after = r["ctx"].partition("【" + r.get("pua", "防") + "】")
            if not mark or len(before + after) < 8:
                continue
            offset = _unique(raw, before + old + after)
            if offset is None:
                continue
            a = offset + len(before)
        if raw[a:a + 1] != old:
            continue
        kind = "私用区字" if "pua" in r else "防字"
        audit, proposed = r["audit"], r["c"]
        confirmed = audit in {"看图复核", "查图与引书", "组字逐处核读"}
        matches = audit in {"影印相合", "两次影印相合", "整栏与四库相合",
                            "整栏与词义相合", "题头与实字"}
        bars = audit in {"竖划与题头相合", "题头回指"} or (
            audit == "看图复核" and "竖划承题头" in r["why"])
        supported = confirmed or matches or bars
        if r["state"] == "建议改" and proposed and supported:
            confidence = "中"
            if bars:
                observed, rec = "丨", f"据题头还原为「{proposed}」"
            else:
                # 影印读数与拟采用的异体分列，避免把字表返回的字当成实见字。
                if matches:
                    if audit == "影印相合" and "整栏复读" not in r["why"]:
                        observed = r["ocr"]
                    else:
                        observed = r.get("vl") or r["ocr"]
                else:
                    note = re.search(r"(?:影印作(.)，|，(.)按" + re.escape(proposed) + "录)", r["why"])
                    observed = (note[1] or note[2]) if note else proposed
                rec = f"改为「{proposed}」"
                if r["quality"] == "字位较稳" and proposed == r.get("vl") == r.get("ocr"):
                    confidence = "高"
        else:
            # 字表、参校本、组字猜测与实际影印读法分开，不能将其充作影印字。
            observed, rec, confidence = "", "待核原图", "低"
        why = r["why"] if supported else f"{audit}。影印字形尚待核实，暂保留原稿。"
        if "pua" in r:
            why = f"原字 {r['pua']}。" + why
        if r["quality"] == "约在此处":
            why = "据相邻字估位。" + why
        yield dict(a=a, b=a + 1, o=observed, rec=rec, why=why,
                   confidence=confidence, kind=kind, at=at)


def _case_span(text, offsets, ref, case, allow_insert=False):
    # 旧直比清单按去标点结果编号。仅接受当前稿中的唯一原字及双侧上下文。
    i, j = case["start"], case["end"]
    if j - i != 1 and not (allow_insert and i == j):
        return None
    if ref[i:j] != case["old"]:
        return None
    # A058 邻近另一处已经改正的異體。两侧各七个字仍可唯一定位。
    for radius in (9, 7):
        left, right = max(0, i - radius), j + radius
        p = _unique(text, ref[left:right])
        if p is not None:
            return offsets[p + i - left]
    return None


def _indexed_text(raw):
    offsets = [i for i, c in enumerate(raw)
               if not c.isspace() and not unicodedata.category(c).startswith("P")]
    return "".join(raw[i] for i in offsets), offsets + [len(raw)]


@lru_cache(maxsize=1)
def _manual():
    base = _read(XJ33 / "直比清单.json")
    notes = _read(XJ33 / "第107版标注分析/续集第三十三卷_第107版_直比判读.json")
    if not notes.get("pack") or any(base.get(field) != notes.get(field)
                                    for field in ("pack", "unit", "revision")):
        return {}, {}
    return base, notes


def decisions(k, raw, uid, *, insertions=False):
    """现稿中仍然适用的人工保留字位。原稿为空的判读单列，位置取下个正文字符。"""
    if k != "xj-033":
        return {}
    base, notes = _manual()
    if not base or uid != base["unit"]:
        return {}
    text, offsets = _indexed_text(raw)
    found = defaultdict(list)
    for case in base["cases"]:
        key = case["id"]
        if (case["old"] == "") != insertions or notes["decisions"].get(key, {}).get("mode") != "keep":
            continue
        a = _case_span(text, offsets, base["reference"], case, allow_insert=insertions)
        if a is not None:
            found[a].append(key)
    return {a: "/".join(keys) for a, keys in found.items()}


def _prefix(a, b):
    return next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))


def _ctc_location(k, ctc, case, reference):
    """旧清单仅标页栏。用同栏分行识别的时间步定位，排除邻字不符或多解。"""
    p, col, i = case["page"], case["column"], case["start"]
    n = 2 * ((p - 1) * 14 + col - 1)
    left, right = reference[max(0, i - 9):i][::-1], reference[i + 1:i + 10]
    matches = []
    for side, (s, positions, width, _) in zip("rl", ctc[n:n + 2]):
        for j, (ch, t) in enumerate(zip(s, positions)):
            l = _prefix(s[:j][::-1], left)
            r = _prefix(s[j + 1:], right)
            hit = ch in (case["old"], case["options"][0])
            if k != "xj-033" and ch != case["options"][0]:
                continue
            if (hit and l + r >= 3) or min(l, r) >= 2:
                score = l + r + 2 * hit + min(l, r)
                matches.append((score, side, round(100 * (t + .5) / width, 1)))
    matches.sort(reverse=True)
    if not matches or (len(matches) > 1 and matches[0][0] - matches[1][0] < 2):
        return None
    return [k, p, col, matches[0][1], matches[0][2]]


def _old_cases(k, raw, uid):
    manual = k == "xj-033"
    if manual:
        folder = XJ33
        base, notes = _manual()
        damage = _read(folder / "疑似污损.json")
        boxes = {c["id"]: c for c in damage.get("cases", []) if damage["pack"] == notes.get("pack")}
    elif k in {"bj-023", "bj-068", "hj-060"}:
        folder = ROOT / "结果/跨卷复测" / k / "通用P0"
        base = _read(folder / "直比清单.json")
        notes = _read(ROOT / "P0影印初判.json").get(k, {})
    else:
        return
    if base.get("unit") != uid or not notes.get("pack") or base.get("pack") != notes["pack"]:
        return
    ctc = _read(ROOT / "运行缓存/全书防" / (k + ".ctc")) or []
    text, offsets = _indexed_text(raw)
    for case in base["cases"]:
        key = case["id"]
        if manual:
            if notes["decisions"].get(key, {}).get("mode") != "keep":
                continue
        else:
            note = notes["sample"].get(key, "")
            if not note.startswith("A ") or case["old"] == "防" or len(case["options"][0]) != 1:
                continue
        a = _case_span(text, offsets, base["reference"], case)
        if a is None or raw[a] != case["old"]:
            continue
        if manual and key in boxes:
            box = boxes[key]
            x, y, r, b = box["box"]
            side = "r" if x + r > box["width"] else "l"
            at = [k, case["page"], case["column"], side, round(50 * (y + b) / box["height"], 1)]
        else:
            at = _ctc_location(k, ctc, case, base["reference"])
        if not at:
            continue
        if manual:
            suspect = notes.get("damage", {}).get(key) == "suspect"
            reason = "原图疑有污损。" if suspect else ""
            reason += f"第107版 {key} 已人工判定保留点校稿，本处原字及上下文仍相符。"
            yield dict(a=a, b=a + 1, o=case["old"], rec="保留原稿", kind="已判保留",
                       why=reason, confidence="中" if suspect else "高", at=at)
        else:
            proposed = case["options"][0]
            yield dict(a=a, b=a + 1, o=proposed, rec=f"核对是否改为「{proposed}」",
                       kind="异文", why="影印抽读与分行识别相合。" + note[2:],
                       confidence="中", at=at)


def curated(k, raw, uid):
    """按卷提取当前仍适用的依据。近似、无从定位和跨卷的材料不充作精确判读。"""
    sources = [(meta, rows) for meta, rows in _sources().get(k, ()) if meta["unit"] == uid]
    if not sources:
        return []
    digest = sha256(raw.encode("utf-8")).hexdigest()
    starts = [0] + [i + 1 for i, c in enumerate(raw) if c == "\n"]
    found, seen = [], set()

    def merge(records):
        for r in records:
            span = range(r["a"], max(r["a"] + 1, r["b"]))
            if seen.isdisjoint(span):
                found.append(r)
                seen.update(span)

    merge(_inspected_edits(k, raw))
    merge(_old_cases(k, raw, uid))
    for meta, rows in sources:
        merge(_table_edits(k, raw, meta, rows, digest, starts))
    return sorted(found, key=lambda r: r["a"])
