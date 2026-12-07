"""只读提取用户指定的第 15 版，并与当前修订号相同时的正文核对。"""
import hashlib
import json
import sqlite3
from pathlib import Path

root = Path(__file__).resolve().parent
workspace = "5f802b4c0d5a4dea84d1f21e5fd9a251"
uid = "4b850137c0efe2e844d244f2"
path = root.parent / ".local/portal-data-current/workspaces" / workspace / "library.sqlite"
db = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
db.execute("BEGIN")
title, current, latest = db.execute(
    "SELECT title,revision,content FROM research_units WHERE id=?", (uid,)
).fetchone()
when, body = db.execute("SELECT created_at,content FROM unit_versions WHERE unit_id=? AND revision=15",
                        (uid,)).fetchone()
db.close()
assert title == "续集第三十三卷"
if current == 15 and latest != body:
    raise ValueError("当前正文与第 15 版历史快照不一致")
data = body.encode("utf-8")
record = dict(database=str(path), container_path=f"/data/workspaces/{workspace}/library.sqlite",
              unit_id=uid, title=title, revision=15, created_at=when, current_revision=current,
              equals_current=(body == latest), table="unit_versions.content",
              sha256=hashlib.sha256(data).hexdigest())
out = root / "结果"
out.mkdir(exist_ok=True)
(out / "第15版点校稿.txt").write_bytes(data)
(out / "对照来源.json").write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
