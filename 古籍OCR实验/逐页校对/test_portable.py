"""可在干净检出中运行，不需要工作台、OCR 缓存、Pillow 或浏览器。"""
from pathlib import Path
import tempfile
import unittest
import sys
import portable


class PortableTest(unittest.TestCase):
    def test_manifest_covers_visible_positions(self):
        pack=portable.snapshot()
        images=portable.gallery()["images"]
        rows={r[1]:r for r in pack["visual"]["rows"]}
        self.assertEqual(len(rows),4524)
        self.assertEqual(len(pack["catalog"]["available"]),2573)
        seen=set()
        for g in pack["catalog"]["available"]:
            pg=portable.page(g)
            self.assertFalse(pg["reviews"])
            for x in pg["issues"]:
                key=x["id"]
                self.assertNotIn(key,seen)
                seen.add(key)
                text=pg["docs"][x["k"]]["text"]
                self.assertEqual(text[x["a"]:x["b"]],rows[key][3])
                self.assertEqual(text[max(0,x["a"]-12):x["a"]],x["before"])
                self.assertEqual(text[x["b"]:x["b"]+12],x["after"])
                self.assertEqual(images[key]["g"],g)
                left,top,w,h=images[key]["rect"]
                self.assertTrue((portable.BASE/images[key]["pack"]).is_file())
                for a,b,u,v in x["boxes"]:
                    self.assertTrue(left<=a and top<=b and a+u<=left+w and b+v<=top+h)
        self.assertEqual(seen,set(rows))

    def test_cross_page_image_and_missing_key(self):
        key="dfe74450ae4f011ab5b58ab1-1"
        pg=portable.for_display(3682)
        self.assertEqual(pg["crops"][key]["prev"],3681)
        for prev in (False,True):
            self.assertEqual(portable.crop(key,prev)[8:12],b"WEBP")
        self.assertRaises(ValueError,portable.crop,"../other")

    def test_transfer_via_two_local_files(self):
        # 在单独的解释器中测试跨机模式，避免载入工作台模块。
        import subprocess
        script=Path(__file__).with_name("serve.py")
        code="""
import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1]).parent))
import serve
assert serve.PORTABLE and 'build' not in sys.modules and 'review_merge' not in sys.modules
serve.RECORD=Path(sys.argv[2])/'a.sqlite'
pg=serve.page(3682)
key='dfe74450ae4f011ab5b58ab1-1'
q=next(q for q in pg['issues'] if q['id']==key)
serve.save_review(dict(id=key,g=3682,decision='暂存疑',note='上下文',sig=pg['sig']))
payload=json.loads(json.dumps(serve.history()))
serve.RECORD=serve.RECORD.with_name('b.sqlite')
plan=serve.exchange(dict(items=payload))
assert plan['ready']==1 and not serve.RECORD.exists()
serve.exchange(dict(items=payload,confirm=True,token=plan['token']))
assert serve.history()==payload
assert serve.exchange(dict(items=payload))['duplicate']==1
"""
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([sys.executable,"-B","-S","-X","utf8","-c",code,str(script),tmp,"--portable"],
                           check=True,cwd=tmp)

if __name__=="__main__":
    unittest.main()
