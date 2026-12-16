"""重文还原只接收影印识别结果。改换题头、漏符、错填均可单独复测。"""
import unittest

from 字位判定 import evaluate
from 重文还原 import expand,restore


def sample(heading,body,read):
    regions=[dict(raw=heading,wide=True,page=1,col=6,boxes=[]),
             dict(raw=body,wide=False,page=1,col=6,boxes=[])]
    return restore([heading+read],heading+body,regions,{}, {})


class RepeatRestoreTest(unittest.TestCase):
    def test_heading_instead_of_nearest_phrase(self):
        for title in ("趑趄","甲乙"):
            for read in ("其行其行易","其行易","其行"+title+"易"):
                r=sample(title,"其行||易",read)
                self.assertEqual(r["text"],title+"其行"+title+"易")
                self.assertEqual("".join(r["source_cells"]),title+read)
                self.assertEqual(len(r["events"]),1)

    def test_unreadable_heading(self):
        result=sample("黄絹","曰||||外","曰黄絹黄絹外")
        self.assertEqual(result["events"][0]["state"],"待核")
        self.assertEqual(result["text"],"黄絹曰黄絹黄絹外")

    def test_split_and_repeated_headings(self):
        self.assertEqual(expand("龍戰野",[2,1]),["龍戰","野"])
        self.assertEqual(expand("甲乙",[2,2]),["甲乙","甲乙"])
        self.assertIsNone(expand("甲乙",[4]))

    def test_ditto_is_not_a_number(self):
        self.assertEqual(sample("甲乙","行々二人","行々二人")["text"],"甲乙行行二人")
        self.assertEqual(sample("甲乙","行二人","行二人")["text"],"甲乙行二人")

    def test_mismatch_or_missing_still_counts(self):
        ref="趑趄其行趑趄易"
        for read,count in [(ref,0),("趑趄其行其行易",2),("趑趄其行易",2),("趑趄其行||易",2)]:
            score=evaluate([read],ref,{4,5},require_restored=True)
            self.assertEqual((score["edits"],score["N"],score["ignored"]),(count,7,[]))
        self.assertEqual(evaluate(["去魯曰遲二吾行"],"去魯曰遲遲吾行",set(),require_restored=True)["edits"],1)

    def test_moved_note_requires_both_views(self):
        parts=["甲乙丙丁戊己庚辛是之謂大同書","卜决","|以|疑","不疑何卜"]
        regions=[dict(raw=s,wide=i==1,page=3,col=2,boxes=[]) for i,s in enumerate(parts)]
        base="甲乙丙丁卜決以疑戊己庚辛是之謂大同書下决不疑何卜"
        lines={(3,2):["卜決","以疑"]}
        r=restore([base],"".join(parts),regions,lines,lines)
        self.assertEqual(r["text"],parts[0]+"卜決卜以決疑不疑何卜")
        self.assertEqual(restore([base],"".join(parts),regions,lines,{})["text"],base)


if __name__=="__main__":
    unittest.main()
