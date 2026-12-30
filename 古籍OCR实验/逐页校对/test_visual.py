"""逐条核图的图、裁决和判读隔离测试。"""
import unittest
from copy import deepcopy
from tempfile import TemporaryDirectory
from unittest.mock import patch
from pathlib import Path
from source import write
import visual_panel as vp
import serve

class VisualTest(unittest.TestCase):
    def setUp(self):
        self.case = dict(id="vis-test",g=134,index=4,k="qj-001",old="防",target="會",before="得",
                         after="諸侯",method="异读",kind="防字",loc=2,ocr="會",boxes=[[20,30,40,50]])
        self.first = dict(id="vis-test",g=134,action="change",level="高",reading="會",target="會",why="上为人形，下为日。",method="原图建议改",batch="a")
        self.second = dict(self.first,batch="b")
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        for key,val in [("DONE",self.root/"local"),("REDO",self.root/"wide"),("BY_ID",{"vis-test":self.case}),
                        ("BY_PAGE",{134:["vis-test"]})]:
            p=patch.object(vp,key,val)
            p.start()
            self.addCleanup(p.stop)
        vp.fetch.cache_clear()
        self.addCleanup(vp.fetch.cache_clear)

    def page(self):
        q=dict(id="vis-test",k="qj-001",a=1,b=2,o="會",before="得",after="諸侯",tier="main",confidence="中",
               kind="防字",rec="改为「會」",second=dict(action="check",suggestion="先核后改"))
        return dict(g=134,issues=[q],docs={"qj-001":dict(text="得防諸侯")})

    def test_disagree(self):
        self.assertEqual(vp.finalize(self.case,self.first,self.second)["action"],"change")
        for conflict in [dict(action="keep",target=""),dict(target="微",reading="微")]:
            result=vp.finalize(self.case,self.first,self.second|conflict)
            self.assertEqual((result["action"],result["target"]),("check",""))

    def test_no_placeholders(self):
        for unsafe in [dict(target="防"),dict(target="丨"),dict(target="\ue002"),dict(target="□"),
                       dict(target="會，"),dict(level="低"),dict(reading="□")]:
            self.assertEqual(vp.finalize(self.case,self.first|unsafe)["action"],"check")

    def test_pending_and_refresh(self):
        pg=self.page()
        vp.attach(pg)
        self.assertTrue(pg["issues"][0]["visualPending"])
        a=vp.signature(134)
        write(vp.DONE/"vis-test.json",self.first)
        b=vp.signature(134)
        self.assertNotEqual(a,b)
        v=self.page()
        vp.attach(v)
        self.assertEqual(v["issues"][0]["second"]["suggestion"],"改为「會」")
        write(vp.REDO/"vis-test.json",self.second|dict(action="keep",target=""))
        self.assertNotEqual(vp.signature(134),b)
        current=self.page()
        vp.attach(current)
        self.assertEqual(current["issues"][0]["visual"]["action"],"check")

    def test_no_remap_to_changed_manuscript(self):
        write(vp.DONE/"vis-test.json",self.first)
        for field in ("before","after","o","old"):
            pg=self.page()
            if field=="old":pg["docs"]["qj-001"]["text"]="得微諸侯"
            else:pg["issues"][0][field]="別"
            vp.attach(pg)
            self.assertNotIn("visual",pg["issues"][0])

    def test_stale_accept(self):
        write(vp.DONE/"vis-test.json",self.first)
        pg=self.page()
        pg.update(sig='ok',visualSig='new',p=1,f=1,fp=2)
        pg['docs']['qj-001'].update(uid='sample',rev=1,t='演练',hash='fake')
        pg['issues'][0]['line']=1
        vp.attach(pg)
        request=dict(id='vis-test',g=134,sig='ok',visualSig='stale',decision='同意建议',suggestion='改为「會」')
        with patch.object(serve,'RECORD',self.root/'only-test.sqlite'),patch.object(serve,'page',return_value=pg):
            self.assertRaises(ValueError,serve.save_review,request)
            self.assertFalse(serve.history())
            serve.save_review(request|dict(visualSig='new'))
            self.assertEqual(serve.history()[0]["visual"]["target"],"會")

if __name__=='__main__':
    unittest.main()
