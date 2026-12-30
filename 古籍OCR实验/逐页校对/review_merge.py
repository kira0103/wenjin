"""人工判读 → 预览 → 确认指定条目 → 由工作台的保存函数在同一事务内逐卷创建新版本。

预览以已保存的 research_units 为准。若同号旧历史与现稿不同，保留差别，
备份现稿后再保存新版。用户输入只通过 JSON 数据传递，不作为命令或路径。
"""
from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path, PurePosixPath
import hashlib
import inspect
import json
import os
import re
import secrets
import sqlite3
import subprocess

from source import INDEX, OUT, ROOT, group, path, pua

PROJECT = "bc01811d8ac011766e5cc69d"
DATABASE = path
RECORD = OUT / "判读记录/历史.sqlite"
BACKUP = RECORD.parent / "合入回执"
APPROVE = ("同意建议", "另改")
HAN = re.compile(r"[〇\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0002fa1f\U00030000-\U00033479]")
STALE = "预览后判读、工作台正文或版本已有变化，请重新预览。"


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode("utf8")).hexdigest()


def _utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@lru_cache(maxsize=1)
def _identities():
    src = json.loads((ROOT / "防字核验/全书底表.json").read_bytes())["src"]
    return {v["unit"]: (Path(v["file"]).stem, v["title"]) for v in src.values()}


def _load(db, uid):
    # 以当前数据库实际数据为准，连同旧版本快照一起纳入并发校验。
    row = db.execute(
        "SELECT u.* FROM research_units u JOIN projects p ON p.id=u.project_id "
        "WHERE u.id=? AND u.project_id=? AND p.archived=0 AND p.deleted=0",
        (uid, PROJECT)).fetchone()
    if row is None:
        return None
    version = db.execute(
        "SELECT * FROM unit_versions WHERE unit_id=? ORDER BY revision DESC LIMIT 1", (uid,)
    ).fetchone()
    if not version or version["revision"] != row["revision"]:
        return None
    return {"current": dict(row), "snapshotHash": _digest(dict(version)),
            "snapshotDiffers": version["content"] != row["content"]}


@contextmanager
def _latest(lock=False):
    if not RECORD.is_file():
        yield []
        return
    mode = "rw" if lock else "ro"
    with closing(sqlite3.connect(RECORD.as_uri()+"?mode="+mode, uri=True, timeout=10)) as db:
        # 合入期间串行化同一条判读的撤销和改判，此库不做任何更新。
        db.execute("BEGIN IMMEDIATE" if lock else "BEGIN")
        logs = []
        for n, key, blob in db.execute(
            "SELECT n,id,data FROM log WHERE n IN (SELECT MAX(n) FROM log GROUP BY id) ORDER BY n"
        ):
            item = json.loads(blob)
            if not isinstance(item, dict) or item.get("id") != key:
                raise ValueError("判读记录编号与内容不一致，请检查判读库。")
            logs.append({**item, "event": n})
        yield logs


def _target(r):
    old = r["original"]
    if r["decision"] == "另改":
        note = r.get("note", "").strip()
        # 普通备注（如「同意」「待核」）绝不能被当成正文。
        if len(note) == 1 and note not in "疑删改留待好对否是":
            return note
        m = re.fullmatch(r"(?:改为|另改为?|改作|录作|拟录字?)(?:[：:]\s*)?「([^」]+)」", note)
        return m[1] if m else None
    if r.get("secondAction") not in (None, "建议改"):
        return None
    text = r.get("suggestion", "")
    visual = r.get("visual")
    m = re.fullmatch(r"(改为|补入|补|据题头还原为|删去)「([^」]+)」", text)
    if m and m[1] == "删去" and old and m[2] == old:
        proposed = ""
    elif m and m[1] in {"改为", "据题头还原为"} and old:
        proposed = m[2]
    elif m and m[1] in {"补", "补入"} and not old:
        proposed = m[2]
    elif len(text) == 1 and text == r.get("reading") and old:
        proposed = text
    else:
        return None
    if visual is not None and (visual.get("action") != "change" or visual.get("target") != proposed):
        return None
    return proposed


def _locate(r, row):
    a, b, old, left, right = (r[k] for k in ("start","end","original","before","after"))
    text = row["content"]
    if (type(a) is not int or type(b) is not int or type(r["rev"]) is not int or
            r["rev"] > row["revision"] or a < 0 or b-a != len(old) or
            len(left) != min(12,a) or len(right)>12 or not (left or right)):
        return None, "判读的版本或上下文不完整"
    if r.get("hash") and r["rev"] == row["revision"]:
        if hashlib.sha256(text.encode("utf8")).hexdigest() != r["hash"]:
            return None, "同一版本号下正文发生过变动，请重新判读"
    def matches(start):
        end = start+len(old)
        return (0 <= start <= end <= len(text) and text[start:end]==old and
                text[max(0,start-12):start]==left and text[end:end+12]==right)
    if matches(a) and r["rev"] == row["revision"]:
        return a, ""
    # 新版只允许完整原字和双侧上下文在现稿中唯一命中，不按相似字或行号猜测。
    needle = left+old+right
    i = text.find(needle)
    if i < 0 or not matches(i+len(left)):
        return None, "原字或上下文已变，可能已修改"
    if text.find(needle, i+1) >= 0:
        return None, "当前正文有多处相同上下文，无法唯一定位"
    return i+len(left), ""


def _check_edit(x, r, row):
    old, new = x["old"], x["target"]
    if new is None:
        return ("请用「另改」输入单个拟字，或按 改为「文字」 的格式填写"
                if r["decision"]=="另改" else "建议不含明确拟字，或判读与建议不符")
    if r.get("kind") in {"缺稿","稿缺长段","影印未对上","疑似藏书印"} or max(len(new), len(old))>6:
        return "整页或长段请在工作台逐段处理"
    if old == new:
        return "与稿字相同"
    if any(not (HAN.fullmatch(c) or pua(c) or c=="□") for c in old):
        return "原文含句读、空白或占位，须结合原稿处理"
    if any(not HAN.fullmatch(c) or c in "丨亅" for c in new):
        return "拟字含标点、未释字或占位，不能直接写入"
    if not old or not new:
        pos = x["start"]
        after = pos + len(old)
        text = row["content"]
        if (not pos or after >= len(text) or not HAN.fullmatch(text[pos-1]) or
                not HAN.fullmatch(text[after]) or any(pua(c) for c in old)):
            return "靠近句读、段界或私用码的增删，请在工作台核定"
    return ""


def _overlap(x,y):
    a, b = x["start"], y["start"]
    i, j = a+len(x["old"]), b+len(y["old"])
    if a==i or b==j:
        return a <= j and b <= i
    return a < j and b < i


def _applied_decisions():
    """按判读事件去重。即使后来撤回了工作台正文，旧的同意也不能再次生效。"""
    applied = set()
    for receipt in BACKUP.glob("*-已合入.json"):
        try:
            data = json.loads(receipt.read_bytes())
            keys = data["decisions"]
            if (not isinstance(keys,dict) or set(keys)!=set(data["ids"]) or
                    any(not isinstance(h,str) or len(h)!=64 for h in keys.values())):
                raise ValueError()
            applied.update(keys.values())
        except (OSError,ValueError,KeyError,TypeError):
            raise ValueError(f"无法核实合入回执 {receipt.name}，请先核对已写入的版本。") from None
    return applied


def _plan(logs):
    ready, skipped, documents = [], [], {}
    spans = defaultdict(list)
    counts = Counter(r.get("decision") or "未判或撤销" for r in logs)
    wanted = {r["uid"] for r in logs if r["decision"] in APPROVE}
    if wanted:
        applied = _applied_decisions()
        with closing(sqlite3.connect(DATABASE.as_uri()+"?mode=ro", uri=True, timeout=10)) as db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN")
            for uid in wanted:
                if uid in _identities():
                    documents[uid] = _load(db,uid)
    found = []
    for r in logs:
        if r["uid"] not in wanted or not r["decision"]:
            continue
        unit = documents.get(r["uid"])
        row = unit["current"] if unit else {}
        x = {k:r[k] for k in ("id","g","k","title","uid","rev","decision","before","after")}
        x.update(old=r["original"],target=None,reason="",currentRev=row.get("revision"),
                 snapshotDiffers=bool(unit and unit["snapshotDiffers"]),wasApproved=row.get("status")=="approved")
        if r["decision"] in APPROVE and _digest(r) in applied:
            x["reason"] = "本次判读已合入。如需再次修改，请重新判读"
        elif (not unit or row["title"]!=r["title"] or _identities()[x["uid"]]!=(x["k"],x["title"]) or
                x["g"] not in INDEX or x["k"] not in group(INDEX[x["g"]]["k"])):
            x["reason"] = "项目、卷名、原页或版本快照不符"
        else:
            x["start"],x["reason"] = _locate(r,row)
            if not x["reason"]:
                spans[x["uid"]].append(x)
        if r["decision"] in APPROVE:
            x["target"] = _target(r)
            if not x["reason"]:
                x["reason"] = _check_edit(x,r,row)
            if r.get("visual") and r["decision"]=="同意建议" and not x["reason"]:
                import visual_panel
                if r["id"] in visual_panel.BY_ID:
                    latest = visual_panel.result(r["id"])
                    if not latest or latest["action"]!="change" or latest["target"]!=x["target"]:
                        x["reason"]="核图建议已更新或缺失，请查看原页重新判读"
            found.append(x)
    for group_spans in spans.values():
        group_spans.sort(key=lambda z:z["start"])
        for i,x in enumerate(group_spans):
            for j in range(i+1,len(group_spans)):
                y = group_spans[j]
                if y["start"] > x["start"]+len(x["old"]):
                    break
                if _overlap(x,y):
                    x["reason"]=y["reason"]="判读范围重叠或另有保留、存疑记录，请重新核对"
    for x in found:
        if x["target"] is None:
            x["target"]=""
        (skipped if x["reason"] else ready).append(x)
    ready.sort(key=lambda x:(x["g"],x["start"]))
    fingerprints = {uid:_digest(d) for uid,d in documents.items()}
    token = _digest([logs,fingerprints,ready,skipped])
    return dict(token=token,ready=ready,skipped=skipped,total=len(logs),counts=dict(counts)),documents


def preview():
    """只读预览，既不写工作台也不追加判读。"""
    with _latest() as logs:
        return _plan(logs)[0]


def _remap(row, edits):
    # 同 src/workbench/unitFormats.ts，以 Unicode 码点为单位逐处调整格式和 PUA 溯源。
    text = row["content"]
    formats = json.loads(row["formats_json"] or "[]")
    marks = json.loads(row["pua_marks_json"] or "[]")
    edge = len(text)+1
    for a,old,target in sorted(edits, reverse=True):
        b = a+len(old)
        if not 0<=a<=b<=len(text) or b>edge or text[a:b]!=old or target==old:
            raise ValueError("所选字位或原稿内容不符，未合入。")
        edge = a
        text = text[:a]+target+text[b:]
        while old and target and old[0]==target[0]:
            a+=1
            old,target=old[1:],target[1:]
        while old and target and old[-1]==target[-1]:
            old,target=old[:-1],target[:-1]
        def point(i):
            if i<=a:
                return i
            if i>=a+len(old):
                return i+len(target)-len(old)
            return a+min(len(target),i-a)
        for ranges in (formats,marks):
            for span in ranges:
                span.update(start=point(span["start"]),end=point(span["end"]))
            ranges[:]=[s for s in ranges if s["start"]<s["end"]]
        if target:
            for i,c in enumerate(old):
                if 0xe000<=ord(c)<=0xf8ff:
                    pos=a+min(len(target)-1,int(i*len(target)/len(old)+0.5))
                    marks.append({"start":pos,"end":pos+1})
    return text,formats,marks


def _transaction(db_path, batch):
    """在同一 SQLite 连接内调用已部署工作台的 PUT 处理函数，任意一卷失败全部回滚。"""
    from backend import research
    from fastapi import FastAPI
    from contextlib import nullcontext
    from pathlib import Path
    with closing(sqlite3.connect(Path(db_path).as_uri()+"?mode=rw", uri=True, timeout=15)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        app=FastAPI()
        research.register(app,lambda:nullcontext(db),_utc)
        save=next(r.endpoint for r in app.routes if r.path=="/api/units/{unit_id}" and "PUT" in r.methods)
        db.execute("BEGIN IMMEDIATE")
        versions=[]
        for task in batch:
            uid=task["uid"]
            original=_load(db,uid)
            if not original or _digest(original)!=task["fingerprint"]:
                raise ValueError("工作台当前稿或历史已变化，请重新预览。")
            row=original["current"]
            content,formats,marks=_remap(row,task["edits"])
            # 另按从前到后的原稿切片构造期望正文，防止位移、重复和误改邻字。
            unchanged=[]
            cursor=0
            for pos,old,new in sorted(task["edits"]):
                if pos<cursor or row["content"][pos:pos+len(old)]!=old:
                    raise ValueError("勾选项目的原字不符，已回滚。")
                unchanged.extend([row["content"][cursor:pos],new])
                cursor=pos+len(old)
            if "".join(unchanged)+row["content"][cursor:]!=content or content==row["content"]:
                raise ValueError("最终正文与改字清单不一致，已回滚。")
            if any(not 0<=span["start"]<span["end"]<=len(content) for span in formats+marks):
                raise ValueError("格式或私用码区间越界，已回滚。")
            notes=json.loads(row["notes_json"])
            payload=research.UnitSave(expected_revision=row["revision"],content=content,
                                      notes=notes,formats=formats,pua_marks=marks,status=row["status"])
            if [n.model_dump() for n in payload.notes]!=notes:
                raise ValueError("校记含未知字段，已停止写入。")
            save(uid,payload)
            updated=_load(db,uid)
            if not updated:
                raise ValueError("新版本缺少历史快照，已回滚。")
            current=updated["current"]
            snapshot=db.execute("SELECT * FROM unit_versions WHERE unit_id=? AND revision=?",
                                (uid,current["revision"])).fetchone()
            fields=("content","status","notes_json","formats_json","pua_marks_json")
            if (current["revision"]!=row["revision"]+1 or current["content"]!=content or
                    current["original_text"]!=row["original_text"] or
                    current["status"]!=("review" if row["status"]=="approved" else row["status"]) or
                    json.loads(current["formats_json"])!=json.loads(research.normalize_formats(content,payload.formats)) or
                    json.loads(current["pua_marks_json"])!=json.loads(research.normalize_pua_marks(content,payload.pua_marks)) or
                    any(snapshot[k]!=current[k] for k in fields) or json.loads(current["notes_json"])!=notes):
                raise ValueError("新版本与校记核验失败，已回滚。")
            versions.append(dict(uid=uid,k=task["k"],title=row["title"],fromRev=row["revision"],
                                 toRev=current["revision"],count=len(task["edits"])))
    return versions


def _container_worker():
    # 源码始终由本模块提供。容器只从 stdin 读取固定库路径与服务端决定的结构化改字数据。
    import sys
    args=json.load(sys.stdin)
    try:
        print(json.dumps({"versions":_transaction(args["path"],args["batch"])}))
    except ValueError as e:
        print(json.dumps({"error":str(e).splitlines()[0][:200]}))
    except Exception:
        print(json.dumps({"error":"工作台写入失败，请核实数据库状态并重新预览。"}))


def _worker_script():
    header = ("import json,hashlib,sqlite3\nfrom contextlib import closing\n"
              "from datetime import datetime,timezone\nPROJECT="+repr(PROJECT)+"\n")
    return header+"\n".join(inspect.getsource(fn) for fn in
                            (_utc,_digest,_load,_remap,_transaction,_container_worker))+"\n_container_worker()"


def _docker(args, data=None):
    process = subprocess.run(["docker",*args], input=data, capture_output=True,
                             creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if process.returncode:
        raise ValueError("工作台容器不可用，请检查 Docker 和工作台运行状态并重新预览。")
    return process.stdout.decode("utf8").strip()


def _commit(batch):
    # 不从 Windows 直接写入由 Docker/Linux 在用的 WAL。仅匹配当前项目绑定挂载，
    # 兼容 compose 重建后的容器编号及容器内挂载目录调整。
    if DATABASE.resolve()!=path.resolve():
        # 测试仅传临时工作台副本；路径不能由网页指定。
        return _transaction(DATABASE,batch)
    ids=_docker(["ps","-q","--filter","label=com.docker.compose.service=app",
                 "--filter","label=com.docker.compose.project=wenjin"]).splitlines()
    candidates=[]
    for cid in ids:
        mounts=json.loads(_docker(["inspect",cid,"--format","{{json .Mounts}}"]))
        for m in mounts:
            if m.get("Type")!="bind" or not m.get("RW"):
                continue
            base=Path(m["Source"]).resolve()
            if base!=DATABASE.resolve().parents[2]:
                continue
            dest=PurePosixPath(m["Destination"])/DATABASE.resolve().relative_to(base).as_posix()
            candidates.append((cid,str(dest)))
    if len(candidates)!=1:
        raise ValueError("未唯一定位当前工作台在 Docker 的挂载，请核对工作区和容器。")
    cid,db_path=candidates[0]
    result=json.loads(_docker(["exec","-i",cid,"python","-B","-c",_worker_script()],
                              json.dumps(dict(path=db_path,batch=batch)).encode("ascii")))
    if "error" in result:
        raise ValueError(result["error"])
    return result["versions"]


def _backup(data):
    BACKUP.mkdir(exist_ok=True,parents=True)
    name=datetime.now().strftime("%Y%m%d-%H%M%S")+"-"+secrets.token_hex(8)
    dest=BACKUP/(name+"-原稿.json")
    with dest.open("x",encoding="utf8") as f:
        json.dump(data,f,ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    if json.loads(dest.read_bytes())!=data:
        raise ValueError("合入前原稿备份校验失败，未写入工作台。")
    return dest


def apply(payload):
    """只接受明确确认、非空且不重复的判读键，以及服务器签发的当前预览摘要。"""
    if (not isinstance(payload,dict) or payload.get("confirm") is not True or
            not isinstance(payload.get("token"),str) or not isinstance(payload.get("ids"),list) or
            not payload["ids"] or not all(isinstance(v,str) and v for v in payload["ids"]) or
            len(payload["ids"])!=len(set(payload["ids"]))):
        raise ValueError("请先预览，勾选本次要合入的条目并明确确认。")
    ids=set(payload["ids"])
    with _latest(lock=True) as logs:
        plan,documents=_plan(logs)
        if plan["token"]!=payload["token"]:
            raise ValueError(STALE)
        selected=[x for x in plan["ready"] if x["id"] in ids]
        if len(selected)!=len(ids):
            raise ValueError("有勾选项不在本次可合入清单内，请重新预览。")
        units={}
        for x in selected:
            unit=units.setdefault(x["uid"],dict(uid=x["uid"],k=x["k"],edits=[]))
            unit["edits"].append([x["start"],x["old"],x["target"]])
        for uid,t in units.items():
            t["fingerprint"]=_digest(documents[uid])
        decisions=[r for r in logs if r["id"] in ids]
        backup=_backup(dict(when=_utc(),token=plan["token"],
                            before={uid:documents[uid] for uid in units},
                            selected=selected,decisions=decisions))
        versions=_commit(list(units.values()))
        receipt=backup.with_name(backup.stem.removesuffix("-原稿")+"-已合入.json")
        result=dict(applied=len(ids),versions=versions,backup=str(backup),receipt=str(receipt))
        try:
            with receipt.open("x",encoding="utf8") as f:
                json.dump(dict(**result,when=_utc(),ids=sorted(ids),
                               decisions={r["id"]:_digest(r) for r in decisions}),f,ensure_ascii=False,indent=2)
                f.flush()
                os.fsync(f.fileno())
        except OSError:
            result.update(receipt=str(backup),warning="合入成功，独立回执写入失败，请保留原稿备份。")
        return result
