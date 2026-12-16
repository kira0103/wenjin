"""运行 .venv/Scripts/python.exe -X utf8 古籍OCR实验/测试通用复核.py"""
import unittest
import numpy as np
from 通用复核 import reading,plan_groups,OUT,read,key,samples,digest
from 通用校栏 import refine
from 通用复测 import diff


class TestP0(unittest.TestCase):
    def test_frame(self):
        # 两个端点均向右偏了四分之一栏，栏线中间有缺损。
        ink=np.zeros((600,920),bool)
        for x in range(80,781,100):
            ink[:250,x:x+2]=True
            ink[310:,x:x+2]=True
        coords=refine(ink,[105,805,105,805],0,600)
        for a,b in zip(coords,[80,780,80,780]):
            self.assertLessEqual(abs(a-b),3)

    def test_groups(self):
        head=dict(start=0,end=4,title="甲乙丙丁")
        spans=plan_groups("甲乙丙丁今有之也",{6:[2,2,2,2],7:[2,2,2,2]},[head],{0,4},[6,6,7,7])
        self.assertEqual([spans[i][0] for i in (6,7)],["甲乙","丙丁"])
        self.assertEqual(plan_groups("甲乙丙丁",{4:[0,0,2,0]},[head],{0,4},[]),{})
        self.assertEqual(plan_groups("甲乙丙丁",{4:[2,2,2,2]},[],{0,4},[]),{})
        self.assertEqual(reading("甲丶丶，乙丨"),"甲||乙|")

    def test_provenance(self):
        for v in samples():
            folder=OUT/key(v)
            old=read(folder/"直比清单.json")
            base=read(folder/"冻结识别.json")
            p=read(folder/"通用P0/冻结识别.json")
            new=read(folder/"通用P0/直比清单.json")
            self.assertEqual(p["source"],digest(base["text"]))
            self.assertEqual(digest(p["text"]),new["ocr_sha256"])
            self.assertEqual(p["text"],"".join(c[1] for e in new["entries"] for c in e["cells"]))
            self.assertEqual(old["raw_sha256"],new["raw_sha256"])
            delta=diff(old,new)
            self.assertEqual(old["score"]["edits"]-new["score"]["edits"],len(delta["消失"])-len(delta["新增"]))
            for e in p["events"]:
                self.assertEqual(p["text"][e["out_start"]:e["out_end"]],e["after"])
            for c in new["cases"]:
                self.assertTrue((folder/"通用P0"/c["full"]).exists())
            self.assertTrue((folder/"通用P0"/new["pdf"]).exists())


if __name__=="__main__":unittest.main()
