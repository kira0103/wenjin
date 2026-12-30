"""在逐页校对页面之间转移判读。只追加本机尚无记录的判读，不写工作台。"""
from collections import Counter
from contextlib import closing
from datetime import datetime
from hashlib import sha256
from pathlib import Path
import json
import sqlite3


_KEYS = ("id", "g", "k", "uid", "title", "rev", "hash", "start", "end",
         "original", "before", "after", "reading", "suggestion")
_DETAILS = ("page", "pdf", "pdfPage", "line", "kind", "firstSuggestion", "secondAction")
_DECISIONS = ("同意建议", "另改", "保留原稿", "暂存疑", "")


def _matches(row, base):
    if any(k not in row or k not in base for k in _KEYS):
        return False
    for key in _KEYS + _DETAILS:
        if type(row.get(key)) is not type(base.get(key)) or row.get(key) != base.get(key):
            return False
    a, b = row.get("visual"), base.get("visual")
    if a is None or b is None:
        return a is b
    return (isinstance(a, dict) and isinstance(b, dict)
            and all(a.get(k) == b.get(k) for k in ("action", "reading", "target")))


def _validate(row, lookup):
    decision, note, at = row.get("decision"), row.get("note"), row.get("at")
    if decision not in _DECISIONS or not isinstance(note, str) or len(note) > 2000:
        raise ValueError("判读无效或备注超过 2000 字")
    if not decision and not note.strip():
        raise ValueError("撤销记录不跨电脑执行")
    if decision == "另改" and not note.strip():
        raise ValueError("另改缺少拟录文字")
    if not isinstance(at, str) or not 16 <= len(at) <= 64:
        raise ValueError("缺少有效判读时间")
    try:
        datetime.fromisoformat(at)
        (at + note).encode("utf8")
    except ValueError:
        raise ValueError("判读时间或备注编码无效") from None
    base = lookup(row["g"], row["id"])
    if not base:
        raise ValueError("本机找不到对应的原页或差异")
    if not _matches(row, base):
        raise ValueError("卷、版本、定位、稿文或核图建议已变化，请重新核对")
    if decision == "同意建议":
        visual = base.get("visual")
        if (not base.get("suggestion") or base.get("secondAction") not in (None, "建议改")
                or (visual is not None and visual.get("action") != "change")):
            raise ValueError("当前没有可直接同意的修改")
    # 只从导入文件取人工判读及时间。定位、原字、拟字和依据均由本机提供。
    return dict(base, decision=decision, note=note, at=at)


def _existing(db, keys):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='log'").fetchone():
        return {}
    records = {}
    for n, key, data in db.execute("SELECT n,id,data FROM log WHERE n IN "
                                   "(SELECT MAX(n) FROM log GROUP BY id)"):
        if key in keys:
            row = json.loads(data)
            if not isinstance(row, dict) or row.get("id") != key:
                raise ValueError("本机判读编号与内容不一致，请检查判读库")
            records[key] = (n, row)
    return records


def import_reviews(path, payload, lookup, *, confirm=False, token=None):
    """预览或确认导入 /export 列表。lookup(全书页, 判读键) 返回本机判读基准或 None。"""
    if not isinstance(payload, list):
        raise ValueError("请选择逐页校对页面导出的判读 JSON 列表")
    if type(confirm) is not bool or (confirm and not isinstance(token, str)):
        raise ValueError("请先预览本次导入")
    path = Path(path).resolve()
    keys = Counter(r["id"] for r in payload if isinstance(r, dict)
                   and isinstance(r.get("id"), str))
    skipped, checked = [], []
    for i, value in enumerate(payload, 1):
        row = value if isinstance(value, dict) else {}
        key, g = row.get("id"), row.get("g")
        ref = dict(row=i, id=key if isinstance(key, str) and len(key) <= 256 else "",
                   g=g if type(g) is int and g > 0 else None)
        try:
            if not ref["id"] or not ref["g"]:
                raise ValueError("无效的判读编号或页号")
            if keys[key] > 1:
                raise ValueError("文件内同一编号有多条记录，请只保留最终判读")
            checked.append((ref, _validate(row, lookup)))
        except ValueError as error:
            skipped.append(dict(ref, reason=str(error)))

    # 第一次预览无需创建目录或数据库。确认时串行核对本机最新判读并追加新记录。
    if confirm:
        path.parent.mkdir(parents=True, exist_ok=True)
    source = path.as_uri() + ("?mode=rwc" if confirm else "?mode=ro")
    if not confirm and not path.exists():
        source = ":memory:"
    with closing(sqlite3.connect(source, uri=True, timeout=10)) as db, db:
        db.execute("BEGIN IMMEDIATE" if confirm else "BEGIN")
        local = _existing(db, keys)
        ready = []
        duplicate = 0
        for ref, row in checked:
            key = ref["id"]
            if key not in local:
                ready.append(row)
                continue
            previous = local[key][1]
            if (_matches(previous, row) and previous.get("decision") == row["decision"]
                    and previous.get("note") == row["note"]):
                duplicate += 1
            else:
                reason = ("本机已撤销，保留撤销状态" if not previous.get("decision") and not previous.get("note")
                          else "本机已有不同判读或备注，未覆盖")
                skipped.append(dict(ref, reason=reason))
        skipped.sort(key=lambda x: x["row"])
        plan = json.dumps([str(path), payload, local, ready, skipped], sort_keys=True,
                          ensure_ascii=True, separators=(",", ":"), allow_nan=False)
        signature = sha256(plan.encode("ascii")).hexdigest()
        if confirm:
            if signature != token:
                raise ValueError("导入文件、本机判读或稿文已变化，请重新预览")
            if ready:
                db.execute("CREATE TABLE IF NOT EXISTS log("
                           "n INTEGER PRIMARY KEY, id TEXT NOT NULL, data TEXT NOT NULL)")
                db.executemany("INSERT INTO log(id,data) VALUES(?,?)",
                               ((r["id"], json.dumps(r, ensure_ascii=False)) for r in ready))
    return dict(total=len(payload), ready=len(ready), duplicate=duplicate, skipped=skipped,
                imported=len(ready) if confirm else 0, token=signature)
