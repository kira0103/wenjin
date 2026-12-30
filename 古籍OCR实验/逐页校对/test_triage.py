import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path

import triage
import serve

def sample(old, new, kind="版本待核", **data):
    return dict(id="temp",kind=kind,source="GPT 直读",tier="main",confidence="中",o=new,local=new,
                ctc=new, before="前方的内容",after="下文",why="",loc=2,rec="原建议") | data

def category(a, b, **kwargs):
    return triage.assess(sample(a, b, **kwargs),a)["action"]


class TriageTest(unittest.TestCase):
    def test_volume_index_restart_and_revision_change(self):
        k="qj-001"
        with TemporaryDirectory() as folder, patch.dict(triage.build.VOLS,{k:[1]}):
            root=Path(folder)
            doc=root/"稿"/(k+".json")
            page=root/"页"/"1.json"
            cache=root/"中档索引"/(k+".json")
            x=sample("入","人",a=0,b=1,k=k)
            triage.write(doc,dict(text="入"))
            triage.write(page,dict(issues=[x],sig="a"))
            first=triage.volume_rows(folder,k,"a")
            self.assertEqual(first[0][3],"入")
            triage.volume_rows.cache_clear()
            with patch.object(triage,"assess",side_effect=AssertionError("不应重算")):
                self.assertEqual(triage.volume_rows(folder,k,"a"),first)
            triage.write(doc,dict(text="貫"))
            triage.write(page,dict(issues=[x],sig="b"))
            self.assertEqual(triage.volume_rows(folder,k,"b")[0][3],"貫")
            triage.volume_rows.cache_clear()
            cache.write_bytes(b"{")
            self.assertEqual(triage.volume_rows(folder,k,"b")[0][3],"貫")
            triage.volume_rows.cache_clear()

    def test_keep_forms_while_preserving_risk(self):
        self.assertEqual(category("宻","密"),"keep")
        self.assertEqual(category("三","二"),"check")
        self.assertEqual(category("貞","正",after="觀三年"),"keep")
        self.assertNotEqual(category("貞","正",after="月"),"keep")
        self.assertNotEqual(category("李","季"),"keep")
        self.assertEqual(category("太","大"),"variant")
        self.assertEqual(category("琰","",kind="疑衍"),"check")

    def test_special_readings(self):
        data = dict(kind="防字",source="专项复核",rec="改为「會」",direct="會")
        self.assertEqual(category("防","㑹",**data),"change")
        self.assertEqual(category("防","㑹",loc=1,**data),"check")
        self.assertEqual(category("防","丨",**data),"check")
        self.assertEqual(category("防","㑹",why="两者有分歧",**data),"check")
        self.assertEqual(category("防","㑹",**(data|dict(direct="防"))),"check")
        self.assertEqual(category("\ue123","會",**(data|dict(kind="私用区字",rec="改为「㑹」"))),"check")

    def test_language_not_enough(self):
        with patch.dict(triage.LM,{"temp":[[-9.,-.1],None]}):
            self.assertEqual(category("入","人"),"variant")
        with patch.dict(triage.LM,{"temp":[[-9.,-.1],[-10.,-.3]]}):
            self.assertEqual(category("入","人"),"change")
            self.assertEqual(category("三","二"),"check")
            self.assertNotEqual(category("無","有"),"change")
            with patch.dict(triage.PARALLELS,{"temp":[["行入途中",203,1],None]}):
                self.assertEqual(category("入","人"),"check")

    def test_preserve_record_and_original(self):
        q = sample("入","人",a=0,b=1,k="k",id="8a58340c64c5b27fd1d77e64-1")
        data = dict(issues=[q])
        triage.annotate(data,{"k":"入"})
        self.assertEqual(q["rec"],"原建议")
        self.assertEqual(q["second"]["suggestion"],"改为「人」")
        self.assertEqual(q["confidence"],"中")
        q["tier"]="review"
        self.assertFalse(triage.medium(q))

    def test_reject_stale_or_non_edit_approval(self):
        x = sample("三","二",a=0,b=1,k="k")
        pg = dict(issues=[x],sig="s")
        triage.annotate(pg,{"k":"三"})
        req=dict(g=134,id=x["id"],sig="s",decision="同意建议")
        with patch.object(serve,"page",return_value=pg):
            with self.assertRaises(ValueError):
                serve.save_review(req|dict(suggestion=x["second"]["suggestion"]))
            x["second"].update(action="change",suggestion="改为「二」")
            with self.assertRaises(ValueError):
                serve.save_review(req|dict(suggestion="改为「四」"))

if __name__ == "__main__":
    unittest.main()
