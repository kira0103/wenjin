"""在同一只读事务中比对工作台当前正文与对应版本快照，按版本保存。"""
from contextlib import closing
import hashlib
import json
import sqlite3
from pathlib import Path

root = Path(__file__).resolve().parent
workspace = "5f802b4c0d5a4dea84d1f21e5fd9a251"
uid = "4b850137c0efe2e844d244f2"
path = root.parent / ".local/portal-data-current/workspaces" / workspace / "library.sqlite"


def export_current():
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        title, current, latest = db.execute(
            "SELECT title,revision,content FROM research_units WHERE id=?", (uid,)
        ).fetchone()
        snapshot = db.execute("SELECT created_at,content FROM unit_versions WHERE unit_id=? AND revision=?",
                              (uid,current)).fetchone()
    if title != "续集第三十三卷" or not snapshot or not latest or snapshot[1] != latest:
        raise ValueError("工作台正文与历史版本未能相互验证")
    data = latest.encode("utf-8")
    record = dict(database=str(path), container_path=f"/data/workspaces/{workspace}/library.sqlite",
                  unit_id=uid, title=title, revision=current, created_at=snapshot[0],
                  table="research_units.content", verified_against="unit_versions.content",
                  sha256=hashlib.sha256(data).hexdigest())
    out = root / "结果"
    out.mkdir(exist_ok=True)
    dest = out / f"第{current}版点校稿.txt"
    # Windows 检出时可能统一换行。正文相同则恢复数据库原始换行，保证哈希一致。
    if dest.exists() and dest.read_bytes().replace(b"\r\n", b"\n") != data.replace(b"\r\n", b"\n"):
        raise ValueError("同版文件内容与工作台不一致，已保留原文件")
    dest.write_bytes(data)
    (out / f"第{current}版对照来源.json").write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    return latest,record


if __name__ == "__main__":
    print(export_current()[1])
