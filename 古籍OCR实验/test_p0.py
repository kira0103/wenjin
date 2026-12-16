"""P0 回归测试。合成视图不提供点校稿。"""
from collections import Counter
import unittest

from 多视图优化 import NAMES, apply, duplicates, norm, optimize, project


class P0Test(unittest.TestCase):
    def test_unequal_length_and_supplementary_characters(self):
        base="甲乙丙丁戊己庚辛壬癸"
        other="甲乙𫎇丁伍戊己庚壬癸"
        cells,ins=project(base,other,{7})
        self.assertEqual("".join(a+b for a,b in zip(ins,cells+[""])),other)

    def test_patch_order(self):
        patch=[dict(start=2,end=3,before="丙",after="戊"),dict(start=2,end=2,before="",after="丁")]
        self.assertEqual(apply("甲乙丙",patch),"甲乙丁戊")

    def test_duplicate_needs_separate_evidence(self):
        left,right="甲乙丙丁","天地玄黃"
        part="春夏秋冬寒暑"
        base=left+"春夏冬暑"+part+right
        clean=norm(left+part+right)
        doubled=norm(left+part+part+right)
        views=[doubled]*len(NAMES)
        views[0]=clean
        self.assertFalse(list(duplicates(base,views,set())))
        views[4]=clean
        self.assertIn((4,8),list(duplicates(base,views,set())))
        self.assertFalse(list(duplicates(base,views,{5})))
        self.assertFalse(list(duplicates(left+part+part+right,[doubled]*len(NAMES),set())))

    def test_preserve_numeral_and_expanded_mark(self):
        base="甲乙丙丁戊己庚辛辛壬癸二人子丑寅卯辰巳午未"
        pos=base.index("辛")+1
        tags=[None]*len(base)
        tags[pos]=0
        r=dict(text=base,tags=tags,headings=[],events=[dict(kind="叠字")])
        other=base[:pos]+"二"+base[pos+1:]
        self.assertEqual(optimize(r,[other]*len(NAMES),Counter(base)),[])

    def test_weak_single_view_cannot_insert(self):
        base="甲乙丙丁戊己庚辛壬癸子丑寅卯辰巳午未"
        r=dict(text=base,tags=[None]*len(base),headings=[],events=[])
        views=[base]*len(NAMES)
        views[3]=base[:7]+"文"+base[7:]
        self.assertEqual(optimize(r,views,Counter(base)),[])
        views[2]=views[8]=views[3]
        self.assertEqual(apply(base,optimize(r,views,Counter(base))),views[3])


if __name__=="__main__":
    unittest.main()
