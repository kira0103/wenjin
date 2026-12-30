"""只读核验新版框、CTC 与相邻页不受影响。"""
import hashlib
import unittest
from fix_columns import FIXES, correction, patch_frames, patch_reads
from reading import physical
from source import al, image, INDEX, read, region, size, VL, VOLS


@unittest.skipUnless(all(correction(k) for k in FIXES), '请先生成两页校栏缓存')
class CheckColumnPatches(unittest.TestCase):
    def test_unchanged_neighbors(self):
        for k,(g,p,frame) in FIXES.items():
            data = correction(k)
            self.assertEqual(data['image_sha256'], hashlib.sha256(image(g).read_bytes()).hexdigest())
            before = read(al.CACHE/(k+'.frame'))
            patched = patch_frames(k, before)
            self.assertEqual(patched[p-1], frame)
            self.assertNotEqual(before[p-1], frame)
            self.assertEqual(before[:p-1]+before[p:], patched[:p-1]+patched[p:])
            ctc = read(al.CACHE/(k+'.ctc'))
            vl = read(VL/(k+'.json'))
            empty = set(read(VL.parent/'空栏.json').get(k, []))
            rows, text, blank = patch_reads(k, ctc, vl, empty)
            i = (p-1)*28
            self.assertEqual(rows[:i]+rows[i+28:], ctc[:i]+ctc[i+28:])
            self.assertEqual(len(ctc), len(rows))
            for key in set(vl) | set(text) | empty | blank:
                if not key.startswith(f'{p:02}_'):
                    self.assertEqual(vl.get(key), text.get(key))
                    self.assertEqual(key in empty, key in blank)
            self.assertTrue(all(len(a) == len(b) == len(d) for a, b, _, d in rows[i:i+28]))

    def test_positions(self):
        spots = {
            'qj-008': [('㑹', 6, 'r', 7.8), ('㑹', 6, 'r', 52.6), ('川', 2, 'm', 17.3)],
            'qj-061': [('疏', 1, 'r', 69.3), ('捷', 3, 'l', 35.9), ('蘭', 4, 'r', 98.4)],
        }
        for k, jobs in spots.items():
            g = FIXES[k][0]
            pages = {n: dict(INDEX[n]) for n in VOLS[k]}
            stream = [x for x in physical(k,pages) if x.g == g]
            pg = pages[g]
            pg['w'], pg['h'] = size(g)
            for ch, c, side, y in jobs:
                match = [x for x in stream if (x.ch, x.col, x.side)==(ch,c,side) and abs(x.y-y)<.2]
                self.assertEqual(len(match), 1, (g, ch, c, side, y))
                left, top, width, height = region(pg, c, side, y)
                self.assertTrue(0 <= left < left+width <= pg['w'])
                self.assertTrue(0 <= top < top+height <= pg['h'])


if __name__ == '__main__':
    unittest.main()
