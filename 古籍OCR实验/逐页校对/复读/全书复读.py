"""从按卷 PDF 的嵌入图逐栏独立复读。无需点校稿，旧结果只读，支持中断续跑。"""
import argparse
import csv
import json
import os
import sys
import time
from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / '运行缓存'
BOOK = ROOT.parent / '中华再造善本_合璧事类备要'
OUT = CACHE / '逐页校对/复读'
TEXT = OUT / '卷'
IMAGE = ROOT / '结果/全书防字核验/影印'
DEFAULT = ['xj-033', 'qj-007', 'xj-049', 'wj-035', 'hj-009', 'qj-054']
SKIP = {('wj-035', 10), ('wj-035', 11), ('wj-066', 8)}


def read(path):
    return json.loads(path.read_bytes()) if path.exists() else {}


def save(path, payload):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True), encoding='utf8')
    for attempt in range(10):
        try:
            return tmp.replace(path)
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(.1)


def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as source:
        yield from csv.DictReader(source)


def pages():
    kinds = {int(r['seq_global']): r['kind'] for r in rows(BOOK / '_analysis/pages_all.csv')}
    volumes = {}
    for info in rows(BOOK / '02_影印/按卷_v6/卷表_切分清单.csv'):
        k = info['文件'][:-4]
        g = int(info['起始G页'])
        volumes[k] = [p for p in range(1, int(info['页数']) + 1)
                      if (k, p) not in SKIP and kinds[g + p - 1] == 'page']
    return volumes


def sources():
    for name in ['全书防', '全书PUA']:
        for f in (CACHE / name / 'PDF复读/VL18').glob('*.json'):
            key = f.stem.split('_')
            if len(key) == 3:
                yield name, key[0], int(key[1]), int(key[2]), f
    for d in (CACHE / '跨卷').glob('??-???/1.8校栏'):
        for f in d.glob('p??-c??.json'):
            yield '跨卷校栏', d.parent.name, int(f.stem[1:3]), int(f.stem[-2:]), f
    for f in (ROOT / '结果/卷三十三复验/VL1.8/模型1.8/原始分栏').glob('p??-c??.json'):
        yield '卷三十三', 'xj-033', int(f.stem[1:3]), int(f.stem[-2:]), f


def seed(volumes):
    TEXT.mkdir(parents=True, exist_ok=True)
    texts = {k: read(TEXT / (k + '.json')) for k in volumes}
    previous = read(OUT / '复用来源.json')
    if previous and all(k in texts and set(keys).issubset(texts[k]) for k, keys in previous.items()):
        print('缓存续跑，已有', sum(map(len, texts.values())), '栏')
        return texts
    provenance = defaultdict(dict)
    counts = Counter()
    for src, k, p, c, f in sources():
        key = f'{p:02}_{c:02}'
        if p not in volumes.get(k, ()) or not 1 <= c <= 14 or key in provenance[k]:
            continue
        data = read(f)
        if data.get('model') not in ('1.8', 'PaddleOCR-VL-1.8') or not data.get('text', '').strip():
            continue
        texts[k].setdefault(key, data['text'])
        if texts[k][key] == data['text']:
            provenance[k][key] = src
            counts[src] += 1
    for k in volumes:
        save(TEXT / (k + '.json'), texts[k])
    save(OUT / '复用来源.json', provenance)
    print('可用旧缓存', dict(counts), '累计', sum(map(len, texts.values())), '正文页', sum(map(len, volumes.values())))
    return texts


def prepared(k, p, frame, missing):
    jpg = IMAGE / k / f'{p}.jpg'
    im = cv2.imdecode(np.frombuffer(jpg.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    if im.shape[0] != 1536:
        im = cv2.resize(im, (2006, 1536))
    mask = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY) < 143
    top, bot, fs = frame
    top += 5
    bot -= 5
    ff = {j: refine(mask, fs[j], top, bot) for j in {(c - 1) // 7 for c in missing}}
    items, blanks = [], []
    for c in sorted(missing):
        side, n = divmod(c - 1, 7)
        col = crop_column(im, ff[side], n, top, bot)
        key = f'{p:02}_{c:02}'
        gray = cv2.cvtColor(col, cv2.COLOR_BGR2GRAY)
        # 中间线不能单独算正文，只有一字的题头也应保留。
        side_pad = max(4, round(.08 * col.shape[1]))
        inner = gray[8:-8, side_pad:-side_pad] < 143
        if (inner.sum(axis=1) >= 6).sum() < 12:
            blanks.append(key)
        else:
            items.append((key, Image.fromarray(cv2.cvtColor(col, cv2.COLOR_BGR2RGB))))
    return k, items, blanks


def jobs(volumes, texts, done, empty):
    for k, ps in volumes.items():
        if k in done:
            continue
        frames = read(CACHE / '全书防' / (k + '.frame'))
        for p in ps:
            missing = [c for c in range(1, 15) if f'{p:02}_{c:02}' not in texts[k]
                       and f'{p:02}_{c:02}' not in empty.get(k, [])]
            if missing:
                yield k, p, frames[p - 1], missing
        yield k, None, None, None


def stream(queue):
    futures = deque()
    with ThreadPoolExecutor(3) as workers:
        for job in queue:
            if job[1] is None:
                futures.append(job[0])
            else:
                futures.append(workers.submit(prepared, *job))
            if len(futures) >= 14:
                head = futures.popleft()
                yield (head, None, None) if isinstance(head, str) else head.result()
        for head in futures:
            yield (head, None, None) if isinstance(head, str) else head.result()


def infer(volumes, texts, size):
    import torch
    from transformers import AutoModelForImageTextToText, AutoProcessor
    from PIL import Image as PILImage
    sys.path.insert(0, str(ROOT))
    sys.path.append(str(ROOT.parent / '.venv/Lib/site-packages'))
    global cv2, np, Image, refine, crop_column
    import cv2
    import numpy as np
    from 版框 import crop_column
    from 通用校栏 import refine
    Image = PILImage
    cv2.setNumThreads(1)
    torch.set_num_threads(4)
    print('GPU', torch.cuda.get_device_name())
    weights = str(CACHE / 'PaddleOCR-VL-1.8')
    model = AutoModelForImageTextToText.from_pretrained(
        weights, dtype=torch.bfloat16, local_files_only=True, use_kernels=False).eval().to('cuda')
    proc = AutoProcessor.from_pretrained(weights, local_files_only=True)
    proc.tokenizer.padding_side = 'left'
    prompt = proc.apply_chat_template(
        [dict(role='user', content=[dict(type='image'), dict(type='text', text='OCR:')])],
        tokenize=False, add_generation_prompt=True)

    @torch.inference_mode()
    def readbatch(images):
        inputs = proc(text=[prompt]*len(images), images=images, padding=True, return_tensors='pt').to(model.device)
        ids = model.generate(**inputs, max_new_tokens=84, do_sample=False, use_cache=True)
        return proc.tokenizer.batch_decode(ids[:, inputs['input_ids'].shape[-1]:].tolist(), skip_special_tokens=True)

    empty = read(OUT / '空栏.json')
    done = read(OUT / '已完成.json')
    done = {k: n for k, n in done.items() if k in volumes and len(texts[k]) == n
            and n + len(empty.get(k, [])) == 14 * len(volumes[k])}
    pending = deque()
    begin = time.monotonic()
    seen = 0
    total = sum(len(q) * 14 - len(texts[k]) - len(empty.get(k, [])) for k, q in volumes.items())
    print('待处理上限', total)

    def flush():
        nonlocal size, seen
        while True:
            batch = list(pending)[:size]
            try:
                results = readbatch([x[2] for x in batch])
                break
            except torch.cuda.OutOfMemoryError:
                if size <= 2:
                    raise
                size //= 2
                torch.cuda.empty_cache()
                print('显存不足，减批至', size)
        touched = set()
        for result in results:
            k, key, _ = pending.popleft()
            texts[k][key] = result
            touched.add(k)
        for k in touched:
            save(TEXT / (k + '.json'), texts[k])
        # Win32 下长卷批次尺寸不一，分配器会留下大量闲置分块。避免显存挤到共享内存。
        if torch.cuda.memory_reserved() > 6.5 * (2**30):
            torch.cuda.empty_cache()
        seen += len(results)
        elapsed = time.monotonic() - begin
        print(f'{seen}/{total} {elapsed:.1f}s {seen / elapsed:.2f}栏/s '
              f'{torch.cuda.max_memory_allocated()/2**30:.2f}GiB {batch[0][0]} {batch[0][1]} '
              f'{max(map(len,results))} {results[0][:50]!r}')

    for k, items, blanks in stream(jobs(volumes, texts, done, empty)):
        if items is None:
            while pending:
                flush()
            assert len(texts[k]) + len(empty.get(k, [])) == len(volumes[k]) * 14, k
            save(OUT / '空栏.json', empty)
            save(TEXT / (k + '.json'), texts[k])
            done[k] = len(texts[k])
            save(OUT / '已完成.json', done)
            print('已完成', k, len(texts[k]), f'{len(done)}/{len(volumes)}')
            continue
        if blanks:
            total -= len(blanks)
            empty.setdefault(k, []).extend(blanks)
        pending.extend((k, key, image) for key, image in items)
        while len(pending) >= size:
            flush()
    print('全书完成', sum(done.values()), '栏')


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('--batch', default=64, type=int)
    cli.add_argument('--seed', action='store_true', help='仅汇入旧结果')
    cli.add_argument('--first', default=DEFAULT, nargs='*')
    args = cli.parse_args()
    if args.batch < 1:
        cli.error('--batch 必须为正数')
    volumes = pages()
    volumes = {k: volumes[k] for k in [*args.first, *volumes]}
    OUT.mkdir(parents=True, exist_ok=True)
    # 防止重启脚本与后台运行的另一批同时写入，同一份缓存只允许一位写者。
    with (OUT / '复读.lock').open('a+b') as lock:
        lock.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            cli.error('已有复读任务正在写入，请使用进度.py 查看进度')
        texts = seed(volumes)
        if args.seed:
            return
        done, empty = read(OUT / '已完成.json'), read(OUT / '空栏.json')
        if all(done.get(k) == len(texts[k]) and len(texts[k]) + len(empty.get(k, [])) == len(ps)*14
               for k, ps in volumes.items()):
            print('各卷均已完成')
            return
        infer(volumes, texts, args.batch)


if __name__ == '__main__':
    main()
