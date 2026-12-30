"""所有改稿、判读和回执都在各测试独立的临时目录。"""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import hashlib
import json
import sqlite3
import subprocess
import sys
import unittest

import review_merge as m
from source import ROOT, VOLS

TEXT = "卷一\r\n　　春色惱入眠不得，古來冇盛必有衰。人無遠慮必有近憂。"
PUA_TEXT = "古書𧌒此處有\ue001字，𧌒前另有一𧌒。"
NOTE = dict(id="note1",kind="variant",status="pending",location="卷一",base_reading="舊字",
            witness_id="legacy",witness_reading="𧌒",decision="",evidence="原校記含𤼵、𧌒")


class MergeTest(unittest.TestCase):
    def setUp(self):
        from backend import research
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.db, self.log = root/"library.sqlite", root/"reviews.sqlite"
        self.backup = root/"backups"
        for key,value in (("DATABASE",self.db), ("RECORD",self.log), ("BACKUP",self.backup)):
            p = patch.object(m,key,value)
            p.start()
            self.addCleanup(p.stop)
        with closing(sqlite3.connect(self.log)) as db, db:
            db.execute("CREATE TABLE log(n INTEGER PRIMARY KEY, id TEXT NOT NULL, data TEXT NOT NULL)")
        self.text = [TEXT,PUA_TEXT]
        self.keys = ["qj-001","qj-002"]
        self.ids = [next(uid for uid,x in m._identities().items() if x[0]==key) for key in self.keys]
        with closing(sqlite3.connect(self.db)) as db, db:
            db.row_factory = sqlite3.Row
            db.executescript("CREATE TABLE projects(id TEXT PRIMARY KEY); CREATE TABLE materials(id TEXT);"
                             "CREATE TABLE bibliography(id TEXT); CREATE TABLE app_settings(setting_key TEXT,setting_value TEXT);")
            research.migrate(db,root,m._utc)
            db.execute("INSERT INTO projects(id) VALUES(?)",(m.PROJECT,))
            for i,uid in enumerate(self.ids):
                now=m._utc()
                title=m._identities()[uid][1]
                spans=[dict(start=4,end=12,style="small")]
                marks=[dict(start=2,end=3)] if i else []
                db.execute("""INSERT INTO research_units
                  (id,project_id,kind,title,material_id,page_from,page_to,original_text,content,notes_json,
                   formats_json,pua_marks_json,status,revision,created_at,updated_at)
                   VALUES (?,?,'collation',?,'m',1,1,?,?,?,?,?,?,1,?,?)""",
                   (uid,m.PROJECT,title,self.text[i],self.text[i],json.dumps([NOTE]),json.dumps(spans),
                    json.dumps(marks),"working" if i else "approved",now,now))
                db.execute("""INSERT INTO unit_versions
                  (id,unit_id,revision,content,notes_json,formats_json,pua_marks_json,status,created_at)
                  SELECT id,id,revision,content,notes_json,formats_json,pua_marks_json,status,updated_at
                  FROM research_units WHERE id=?""",(uid,))

    def record(self, original="入", target="人", i=0, key="a", **extra):
        uid=self.ids[i]
        raw=self.text[i]
        a=extra.pop("start", raw.index(original))
        b=a+len(original)
        r=dict(id=key,g=VOLS[self.keys[i]][0],k=self.keys[i],title=m._identities()[uid][1],uid=uid,
               rev=1,start=a,end=b,before=raw[max(a-12,0):a],after=raw[b:b+12],original=original,
               decision="同意建议",suggestion=f"改为「{target}」",note="",reading=target,
               hash=hashlib.sha256(raw.encode("utf8")).hexdigest())
        r.update(extra)
        with closing(sqlite3.connect(self.log)) as db, db:
            db.execute("INSERT INTO log(id,data) VALUES(?,?)",(key,json.dumps(r)))

    def sql(self, statement, args=()):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.row_factory=sqlite3.Row
            return [dict(r) for r in db.execute(statement,args)]

    def unit(self,i=0):
        return self.sql("SELECT * FROM research_units WHERE id=?",(self.ids[i],))[0]

    def selection(self,*ids):
        return dict(token=m.preview()["token"],ids=list(ids),confirm=True)

    def test_preview_excludes_ineligible_and_last_decision_wins(self):
        self.assertEqual(m.preview()["ready"],[])
        self.record()
        self.record(decision="暂存疑")
        self.record(key="b",decision="保留原稿")
        self.record(key="c",decision="另改",note="我觉得可以改")
        self.record(key="d",decision="")
        self.record(key="e",suggestion="核实后删「入」")
        self.record(key="f",decision="另改",note="同意")
        self.record(key="g",suggestion="改为「人」",visual=dict(action="keep",target=""))
        x=m.preview()
        self.assertEqual(x["total"],7)
        self.assertEqual(x["ready"],[])
        self.assertEqual({r["id"] for r in x["skipped"]},{"c","e","f","g"})
        self.assertEqual(self.unit()["content"],TEXT)
        self.assertFalse(self.backup.exists())

    def test_conflicting_spans_and_keeps(self):
        self.record()
        self.record("惱入","惱人",key="b")
        self.record("冇","有",key="c")
        self.record("冇",key="d",decision="保留原稿")
        self.assertEqual(len(m.preview()["skipped"]),3)
        self.assertFalse(m.preview()["ready"])
        self.record("冇",key="d",decision="")
        self.assertEqual([x["id"] for x in m.preview()["ready"]],["c"])

    def test_require_selection_confirmation_and_fresh_preview(self):
        self.record()
        req=self.selection("a")
        for overrides in [dict(confirm=False),dict(confirm=1),dict(ids=["a","a"]),dict(ids=[]),
                          dict(ids=["unknown"]),dict(ids=["a","b"]),dict(token="fake")]:
            with self.assertRaises(ValueError):
                m.apply(req|overrides)
        self.record(decision="暂存疑")
        with self.assertRaises(ValueError):
            m.apply(req)
        self.assertFalse(self.backup.exists())
        self.record()
        req=self.selection("a")
        self.sql("UPDATE research_units SET notes_json='[]'")
        with self.assertRaises(ValueError):
            m.apply(req)
        self.assertEqual(self.unit()["revision"],1)

    def test_safe_position_and_rev_changes(self):
        self.record()
        self.sql("UPDATE research_units SET content='序'||content WHERE id=?",(self.ids[0],))
        self.assertFalse(m.preview()["ready"])
        self.sql("UPDATE research_units SET revision=2 WHERE id=?",(self.ids[0],))
        self.assertFalse(m.preview()["ready"])
        self.sql("""INSERT INTO unit_versions(id,unit_id,revision,content,notes_json,status,created_at)
          SELECT 'rev2',id,revision,content,notes_json,status,updated_at FROM research_units WHERE id=?""",
                 (self.ids[0],))
        # 改到卷首导致 12 字窗口变化，不能套用旧位置。
        self.assertFalse(m.preview()["ready"])
        self.record(decision="")
        self.record("必","可",key="b",start=TEXT.rindex("必"))
        item=m.preview()["ready"][0]
        self.assertEqual(item["start"],TEXT.rindex("必")+1)
        self.assertEqual(item["currentRev"],2)
        self.sql("UPDATE projects SET deleted=1")
        self.assertFalse(m.preview()["ready"])

    def test_partial_merge_creates_backup_and_exact_versions(self):
        self.record(visual=dict(action="change",target="人"),secondAction="建议改")
        self.record("冇","有",key="b")
        self.record("\ue001","𧌒",1,"c",decision="另改",note="𧌒")
        self.sql("UPDATE unit_versions SET content='同号旧快照' WHERE unit_id=?",(self.ids[0],))
        self.assertTrue(any(x["snapshotDiffers"] for x in m.preview()["ready"]))
        req=self.selection("a","c")
        applied=m.apply(req)
        self.assertEqual((applied["applied"],len(applied["versions"])),(2,2))
        self.assertEqual(json.loads(Path(applied["receipt"]).read_bytes())["ids"],["a","c"])
        backup=json.loads(Path(applied["backup"]).read_bytes())
        self.assertEqual(backup["before"][self.ids[0]]["current"]["content"],TEXT)
        self.assertEqual(self.unit()["content"],TEXT.replace("入","人"))
        self.assertEqual(self.unit()["status"],"review")
        self.assertEqual(self.unit(1)["status"],"working")
        self.assertEqual(self.unit(1)["content"],PUA_TEXT.replace("\ue001","𧌒"))
        self.assertEqual(json.loads(self.unit(1)["pua_marks_json"]),[dict(start=2,end=3),dict(start=6,end=7)])
        self.assertEqual(json.loads(self.unit()["notes_json"]),[NOTE])
        self.assertEqual(json.loads(self.unit(1)["formats_json"]),[dict(start=4,end=12,style="small")])
        self.assertEqual(json.loads(self.unit(1)["notes_json"]),[NOTE])
        self.assertEqual(self.unit()["original_text"],TEXT)
        self.assertEqual(self.sql("SELECT content FROM unit_versions WHERE revision=1 AND unit_id=?",
                                  (self.ids[0],))[0]["content"],"同号旧快照")
        self.assertEqual(len(self.sql("SELECT * FROM unit_versions WHERE revision=2")),2)
        with self.assertRaises(ValueError):
            m.apply(req)
        self.assertFalse(m.preview()["ready"])

    def test_old_decision_cannot_reapply_after_reverting_manuscript(self):
        self.record()
        done=m.apply(self.selection("a"))
        self.sql("UPDATE research_units SET content=?, revision=3 WHERE id=?",(TEXT,self.ids[0]))
        self.sql("""INSERT INTO unit_versions(id,unit_id,revision,content,notes_json,status,created_at)
            SELECT 'rev3',id,revision,content,notes_json,status,updated_at FROM research_units WHERE id=?""",
            (self.ids[0],))
        plan=m.preview()
        self.assertFalse(plan["ready"])
        self.assertIn("已合入",plan["skipped"][0]["reason"])
        self.record(rev=3)
        self.assertEqual([x["id"] for x in m.preview()["ready"]],["a"])
        Path(done["receipt"]).write_bytes(b"{")
        with self.assertRaisesRegex(ValueError,"回执"):
            m.preview()
        self.assertEqual(self.unit()["content"],TEXT)

    def test_insert_and_delete_in_one_version(self):
        self.record("","常",start=TEXT.index("惱"),suggestion="补入「常」")
        self.record("來","",key="b",suggestion="删去「來」",visual=dict(action="change",target=""))
        m.apply(self.selection("a","b"))
        self.assertEqual(self.unit()["content"],TEXT.replace("惱","常惱").replace("來",""))
        self.assertEqual(self.unit()["revision"],2)
        self.assertEqual(json.loads(self.unit()["formats_json"]),[dict(start=4,end=13,style="small")])

    def test_protect_punctuation_and_long_sections(self):
        self.record("得，古","文")
        self.record("春色惱入眠不得","文",key="b")
        self.record("","文",key="c",start=TEXT.index("古"),suggestion="补入「文」")
        self.record("冇",key="d",suggestion="改为「丨」")
        self.assertEqual(len(m.preview()["skipped"]),4)
        self.assertFalse(m.preview()["ready"])

    def test_rare_characters_are_one_codepoint_for_format_and_pua_edits(self):
        self.record("古","𧌒𤼵",i=1,key="a")
        self.record("\ue001","𧌒",i=1,key="b")
        m.apply(self.selection("a","b"))
        unit=self.unit(1)
        self.assertEqual(unit["content"],PUA_TEXT.replace("古","𧌒𤼵").replace("\ue001","𧌒"))
        self.assertEqual(json.loads(unit["formats_json"]),[dict(start=5,end=13,style="small")])
        self.assertEqual(json.loads(unit["pua_marks_json"]),[dict(start=3,end=4),dict(start=7,end=8)])
        self.assertEqual(json.loads(unit["notes_json"]),[NOTE])

    def test_transaction_rolls_back_both_units_on_race(self):
        self.record()
        self.record("\ue001","字",1,"b")
        req=self.selection("a","b")
        def race(batch):
            self.sql("UPDATE unit_versions SET content='并发' WHERE unit_id=?",(self.ids[1],))
            return m._transaction(self.db,batch)
        with patch.object(m,"_commit",race),self.assertRaises(ValueError):
            m.apply(req)
        self.assertEqual(self.unit()["content"],TEXT)
        self.assertEqual(self.unit(1)["content"],PUA_TEXT)
        self.assertFalse(self.sql("SELECT * FROM unit_versions WHERE revision=2"))

    def test_container_protocol_on_local_copy(self):
        self.record(decision="另改",note="改为「麗人」")
        def simulated_worker(batch):
            # 只在此临时副本中运行与容器完全相同的 Python 处理程序。
            result=subprocess.run([sys.executable,"-B","-X","utf8","-c",m._worker_script()],
                input=json.dumps(dict(path=str(self.db),batch=batch)).encode("ascii"),
                cwd=ROOT.parent,capture_output=True,check=True)
            return json.loads(result.stdout)["versions"]
        with patch.object(m,"_commit",simulated_worker):
            self.assertEqual(m.apply(self.selection("a"))["applied"],1)
        self.assertEqual(self.unit()["content"],TEXT.replace("入","麗人"))


if __name__=="__main__":
    unittest.main()
