"""仅对现有单字异读做离线遮字试验。准备与推断可分别在两个 Python 环境执行。"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "运行缓存/古汉语遮字模型"
TEMP = ROOT / "运行缓存/逐页校对/中档复核"
CASES = TEMP / "遮字输入.json"
RESULT = TEMP / "语境.json"


def prepare():
    from build import INDEX, read, pathpage, write, parsed, clean, units, revision, pathmeta
    u = units()
    assert all(read(pathmeta(k))['key']['vols'][k] == revision(unit) for k, unit in u.items())
    rows = {}
    for g in INDEX:
        for x in read(pathpage(g))["issues"]:
            if x["tier"] != "main" or x["confidence"] != "中":
                continue
            old = u[x["k"]][4][x["a"]:x["b"]]
            new = x["o"]
            if len(old) != 1 or len(new) != 1 or new in "丨亅":
                continue
            left, right = parsed(x["before"]), parsed(x["after"])
            if min(len(left), len(right)) < 3:
                continue
            case = [left, right, old, new]
            rows[x["id"]] = [case, [clean(s) for s in case]]
    write(CASES, rows)
    print(len(rows), "处，原字上下文与归一上下文各测一次")


def parallels():
    """只取别卷同页稿文与 GPT 原读都出现的连续短语，记录出处，避免本处自证。"""
    from build import INDEX, read, pathpage, write, parsed, keytext, units, revision, pathmeta
    u = units()
    assert all(read(pathmeta(k))['key']['vols'][k] == revision(unit) for k, unit in u.items())
    pending, forms = {}, {}
    for g in INDEX:
        for x in read(pathpage(g))["issues"]:
            if x["tier"] != "main" or x["confidence"] != "中" or x["kind"] != "版本待核":
                continue
            old = u[x["k"]][4][x["a"]:x["b"]]
            if len(old) != 1 or len(x["o"]) != 1:
                continue
            left = parsed(x["before"].split("\n")[-1])
            right = parsed(x["after"].split("\n")[0])
            patterns = []
            for size in (6,5,4):
                for start in sorted(range(size), key=lambda n: abs(n*2-size+1)):
                    end = size-start-1
                    if start>len(left) or end>len(right):
                        continue
                    pair = [left[len(left)-start:] + c + right[:end] for c in (old, x["o"])]
                    a,b = map(keytext, pair)
                    if a != b:
                        patterns.append((a,b,pair))
                        forms.setdefault(a, set())
                        forms.setdefault(b, set())
            pending[x["id"]] = (x['k'], g, patterns)
    for g in INDEX:
        pg = read(pathpage(g))
        if pg.get("gpt",{}).get("mode") != "GPT 对照":
            continue
        # 不用错简页混入他卷的稿文。标题与行间也不跨行拼词。
        text = "|".join(keytext(parsed(line)) for k,a,b in pg['parts'] if k == pg['k']
                        for line in u[k][4][a:b].splitlines())
        direct = keytext("".join(parsed(pg["gpt"]["cols"][str(i)]) for i in range(1,15)))
        for n in (4,5,6):
            for i in range(len(text)-n+1):
                phrase = text[i:i+n]
                if phrase in forms and phrase in direct:
                    forms[phrase].add(g)
    result = {}
    for ident, (k,g,patterns) in pending.items():
        hits = [None,None]
        for a,b,pair in patterns:
            for j,s in enumerate((a,b)):
                if not hits[j]:
                    others = sorted(h for h in forms[s] if h!=g and INDEX[h]['k'] != k)
                    if others:
                        hits[j] = [pair[j], others[0], len(others)]
        if any(hits):
            result[ident] = hits
    write(TEMP/"别卷同文.json", result)
    print(len(result), "处另卷同文")


def predict():
    import torch
    from transformers import AutoModelForMaskedLM
    rows = json.loads(CASES.read_bytes())
    ids = {w:i for i,w in enumerate((MODEL/"vocab.txt").read_text("utf8").splitlines())}
    assert torch.cuda.is_available()
    print(torch.cuda.get_device_name(), flush=True)
    model = AutoModelForMaskedLM.from_pretrained(str(MODEL), dtype=torch.float16,
                                                  local_files_only=True).to("cuda").eval()
    cases = {}
    for pair in rows.values():
        for left, right, old, new in pair:
            if old == new or old not in ids or new not in ids:
                continue
            cases[tuple([left, right, old, new])] = None
    items = list(cases)
    print(len(items), "个不同的遮字输入", flush=True)
    with torch.inference_mode():
        for a in range(0, len(items), 96):
            batch = items[a:a+96]
            inputs, pos, candidates = [], [], []
            for left, right, old, new in batch:
                row = [ids["[CLS]"], *[ids.get(c, ids["[UNK]"]) for c in left], ids["[MASK]"],
                       *[ids.get(c, ids["[UNK]"]) for c in right], ids["[SEP]"]]
                inputs.append(row + [ids["[PAD]"]] * (27-len(row)))
                pos.append(len(left)+1)
                candidates.append([ids[old], ids[new]])
            x = torch.tensor(inputs, device="cuda")
            hidden = model.roberta(input_ids=x, attention_mask=x.ne(ids["[PAD]"])).last_hidden_state
            logits = model.lm_head(hidden[range(len(batch)), pos]).float()
            scores = logits.log_softmax(-1).gather(1, torch.tensor(candidates, device="cuda"))
            for pair, values in zip(batch, scores.tolist()):
                cases[pair] = [round(s, 3) for s in values]
    out = {k: [cases.get(tuple(t)) for t in pair] for k, pair in rows.items()}
    tmp = RESULT.with_suffix(".tmp")
    tmp.write_text(json.dumps(out, separators=(",",":")), "utf8")
    tmp.replace(RESULT)
    print("两种上下文均可比较", sum(all(pair) for pair in out.values()))


if __name__ == "__main__":
    if sys.argv[1:] == ["--prepare"]:
        prepare()
    elif sys.argv[1:] == ["--cuda"]:
        predict()
    elif sys.argv[1:] == ["--parallels"]:
        parallels()
    else:
        raise SystemExit("请选择 --prepare、--cuda 或 --parallels")
