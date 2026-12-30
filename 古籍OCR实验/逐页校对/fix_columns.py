"""只修复已核过书影的错栏页。原有版框、OCR 和点校稿均只读。"""
import argparse
from functools import lru_cache
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / '运行缓存/逐页校对/复读/校栏'
# 原图左上为原点。版心左右各七栏，分别记上下两端的边缘横坐标。
FIXES = {
    'qj-008': (278, 1, [126, 1406, [[996, 1830, 995, 1818], [120, 956, 114, 950]]]),
    'qj-061': (1236, 19, [107, 1451, [[1071, 1940, 1073, 1946], [166, 1033, 164, 1032]]]),
}


@lru_cache(4)
def _load(g, stamp):
    return json.loads((DIR / f'{g}.json').read_bytes())


def correction(k):
    if k not in FIXES:
        return None
    g = FIXES[k][0]
    path = DIR / f'{g}.json'
    if not path.exists():
        return None
    return _load(g, path.stat().st_mtime_ns)


def patch_frames(k, frames):
    data = correction(k)
    if not data:
        return frames
    result = list(frames)
    result[data['p']-1] = data['frame']
    return result


def patch_reads(k, raw, v, blank):
    data = correction(k)
    if not data:
        return raw, v, blank
    p = data['p']
    raw, v, blank = list(raw), dict(v), set(blank)
    start = (p-1)*28
    raw[start:start+28] = data['ctc']
    for c, text in enumerate(data['text'], 1):
        key = f'{p:02}_{c:02}'
        blank.discard(key)
        v.pop(key, None)
        if text == '':
            blank.add(key)
        elif text is not None:
            v[key] = text
    return raw, v, blank


def _write(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False), 'utf8')
    tmp.replace(path)


def ctc():
    """WSL CPU，复用与既有识别相同的模型和图像归一化，单独保存字位。"""
    os.environ['CUDA_VISIBLE_DEVICES'] = ''
    os.environ['OMP_NUM_THREADS'] = '1'
    import cv2
    import numpy as np
    import yaml
    import paddle
    import paddle.inference as pi
    sys.path.insert(0, str(ROOT))
    from 版框 import crop_column
    paddle.set_device('cpu')
    cv2.setNumThreads(1)
    model = Path('/root/.paddlex/official_models/PP-OCRv6_medium_rec')
    cfg = pi.Config(str(model/'inference.json'), str(model/'inference.pdiparams'))
    cfg.disable_gpu()
    cfg.set_cpu_math_library_num_threads(2)
    cfg.disable_glog_info()
    net = pi.create_predictor(cfg)
    chars = ['']+yaml.safe_load((model/'inference.yml').read_bytes())['PostProcess']['character_dict']+[' ']
    for k, (g, p, frame) in FIXES.items():
        t, b, halves = frame
        path = ROOT / '结果/全书防字核验/影印' / k / f'{p}.jpg'
        im = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_GRAYSCALE)
        if len(im) != 1536:
            im = cv2.resize(im, (2006,1536))
        pixels = []
        for half in halves:
            for j in range(7):
                lane = crop_column(im, half, j, t+4, b-4)
                mid = lane.shape[1]//2
                for sub in (lane[:,mid+1:-2], lane[:,2:mid-1]):
                    pixels.append(cv2.resize(np.rot90(sub), (768,48)))
        x = np.repeat(np.stack(pixels)[:,None], 3, axis=1).astype('float32')/127.5-1
        feed = net.get_input_handle(net.get_input_names()[0])
        feed.copy_from_cpu(x)
        net.run()
        y = net.get_output_handle(net.get_output_names()[0]).copy_to_cpu()
        indices = y.argmax(-1)
        conf = y.max(-1)
        keep = (indices != 0) & (indices != np.roll(indices, 1, axis=1))
        keep[:,0] = indices[:,0] != 0
        rows = [[''.join(chars[n] for n in row[m]), np.flatnonzero(m).tolist(), len(row),
                 (scores[m]*100).astype(int).tolist()] for row, m, scores in zip(indices, keep, conf)]
        assert len(rows) == 28
        _write(DIR/f'{g}.ctc', rows)
        for i in range(0,28,2):
            print(g, i//2+1, rows[i][0], '|', rows[i+1][0])


def _realign(g, raw):
    """原 VL 保留可复用的完整行。缺行、骑栏处按书影直接复核，不输入点校稿。"""
    if g == 278:
        # 原切分整体偏移一栏，第 1 栏卷题缺失。第一页上缘残损，不补出未识别的首字。
        text = [None, *raw[:13]]
        text[7] = '納汙\n川澤丨丨山\n藪藏疾左傳\n道氣\n古之長民者不防川\n川氣之丨也國語\n防川\n防民\n之口'
        notes = {1: '以重切 CTC 读卷题，首字漫漶', 8: '版心旁原栏截去左侧小注，依书影补读'}
    elif g == 1236:
        # 前六栏原分界落入小字行中央。按正文、末行短注和标题拆回真实物理栏。
        a, b, c, d, e, f, h = [s.splitlines() for s in raw[:7]]
        if list(map(len,(a,b,c,d,e,f,h))) != [1,3,1,2,3,3,2]:
            raise ValueError('G1236 原读行序发生变化，须重新核页')
        text = [
            '\n'.join([a[0], b[0]]),
            '詩集\n公主下嫁\n唐雲安丨丨'+b[2]+'\n曰雲安公主貴出嫁五侯家天母親調',
            '\n'.join([c[0], d[0]]),
            '\n'.join([d[1], e[0]]),
            '\n'.join([e[1], f[0], '兄弟同婚', '棠棣開雙萼天桃照兩花分', f[2]]),
            '\n'.join([f[1], '二'+h[0], h[1]]),
            '', '', '', None, '', '', '', '',
        ]
        notes = {1: '原 1 栏及 2 栏首行', 2: '依书影复核大字标题、原漏左小字行',
                 3: '原 3 栏及 4 栏首行', 4: '原 4 栏次行及 5 栏首行',
                 5: '依书影复核标题与双行诗文', 6: '原 6 栏次行及 7 栏，重切补二',
                 10: '左半叶仅余卷尾题，用重切 CTC，空栏印章不收为正文'}
    else:
        raise ValueError(g)
    assert len(text) == 14
    return text, notes


def build():
    from source import VL, image
    from glyphs import measure
    import hashlib
    for k, (g, p, frame) in FIXES.items():
        rows = json.loads((DIR/f'{g}.ctc').read_bytes())
        assert len(rows) == 28 and all(len(s) == len(xs) == len(scores) for s,xs,_,scores in rows)
        original = json.loads((VL/f'{k}.json').read_bytes())
        raw = [original.get(f'{p:02}_{c:02}') for c in range(1,15)]
        text, notes = _realign(g, raw)
        data = dict(g=g, k=k, p=p, frame=frame, geometry=measure(g, frame),
                    text=text, ctc=rows, notes=notes, original=raw,
                    image_sha256=hashlib.sha256(image(g).read_bytes()).hexdigest(),
                    source='书影直接核读 + 旧 VL1.8 整行归栏 + PP-OCRv6 medium CPU 重切')
        _write(DIR/f'{g}.json', data)
        print(k, g, len(rows), '行，已校栏')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--ctc', action='store_true')
    if parser.parse_args().ctc:
        ctc()
    else:
        build()
