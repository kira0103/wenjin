"""只读检查复读进度、空栏、可能截断与整栏顺序。"""
from collections import Counter
import argparse
import json
import re
from statistics import mean
from 全书复读 import OUT, TEXT, CACHE, read, pages


def inspect(args):
    volumes = pages()
    done = read(OUT / '已完成.json')
    empty = read(OUT / '空栏.json')
    counts = Counter()
    counts['卷数'] = len(volumes)
    counts['完成卷'] = len(done)
    counts['正文页'] = sum(map(len, volumes.values()))
    counts['正文栏位'] = counts['正文页'] * 14
    counts['图像空栏'] = sum(map(len, empty.values()))
    counts['复用栏'] = sum(map(len, read(OUT / '复用来源.json').values()))
    risks = []
    order = Counter()
    scores = []
    if args.order:
        from rapidfuzz.fuzz import ratio
    for k, ps in volumes.items():
        data = read(TEXT / (k + '.json'))
        counts['已识别栏'] += len(data)
        if k in done:
            assert len(data) == done[k], k
            assert set(data).isdisjoint(empty.get(k, ())), k
            assert set(data).union(empty.get(k, ())) == {
                f'{p:02}_{c:02}' for p in ps for c in range(1, 15)}, k
        if args.order:
            ctc = read(CACHE / '全书防' / (k + '.ctc'))
        for key, text in data.items():
            p, c = map(int, key.split('_'))
            assert p in ps and 1 <= c <= 14, (k, key)
            raw = re.sub(r'\s+', '', text)
            if not raw:
                counts['模型读空'] += 1
                continue
            if len(raw) >= 68 or re.search(r'(.{2,8})\1{3}', raw):
                counts['过长或重复'] += 1
                risks.append((k, key, raw[-28:]))
            if args.order:
                i = ((p - 1) * 14 + c - 1) * 2
                right, left = ctc[i][0], ctc[i+1][0]
                if min(len(right), len(left)) < 8 or len(raw) < 18:
                    continue
                a, b = ratio(raw, right + left), ratio(raw, left + right)
                scores.append(a)
                if a > b + 5:
                    order['右左'] += 1
                elif b > a + 5:
                    order['左右'] += 1
                else:
                    order['未定'] += 1
    counts['待判栏位上限'] = counts['正文栏位'] - counts['图像空栏'] - counts['已识别栏']
    counts['有字栏'] = counts['已识别栏'] - counts['模型读空']
    log = OUT / '复读.log'
    if log.exists():
        matches = re.findall(r'(\d+)/(\d+) ([\d.]+)s ([\d.]+)栏/s \S+ (\S+) (\S+)', log.read_text('utf8', errors='replace'))
        if matches:
            _, _, _, speed, k, pos = matches[-1]
            counts['最近位置'] = k + '_' + pos
            counts['本次平均栏每秒'] = float(speed)
            counts['按当前速度剩余分钟'] = round(counts['待判栏位上限'] / max(float(speed), .01) / 60, 1)
    print(json.dumps(dict(counts), ensure_ascii=False, indent=2))
    if scores:
        print('纯小字及混排长栏的 CTC 粗对照，未校异体、未排除大小字。仅供查顺序，不能解释为准确率。')
        print(dict(order), '右左平均相似度', round(mean(scores), 1))
    if args.risks:
        print('需核页栏（过长或重复）')
        for item in risks:
            print(*item)


if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('--order', action='store_true')
    cli.add_argument('--risks', action='store_true')
    inspect(cli.parse_args())
