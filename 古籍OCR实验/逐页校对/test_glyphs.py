"""本地实测书影锚点回归，完全只读。以原图像素标记，不使用点校稿。"""
from collections import defaultdict
from math import hypot
import unittest
from glyphs import measure, adjust
from reading import ctc_col, recognize
from source import INDEX, VL, al, read, size, region

# G 页、栏、OCR 中的定位片段、原图中列中心和各字中心。含通栏标题、左右小注及不改动的正文。
ANCHORS = [
    (3161, 2, '遲鈍', 1716, [345, 425]),
    (3161, 4, '孔子去魯', 1499, [763, 817, 871, 922]),
    (3161, 6, '不敏', 1220, [773, 855]),
    (3161, 6, '敢謝', 1250, [928, 985]),
    (3161, 6, '趑趄', 1220, [1089, 1166]),
    (3161, 6, '其行', 1250, [1244, 1301]),
    (3161, 6, '易', 1190, [1301]),
    (3161, 9, '晚成', 806, [712, 789]),
    (3161, 9, '後進', 806, [1041, 1115]),
    (3161, 11, '見事遲', 557, [393, 478, 556]),
    (3161, 14, '焦頭爛額', 188, [172, 248, 330, 408]),
    (133, 2, '天', 1653, [314]),
    (133, 4, '群陽之精', 1416, [428, 501, 585, 649]),
    (133, 7, '形如倚盖', 1059, [994, 1069, 1141, 1232]),
    (133, 12, '天有六氣', 420, [357, 437, 519, 588]),
    (134, 1, '四時天名', 1770, [206, 287, 363, 435]),
    (134, 1, '春為蒼天', 1801, [502, 557, 610, 666]),
    (134, 2, '九方天名', 1658, [257, 337, 415, 491]),
    (134, 3, '五方天神', 1533, [518, 586, 663, 742]),
    (134, 5, '六天欲界', 1296, [209, 290, 359, 429]),
    (134, 8, '周天行度', 895, [821, 894, 978, 1054]),
    (134, 11, '天地相去', 539, [875, 949, 1026, 1094]),
    (134, 13, '天在西方', 302, [515, 583, 653, 739]),
    (232, 1, '中天池', 1772, [726, 805, 879]),
    (232, 2, '雞鳴峯', 1650, [883, 966, 1041]),
    (232, 3, '擣帛石', 1530, [403, 489, 567]),
    (232, 4, '嵩嶽賢佐', 1413, [500, 580, 660, 732]),
    (232, 6, '緱山鶴駕', 1179, [609, 682, 762, 838]),
    (232, 8, '嵩山仙館', 891, [668, 745, 817, 896]),
    (2638, 4, '百里卑微', 1304, [516, 578, 645, 715]),
    (2638, 6, '民稱番君', 1100, [795, 858, 928, 1000]),
]


# 首轮算法定稿后，在未参与采样的续集第四十九卷第 2 页逐栏另取一批点位复核。
HOLDOUT = [
    (3290, 1, '童子贄', 1850, [1208,1294,1370]),
    (3290, 2, '婦人贄', 1727, [387,468,552]),
    (3290, 2, '同贄俱見', 1727, [967,1044,1122,1203]),
    (3290, 3, '宗婦同姓', 1635, [535,588,644,702]),
    (3290, 4, '同贄無別', 1480, [270,349,424,501]),
    (3290, 5, '出疆必載', 1350, [224,303,378,460]),
    (3290, 5, '庶人不傳', 1350, [1027,1106,1183,1262]),
    (3290, 6, '市井之臣', 1256, [959,1013,1065,1119]),
    (3290, 7, '操瑟而往', 1097, [167,255,334,415]),
    (3290, 8, '抱', 934, [1370]),
    (3290, 9, '璞而獻', 808, [172,251,336]),
    (3290, 10, '恐復見害', 650, [160,218,271,328]),
    (3290, 11, '投梅花賦', 559, [991,1069,1157,1238]),
    (3290, 12, '披', 433, [1376]),
    (3290, 13, '方草詩', 307, [169,252,332]),
    (3290, 14, '問柏板名', 182, [815,903,983,1062]),
]


def sample(g, c):
    pg = INDEX[g]
    p, k = pg['p'], pg['k']
    i = ((p-1)*14+c-1)*2
    ctc = list(ctc_col(read(al.CACHE/(k+'.ctc'))[i:i+2], g, c))
    text = read(VL/(k+'.json')).get(f'{p:02}_{c:02}')
    return text, recognize(text, ctc, g, c)


def errors(g, seq, x, ys):
    w, h = size(g)
    pg = dict(INDEX[g], w=w, h=h)
    for token, target in zip(seq, ys):
        l, t, bw, bh = region(pg, token.col, token.side, token.y, token.loc)
        assert min(l, t) >= 0 and l+bw <= w and t+bh <= h
        yield hypot(l+bw/2-x, t+bh/2-target)


class GlyphTests(unittest.TestCase):
    def test_measured_centers(self):
        self.check_dataset(ANCHORS, 85, 30)

    def test_holdout(self):
        self.check_dataset(HOLDOUT, 48, 20)

    def check_dataset(self, points, minimum, required):
        if not all((VL/(INDEX[g]['k']+'.json')).exists() for g,*_ in points):
            self.skipTest('缺少本地复读缓存')
        geometry = {}
        results = defaultdict(list)
        for g, c, token, x, ys in points:
            if g not in geometry:
                geometry[g] = measure(g)
            raw, old = sample(g, c)
            new = adjust(g, c, raw, old, geometry[g])
            self.assertEqual([a._replace(side='', y=0, loc=0) for a in old],
                             [a._replace(side='', y=0, loc=0) for a in new])
            original = ''.join(q.ch for q in old)
            start = original.rfind(token)
            if start == -1:
                continue  # 不以另一种模型输出猜测位置
            spans = [seq[start:start+len(token)] for seq in (old, new)]
            results[g].extend(zip(*(errors(g, span, x, ys) for span in spans)))
        for g, scores in results.items():
            print(g, len(scores), *(sum(d <= 25 for d in group) for group in zip(*scores)))
        pairs = sum(results.values(), [])
        self.assertGreaterEqual(len(pairs), minimum)
        improved = sum(old>25 and new<=25 for old, new in pairs)
        worse = sum(old<=25 and new>25 for old, new in pairs)
        print('25px 内提升、退化', improved, worse)
        self.assertGreater(improved, required)
        self.assertLessEqual(worse, 3)

    def test_empty_and_misaligned(self):
        raw, old = sample(3161, 6)
        self.assertEqual(old, adjust(3161, 6, raw, old, {}))
        self.assertEqual(old, adjust(3161, 6, '別處', old, {'6': [['m', 1, 22]]}))

    def test_slope(self):
        # G1070 左半版框左右外缘上下相差 37px。半页映射按实际物理栏。
        w, h = size(1070)
        pg = dict(INDEX[1070], w=w, h=h)
        x1 = region(pg, 14, 'm', 5)[0]
        x2 = region(pg, 14, 'm', 95)[0]
        self.assertGreater(x1-x2, 20)
        self.assertLess(region(pg, 8, 'm', 5)[0], w/2)
        self.assertGreater(region(pg, 7, 'm', 5)[0], w/2)


if __name__ == '__main__':
    unittest.main()
