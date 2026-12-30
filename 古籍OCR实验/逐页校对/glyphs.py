"""用书影实测的大小字分区补足 CTC 字框。只调整坐标，不更改识读、顺序和打分。"""
import argparse
from functools import lru_cache
import time
from source import CACHE, INDEX, VOLS, frames, image, read, write

DIR = CACHE / '复读/字位'


@lru_cache(1)
def _classifier():
    from 跨卷折栏 import train
    return train()


def _ink(mask, start, stop, side):
    """去版线和小字分界线，取文字的纵向有效范围，忽略孤立污迹。"""
    import cv2
    import numpy as np
    h, w = mask.shape
    a, b = round(.105*w), round(.415*w)
    z = mask[start:stop]
    if not len(z):
        return
    left = z[:, a:b].sum(1)
    right = z[:, w-b:w-a].sum(1)
    profile = left if side == 'l' else right if side == 'r' else left+right
    strong = profile >= (5 if side == 'm' else 3)
    if side != 'm':
        # 竖划常与正文等高，但横向覆盖很窄，不应拿它均分小字行。
        crop = z[:, a:b] if side == 'l' else z[:, w-b:w-a]
        widths = (cv2.blur(crop.astype('float32'), (1, 17)) > .11).sum(1)
        strong &= widths >= round(.108*w)
    v = cv2.blur(strong.astype('float32')[:, None], (1, 13))[:, 0]
    y = np.flatnonzero(v >= .31)
    if not len(y):
        return
    y = np.split(y, np.flatnonzero(np.diff(y) > h*.025)+1)
    # 刊头三角饰、版框残影与大字有明显空隙。
    y = [run for run in y if len(run) >= (24 if side == 'm' else 13)]
    if not y:
        return
    return int(start+y[0][0]), int(start+y[-1][-1]+1)


def measure(g, frame=None):
    """每页只读一次原图。版框与旧 CTC 识别共用同一坐标系。"""
    import cv2
    import numpy as np
    from 通用校栏 import refine
    from 跨卷折栏 import layout
    from 版框 import crop_column
    classifier = _classifier()
    pg = INDEX[g]
    t, b, halves = frame or frames(pg['k'])[pg['p']-1]
    src = cv2.imdecode(np.frombuffer(image(g).read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    if len(src) != 1536:
        src = cv2.resize(src, (2006, 1536))
    mask = cv2.cvtColor(src, cv2.COLOR_BGR2GRAY) < 143
    result = {}
    for half, rough in enumerate(halves):
        fit = refine(mask, rough, t+5, b-5)
        for j in range(7):
            c = 1+7*half+j
            if pg['p'] == 1 and c == 1:
                continue  # 卷题正文、门类和小印混排，另保留原定位。
            col = crop_column(src, fit, j, t+5, b-5)
            ink = cv2.cvtColor(col, cv2.COLOR_BGR2GRAY) < 145
            blocks = []
            for l, a, r, z, big in layout(col, classifier):
                side = 'm' if big else 'r' if l > col.shape[1]//4 else 'l'
                sample = _ink(ink, a, z, side)
                if not sample:
                    continue
                y1, y2 = [round((y+5)*100/(b-t), 3) for y in sample]
                blocks.append([side, y1, y2])
            if any(kind == 'm' for kind, *_ in blocks):
                result[str(c)] = blocks
    return result


@lru_cache(8)
def _cached(g):
    from fix_columns import FIXES, correction
    k = INDEX[g]['k']
    if k in FIXES and FIXES[k][0] == g:
        data = correction(k)
        if data:
            return data['geometry']
    file = DIR / f'{g}.json'
    return read(file) if file.exists() else {}


def _anchor(seq, lo, hi, a, b, expected=None):
    """候选词行与版面相合度。兼顾字数、相邻文字次序及已有的实测中心。"""
    n = hi-lo
    span = (b-a)/n
    if not 4.6 <= span <= 7.9 or n > 8:
        return
    segment = seq[lo:hi]
    deltas = [abs(x.y-(a+span*(i+.5))) for i, x in enumerate(segment) if x.loc]
    d = sum(deltas)/len(deltas) if deltas else 7
    relative = abs((lo+hi)*50/len(seq)-(a+b)*.5)
    if expected is not None and abs(lo-expected) > 3.5:
        # 竖划和空格会使前文短于估算值。实测锚点在目标分区时，以字位为准。
        if d < 2.4 and n >= 2 and any(x.loc == 2 for x in segment):
            expected = None
        elif expected*.70 <= lo < expected:
            expected = lo+3
        else:
            return
    if d > (21 if expected is not None else 14) or relative > 27:
        return
    if not deltas and relative > 13 and lo and hi<len(seq):
        return
    if lo == 0 and a > 11 and hi < len(seq):
        return
    if hi == len(seq) and b < 82 and lo:
        return
    if expected is not None:
        return .31*d + .21*relative + 2*abs(span-6.04) + .8*abs(lo-expected)
    return .55*d + .23*relative + 2*abs(span-6.04)


def _match(blocks, seq, lines):
    """仅接受整行和明确的短语边界。标题跨两行时允许合并，如方框门类紧接词目。"""
    starts = [0]
    for token in lines:
        starts.append(starts[-1]+len(token))
    lower = 0
    for k, (side, a, b) in enumerate(blocks):
        if side != 'm':
            continue
        candidates = []
        expected = None
        if k == 2 and [x[0] for x in blocks[:2]] == ['r', 'l']:
            expected = sum(z-y for _, y, z in blocks[:2])/4.05
        for i, lo in enumerate(starts[:-1]):
            if lo < lower:
                continue
            if not lo and k and a > 5:
                continue
            for hi in starts[i+1:i+3]:
                if k == len(blocks)-1 and b > 97 and hi != len(seq):
                    continue
                cost = _anchor(seq, lo, hi, a, b, expected)
                if cost is not None:
                    candidates.append((cost, lo, hi))
        if not candidates:
            continue
        candidates.sort()
        cost, lo, hi = candidates[0]
        if cost > 10.5 or (len(candidates)>1 and candidates[1][0]-cost < 1.35):
            continue
        lower = hi
        yield k, lo, hi


def _set(out, lo, hi, block):
    side, a, b = block
    # 分区边缘偶尔混入半行小字。如原有逐字间距可信，保留它，仅纠正半栏归属。
    keep = (side == 'm' and hi-lo >= 2 and out[lo].loc == out[hi-1].loc == 2
            and all(x.loc and a < x.y < b for x in out[lo:hi])
            and all(5.0 < out[i+1].y-out[i].y < 7.6 for i in range(lo,hi-1)))
    for i in range(lo, hi):
        center = out[i].y if keep else a+(i-lo+.5)*(b-a)/(hi-lo)
        out[i] = out[i]._replace(side=side, y=round(center, 2), loc=2)


def adjust(g, col, text, seq, geometry=None):
    """输入 reading.recognize 的原始结果。没有高质量版式依据时原样返回。"""
    from reading import parsed
    if not seq or not text or not all(x.vl for x in seq):
        return seq
    # 此栏内有换卷点。reading.order 以原始 CTC 半行及纵坐标划分两卷。
    if INDEX[g]['k'] == 'bj-046' and INDEX[g]['p'] == 5 and col == 4:
        return seq
    geometry = _cached(g) if geometry is None else geometry
    blocks = geometry.get(str(col))
    if not blocks:
        return seq
    lines = [s for s in map(parsed, text.splitlines()) if s]
    if ''.join(lines) != ''.join(x.ch for x in seq):
        return seq
    out = list(seq)
    # 一栏只有短标题时，它可能位于上半部，无法由文本相对长度推算。
    if len(lines) == 1 and blocks[0][0] == 'm' and (
            len(blocks) == 1 or (col == 2 and INDEX[g]['p'] == 1 and blocks[1][1] > 75)):
        _, a, b = blocks[0]
        if 3.0 < (b-a)/len(seq) < 8.2:
            _set(out, 0, len(seq), blocks[0])
        return out
    matches = list(_match(blocks, seq, lines))
    for k, lo, hi in matches:
        _set(out, lo, hi, blocks[k])
    # 两个明确的标题中间，或末标题之后，若仅有右、左各一行短注，可由墨迹定行。
    anchors = matches + [(len(blocks),len(seq),len(seq))]
    boundaries = {sum(map(len, lines[:i])) for i in range(1, len(lines))}
    for (k, _, lo), (n, hi, _) in zip(anchors, anchors[1:]):
        if n != k+3 or not 2 <= hi-lo <= 10:
            continue
        pair = blocks[k+1:n]
        if [piece[0] for piece in pair] != ['r','l']:
            continue
        split = [i for i in boundaries if lo<i<hi]
        if len(split) != 1:
            continue
        mid = split[0]
        chunks = [(lo, mid, pair[0]), (mid, hi, pair[1])]
        if all(2.1 <= (b-a)/(j-i) <= 5.0 for i, j, (_, a, b) in chunks):
            for i, j, block in chunks:
                _set(out, i, j, block)
    return out


def _scan(k):
    import cv2
    cv2.setNumThreads(1)
    count = 0
    for g in VOLS[k]:
        if INDEX[g]['type'] != '正文':
            continue
        path = DIR / f'{g}.json'
        if not path.exists():
            write(path, measure(g))
        count += 1
    return k, count


def build(volumes, workers=3):
    from concurrent.futures import ProcessPoolExecutor
    start, count = time.monotonic(), 0
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for i, (k, n) in enumerate(pool.map(_scan, volumes), 1):
            count += n
            print(f'{i}/{len(volumes)} {k} {count}页 {time.monotonic()-start:.1f}s', flush=True)


if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('volumes', nargs='*', help='卷名，如 xj-033')
    cli.add_argument('--all', action='store_true', help='所有正文卷')
    cli.add_argument('--workers', default=3, type=int, choices=range(1,5))
    args = cli.parse_args()
    volumes = list(dict.fromkeys(args.volumes + ([k for k in VOLS if '-' in k] if args.all else [])))
    if not volumes or any(k not in VOLS or '-' not in k for k in volumes):
        cli.error('请指定有效卷名或 --all')
    build(volumes, args.workers)
