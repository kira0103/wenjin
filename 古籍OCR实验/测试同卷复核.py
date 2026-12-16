"""P1 边界和真实三卷的回归测试。"""
import unittest
from copy import deepcopy
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import unquote
import numpy as np
from 同卷复核 import rebuild,repeat_edits,strokes,word_checks,OUT,read,key,samples,digest
from 同卷复测 import check
from 通用复测 import diff


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths=[]

    def handle_starttag(self,tag,attrs):
        href=dict(attrs).get('href','')
        if href and not href.startswith('#'):
            self.paths.append(unquote(href.split('#')[0]))


class TestP1(unittest.TestCase):
    def test_rebuild(self):
        base=dict(text="甲乙丙|丁戊",combined="甲乙丙|丁戊",
             columns=[dict(start=0,end=4),dict(start=4,end=6)],
             headings=[dict(start=0,end=2,title="甲乙"),dict(start=4,end=6,title="丁戊")],
             events=[dict(out_start=3,out_end=4,count=1,after="|")])
        old=deepcopy(base)
        edits={3:dict(start=3,end=4,before='|',after='甲乙',heading='甲乙',reason='复核')}
        x=rebuild(base,edits)
        self.assertEqual(old,base)
        self.assertEqual(x['combined'],'甲乙丙||丁戊')
        self.assertEqual(x['text'],'甲乙丙甲乙丁戊')
        self.assertEqual(x['columns'][1]['start'],5)
        self.assertEqual(x['headings'][1]['start'],5)
        self.assertEqual(x['events'][0]['out_end'],5)
        with self.assertRaises(AssertionError):
            rebuild(base,{3:dict(edits[3],before='錯')})

    def test_conservative(self):
        p=dict(text='詩序甲乙丙||||',events=[dict(out_start=5,out_end=9,after='||||',
                state='待核',count=4,support=[4,4,4,4],heading='')])
        self.assertFalse(repeat_edits(p,{},[(5,4,'欄')],{}))
        im=np.full((240,104,3),245,np.uint8)
        im[10:140,22:27]=0
        self.assertEqual(len(strokes(im)),1)
        im[10:140,33:40]=0
        self.assertFalse(strokes(im))

    def test_no_global_replace(self):
        modes=('通古校栏','通古校半叶','通古半叶','通古折栏','1.8校栏','1.8原栏','1.6原栏')
        src={x:['甲乙丁甲乙戊子丑'] for x in modes}
        views={'1.8大字':{'a':'甲乙','b':'甲乙'}}
        result=word_checks({'combined':'甲乙丁子丑戊子丑'},views,src)
        self.assertEqual(list(result),[3])
        del views['1.8大字']['b']
        self.assertFalse(word_checks({'combined':'甲乙丁子丑戊子丑'},views,src))

    def test_results(self):
        for v in samples():
            folder=OUT/key(v)
            a=read(folder/'通用P0/直比清单.json')
            b=read(folder/'通用P1/直比清单.json')
            p=read(folder/'通用P1/冻结识别.json')
            base=read(folder/'通用P0/冻结识别.json')
            r=read(folder/'通用P1/复测.json')
            self.assertEqual(p['source'],base['sha256'])
            self.assertEqual(b['ocr_sha256'],digest(p['text']))
            self.assertEqual(p['text'],''.join(x[1] for e in b['entries'] for x in e['cells']))
            self.assertEqual(p['combined'],''.join(x[4] for e in b['entries'] for x in e['cells']))
            self.assertTrue(all((folder/'通用P1'/c['full']).is_file() for c in b['cases']))
            self.assertEqual(b['pack'],r['after'])
            self.assertEqual(a['pack'],r['before'])
            self.assertEqual([c['id'] for c in diff(a,b)['新增']],r['added'])
            self.assertEqual(len(r['gone'])-len(r['added']),a['score']['edits']-b['score']['edits'])
            if r['projection']:
                self.assertEqual(set(r['projection']['revised']),{c for _,c in r['changed']})
            with self.assertRaises(ValueError):
                check(v,dict(p,source='bad'),base,None)
        for path in [OUT/'通用P1复测.html',OUT/'跨卷对照.html']:
            links=Links()
            links.feed(path.read_text(encoding='utf8'))
            for href in links.paths:self.assertTrue((path.parent/href).is_file(),href)


if __name__=='__main__':unittest.main()
