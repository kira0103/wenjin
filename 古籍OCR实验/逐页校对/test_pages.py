"""在临时工作台副本上回归换版、重复判读、跨卷和空位。"""
import unittest, tempfile
from unittest.mock import patch
from pathlib import Path
import sqlite3
import build, serve
from source import units, group, read, G
from compare import manuscript

class PageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.u=units()
        cls.tmp=tempfile.TemporaryDirectory()
        d=Path(cls.tmp.name)
        cls.db=d/'temporary.sqlite'
        cls.patches=[
            patch.object(serve,'path',cls.db),patch.object(serve,'BASELINE',cls.u,create=True),
            patch.object(serve,'RECORD',d/'判读.sqlite'),patch.object(build,'PAGES',d/'data')]
        for f in cls.patches:f.start()
        db=sqlite3.connect(cls.db)
        db.execute('create table research_units(id text primary key,revision integer,content text)')
        db.executemany('insert into research_units values(?,?,?)',[(t[-1],t[3],t[4]) for t in cls.u.values()])
        db.commit();db.close()

    @classmethod
    def tearDownClass(cls):
        for f in cls.patches:f.stop()
        cls.tmp.cleanup()

    def test_saved_context(self):
        g=1104
        a=serve.page(g)
        q=next(z for z in a['issues'] if z['o']=='閑護')
        k=q['k'];old=self.u[k];uid=old[-1];raw=old[4]
        self.assertEqual(raw[q['a']:q['b']],'□防')
        req=dict(id=q['id'],g=g,sig=a['sig'],decision='暂存疑',note='对照𧌒')
        serve.save_review(req)
        self.assertEqual(serve.page(g)['reviews'][q['id']]['note'],'对照𧌒')
        def update(s,r):
            con=sqlite3.connect(self.db)
            con.execute('update research_units set revision=?,content=? where id=?',(r,s,uid))
            con.commit();con.close()
        # 即使版本号未变化，同一 revision 的正文摘要变化也要触发复算。
        update('\r\n'+raw,old[3])
        b=serve.page(g)
        self.assertNotEqual(a['sig'],b['sig'])
        self.assertEqual(next(z for z in b['issues'] if z['id']==q['id'])['a'],q['a']+2)
        update(raw.replace('□防草竊','閑護草竊'),old[3]+1)
        c=serve.page(g)
        self.assertEqual(c['docs'][k]['rev'],old[3]+1)
        self.assertNotIn(q['id'],[z['id'] for z in c['issues']])
        self.assertFalse(any(z['o']=='閑護' and z['a']==q['a'] for z in c['issues']))
        self.assertRaises(ValueError,serve.save_review,req)
        self.assertEqual(serve.history()[0]['decision'],'暂存疑')
        update(raw,old[3])
    def test_spreads(self):
        for k in ('xj-020','bj-045'):
            keys=group(k);d=build.calculate(keys,self.u)
            self.assertTrue(any(len(set(z[0] for z in p['parts']))==2 for p in d.values()))
            for name in keys:
                blocks=sorted((a,b) for p in d.values() for q,a,b in p['parts'] if name==q and a!=b)
                self.assertEqual(blocks[0][0],0)
                self.assertEqual(blocks[-1][1],len(self.u[name][4]))
                self.assertTrue(all(a[1]==b[0] for a,b in zip(blocks,blocks[1:])))
    def test_bars(self):
        p=serve.page(3161)
        text=p['docs']['xj-033']['text']
        self.assertTrue(any(x['kind']=='重文' and text[x['a']:x['b']]=='遲' for x in p['issues']))
        self.assertTrue(any(x['kind']=='题头复现' and text[x['a']:x['b']]=='趑趄' and '保留' in x['rec'] for x in p['issues']))
        self.assertFalse(any(x['tier']=='main' and x['o'] in ('潘','母') for x in p['issues']))
        self.assertEqual(manuscript('甲、𧌒。乙\r\n')[1],[0,2,4])
    def test_lacuna_and_plate(self):
        p=serve.page(3302)
        self.assertEqual(p['issues'][0]['kind'],'缺稿')
        self.assertFalse(p['links'])
        self.assertEqual(serve.page(4798)['type'],'深衣图式')
        self.assertFalse(serve.page(4799)['issues'])
    def test_no_page_gap(self):
        self.assertEqual(sorted(G.values()),list(range(1,5151)))
    def test_page_end_specials(self):
        for g in (1883,2596,4506,2929,3157,3328):
            with self.subTest(g=g):
                page=serve.page(g)
                self.assertTrue(any(q['kind']=='防字' and q.get('col')==14 for q in page['issues']))
    def test_imprint_and_gpt(self):
        page=serve.page(620)
        self.assertTrue(any(q['kind']=='疑似藏书印' and q['tier']=='ignore' for q in page['issues']))
        self.assertEqual(serve.page(2422)['gpt']['mode'],'GPT 对照')
if __name__=='__main__':
    unittest.main()
