"""从古籍OCR实验目录执行 python -m unittest test_entry_alignment。"""
import unittest

from 词条对齐 import align_entries
from 字位判定 import evaluate
from 评测 import clean


class EntryAlignmentTest(unittest.TestCase):
    def test_heading_missing_chars_do_not_absorb_body(self):
        raw="黄絹幼婦 後漢楊修\n韓退之《師説》 古之學者"
        hyp="黄絹文楊脩韓退之師說古之學者"
        headings=[dict(start=0,end=2,title="黄絹"),dict(start=5,end=10,title="韓退之師說")]
        entries,trace=align_entries(raw,hyp,set(),headings)
        self.assertEqual(entries[0]["title_cells"],4)
        self.assertEqual(trace[2:4],[("D",2,2),("D",3,2)])
        self.assertEqual(entries[1]["title_length"],5)
        self.assertEqual(entries[1]["title_cells"],5)

    def test_section_label_not_an_entry(self):
        raw="　　事類\n宿諾 子路\n　　詩集"
        parts,_=align_entries(raw,"事類宿諾子路詩集",set(),[dict(start=2,end=4,title="宿諾")])
        self.assertEqual([p.get("title_cells",0) for p in parts],[0,2,0])

    def test_heading_and_previous_citation(self):
        raw="困知 或困而知之。《記》\n狷者 狷者有所不為也。《孟》\n見事遲 范睢"
        hyp="困知或之而知之語狷者有所不為也孟見事遲范睢"
        ref=clean(raw)
        mask={3,5,10,11}
        parts,trace=align_entries(raw,hyp,mask)
        self.assertEqual([hyp[e["out_start"]:e["out_end"]] for e in parts],
                         ["困知或之而知之語","狷者有所不為也孟","見事遲范睢"])
        self.assertEqual(trace[8:12],[("=",8,8),("=",9,9),("D",10,10),("D",11,10)])
        score=evaluate([hyp],ref,mask,trace=trace)
        self.assertEqual(score["edits"],1)
        self.assertEqual(score["groups"]["記"][0]["out"],"語")

    def test_real_header_omission_still_counts(self):
        raw="狷者 狷者有所不為也"
        hyp="有所不為也"
        parts,trace=align_entries(raw,hyp,{2,3})
        self.assertEqual(evaluate([hyp],clean(raw),{2,3},trace=trace)["edits"],2)

    def test_preserve_full_strings(self):
        raw="　　事類\n黄絹幼婦 後漢楊修。\n\n三告投杼 秦王使甘茂。"
        hyp="事類黄絹文楊脩告投杼秦王使𫎇甘茂"
        ref=clean(raw)
        entries,trace=align_entries(raw,hyp,set())
        self.assertEqual(len(entries),3)
        self.assertEqual("".join(ref[i] for op,i,j in trace if op!="I"),ref)
        self.assertEqual("".join(hyp[j] for op,i,j in trace if op!="D"),hyp)
        self.assertIn(("D",ref.index("三"),hyp.index("告")),trace)
        self.assertIn(("I",ref.index("甘"),hyp.index("𫎇")),trace)

    def test_repeated_title_and_real_number(self):
        raw="後進 後進於禮樂。《語》\n人數 非特三人。"
        hyp="後進於禮樂語人數非特二人"
        _,trace=align_entries(raw,hyp,{2,3})
        score=evaluate([hyp],clean(raw),{2,3},trace=trace)
        self.assertEqual(set(score["groups"]),{"三"})


if __name__=="__main__":
    unittest.main()
