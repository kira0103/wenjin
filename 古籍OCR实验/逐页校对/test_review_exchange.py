"""跨电脑判读导入的测试仅使用临时日志和自造页面。"""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sqlite3
import unittest

from review_exchange import import_reviews


def sample(key, decision="暂存疑", note=""):
    return dict(id=key, g=10, k="example", uid="卷一", title="示例", rev=3, hash="页",
                page=4, pdf="示例.pdf", pdfPage=11, line=2, start=1, end=2, original="防",
                before="上", after="稽", reading="丨", suggestion="改为「會」", secondAction="建议改",
                visual=dict(action="change", reading="丨", target="會", why="根据题头"),
                decision=decision, note=note, at="2026-12-29T09:01:32+08:00")


def lookup(g, key):
    if g != 10 or key == "missing":
        return None
    base = sample(key)
    for name in ("decision", "note", "at"):
        base.pop(name)
    return base


class ExchangeTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "records" / "history.sqlite"

    def preview(self, payload):
        return import_reviews(self.path, payload, lookup)

    def apply(self, payload, token=None):
        if token is None:
            token = self.preview(payload)["token"]
        return import_reviews(self.path, payload, lookup, confirm=True, token=token)

    def history(self):
        with closing(sqlite3.connect(self.path)) as db:
            return [json.loads(b) for b, in db.execute("SELECT data FROM log ORDER BY n")]

    def test_preview_preserves_statuses_and_repeated_import_is_idempotent(self):
        items = [sample("a", "同意建议"), sample("b", "另改", "改为「閑護」"),
                 sample("c", "保留原稿"), sample("d"), sample("e", "", "核对重文号𧌒")]
        plan = self.preview(items)
        self.assertEqual((plan["total"], plan["ready"], plan["imported"]), (5, 5, 0))
        self.assertFalse(self.path.parent.exists())
        self.assertEqual(self.apply(items, plan["token"])["imported"], 5)
        self.assertEqual(self.history(), items)
        with self.assertRaisesRegex(ValueError, "重新预览"):
            self.apply(items, plan["token"])
        result = self.apply(items)
        self.assertEqual((result["duplicate"], result["ready"], result["imported"]), (5, 0, 0))
        self.assertEqual(self.history(), items)

    def test_conflicts_and_withdrawals_cannot_overwrite_local_history(self):
        original = [sample("a"), sample("b", "保留原稿"), sample("c", "", "原备注")]
        self.apply(original)
        cancelled = sample("b", "")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO log(id,data) VALUES('b',?)", (json.dumps(cancelled),))
        other = [sample("a", "同意建议"), sample("b", "保留原稿"), sample("c", "", "新备注"),
                 sample("d", ""), sample("e")]
        result = self.apply(other)
        self.assertEqual([s["row"] for s in result["skipped"]], [1, 2, 3, 4])
        self.assertIn("已撤销", result["skipped"][1]["reason"])
        self.assertEqual(self.history(), original + [cancelled, sample("e")])

    def test_untrusted_position_suggestion_revision_or_status(self):
        edits = [dict(g=True), dict(g=44), dict(uid="另一卷"), dict(start=True), dict(end=4),
                 dict(hash="旧稿"), dict(rev=2), dict(original="朱"), dict(before="后"),
                 dict(suggestion="改为「甲」"), dict(visual=dict(action="change", target="甲")),
                 dict(secondAction="可保留"), dict(decision="另改", note="  "), dict(note="甲"*2001),
                 dict(decision="未知"), dict(at="非法时间")]
        data = [sample(str(i), "同意建议") | edit for i, edit in enumerate(edits)]
        data += [sample("missing"), sample("dup"), sample("dup", "保留原稿"), None, {"id": []}]
        valid = sample("good", "同意建议")
        valid["event"] = 45
        valid["visual"]["why"] = "不可导入的依据"
        result = self.apply(data + [valid])
        self.assertEqual([s["row"] for s in result["skipped"]], list(range(1, len(data)+1)))
        self.assertEqual(self.history(), [sample("good", "同意建议")])
        with self.assertRaises(ValueError):
            self.preview({"reviews": []})

    def test_changed_preview_or_concurrent_judgment(self):
        items = [sample("a"), sample("b")]
        token = self.preview(items)["token"]
        with self.assertRaisesRegex(ValueError, "重新预览"):
            self.apply([items[0] | dict(note="更正"), items[1]], token)
        with self.assertRaises(ValueError):
            import_reviews(self.path, items, lookup, confirm=1, token=token)
        with self.assertRaises(ValueError):
            import_reviews(self.path, items, lookup, confirm=True)
        with self.assertRaisesRegex(ValueError, "重新预览"):
            import_reviews(self.path, items, lambda g, key: lookup(g, key) | dict(rev=4),
                           confirm=True, token=token)
        self.apply([sample("a", "保留原稿")])
        with self.assertRaisesRegex(ValueError, "重新预览"):
            self.apply(items, token)
        self.assertEqual(self.history(), [sample("a", "保留原稿")])

    def test_reject_ineligible_approval(self):
        def keep(g, key):
            return lookup(g, key) | dict(secondAction="可保留", suggestion="保留原稿",
                                        visual=dict(action="keep", target="", reading="防"))
        item = sample("a", "同意建议") | keep(10, "a")
        plan = import_reviews(self.path, [item], keep)
        self.assertEqual(plan["ready"], 0)
        self.assertIn("同意", plan["skipped"][0]["reason"])

    def test_whole_import_rolls_back_if_one_insert_fails(self):
        self.apply([sample("original")])
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TRIGGER fail BEFORE INSERT ON log WHEN NEW.id='b' "
                       "BEGIN SELECT RAISE(ABORT, 'test failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.apply([sample("a"), sample("b")])
        self.assertEqual(self.history(), [sample("original")])


if __name__ == "__main__":
    unittest.main()
