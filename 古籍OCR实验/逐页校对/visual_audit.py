"""复查 GPT 核图的原始结果。按冻结的 4,524 处核对，不调用模型或写入用户判读。

默认只在工作缓存生成风险.json、核验.json，队列进行中也可运行。
--export 在全量且结构、图片校验通过后另写两份带原页链接的 CSV。
--dry-run 只打印汇总。所有风险仅作复看提示，不自动改变 GPT 判断。
"""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import io
import json
import os
import re
import unicodedata

from PIL import Image
from source import CACHE, OUT, INDEX, group, image, write

WORK = CACHE / "GPT逐条核图"
TOTAL = 4524
ACTION = {"change": "建议改", "keep": "可保留", "check": "存疑"}
LEVELS = {"高", "中", "低"}
SIGNS = set("丨亅〃〻々〡〱〲〳〴〵|｜")
BLANKS = set("□�■▢▧？?")
NUM = set("零〇一二三四五六七八九十廿卅卌百千萬万億亿兩两壹貳贰叁肆伍柒捌玖拾佰仟")
NEG = set("不非無无弗毋勿莫否未罔靡")
ERA = re.compile("貞觀|正觀|貞元|正元|元祐|元豐|慶曆|靖康|建隆|建炎|紹興|淳熙|乾道|嘉祐|天聖|大中祥符")
UNCLEAR = re.compile("看不清|不清(?!楚地)|不辨|难辨|難辨|無法辨|无法辨|无法确认|無法確認|未定位|未找到|不確定|不确定")
REPEAT = re.compile("重文|疊字|叠字|重複|重复|復字|复字")
RESTORE = re.compile("題頭|题头|條頭|条头|題名|题名|大字|回指|承上|回填|還原|还原|復現|复现|省代")
VARIANT = re.compile("異體|异体|通假|通用|俗字|俗體|俗体|通行|繁簡|繁简|正體|正体|規範|规范|字形|編碼|编码|字表|對應|对应")
NAME = re.compile("年號|年号|干支|年款|紀年|纪年|避諱|避讳")
NEG_CHANGE = re.compile("不宜改|不應改|不应改|不必改|無需改|无需改|暫不改|暂不改|不建議改|不建议改|^保留原稿|^保留稿字")
POS_CHANGE = re.compile("(?:^|[。，、；：])(?:應改|应改|宜改|建議改|建议改|應補|应补|应删|應刪)")


def pua(s):
    return any(unicodedata.category(c) == "Co" for c in s)


def plain(s):
    return "".join(c for c in s if not c.isspace() and not unicodedata.category(c).startswith("P"))


def context(r):
    return (r["before"] + "〔" + r["old"] + "〕" + r["after"]).replace("\r", "").replace("\n", " ")


def risks(r, v):
    """只在有改动或证据矛盾时提醒敏感内容。未定项本来就是待查，避免重复报警。"""
    old, target, pic, why = r["old"], v["target"], v["reading"], v["why"]
    a, b = plain(old), plain(target)
    action, level = v["action"], v["level"]
    tags = []

    def flag(n, text):
        tags.append((n, text))

    uncertain = bool(BLANKS.intersection(pic) or UNCLEAR.search(why))
    if action != "check" and r["method"] in {"卷首核读","原图复看"} and pic and pic != r.get("ocr",pic):
        flag(1, "与前次核图实读不同")
    if action != "change":
        if target:
            flag(0, "未建议改却含拟字")
        if action == "keep":
            if POS_CHANGE.search(why):
                flag(0, "保留理由却建议改")
            if level == "低" or level == "高" and uncertain:
                flag(1, "保留证据偏弱")
            if pua(old) and not (VARIANT.search(why) or "私用" in why):
                flag(2, "私用码保留未说明编码")
            if not a and pic and pic == r["target"] and not (RESTORE.search(why) or REPEAT.search(why)):
                flag(1, "保留空位但读出候选")
    else:
        if not old and not target:
            flag(0, "空位没有拟补字")
        elif old == target:
            flag(0, "建议改与原稿相同")
        if pua(target) or (SIGNS | BLANKS).intersection(target):
            flag(0, "拟写入占位符或私用码")
        if target and (target != target.strip() or not b or re.search("[A-Za-z0-9]", target)):
            flag(0, "拟字含说明、空白或非正文")
        if NEG_CHANGE.search(why):
            flag(0, "改字理由却建议保留")
        if not b and a:
            flag(1, "删字")
            if pic and not BLANKS.intersection(pic) and plain(pic) == a:
                flag(0, "拟删字与图上实读相同")
            if plain(r["before"]).endswith(a) or plain(r["after"]).startswith(a):
                flag(1, "相邻复字勿误删")
        elif not a and b:
            flag(1, "增字")
        elif len(a) != len(b):
            flag(1, "改动字数")
        if old != a and [c for c in old if not plain(c)] != [c for c in target if not plain(c)]:
            flag(1, "跨标点或空格")
        if b and not pic:
            flag(0, "原处无字却拟录实字")
        if level == "低" or uncertain:
            flag(1, "改字证据偏弱")
        if pic and a == plain(pic) and a != b and not (RESTORE.search(why) or VARIANT.search(why)):
            flag(1, "原图与稿字同读仍改")
        if b and b != plain(pic) and b != plain(r["target"]) and not VARIANT.search(why):
            flag(1, "拟字异于原读和原候选")
        if r["loc"] == 0:
            flag(2, "仅有整栏定位")
        if r["method"] == "疑涉专名":
            flag(2, "专名待核")
        if pua(old):
            if target != r["target"]:
                flag(1, "私用码改录异于原候选")
            elif pic != target and not VARIANT.search(why):
                flag(2, "私用码异形映射")
        if r["method"] == "竖划还原" or SIGNS.intersection(pic) or b and REPEAT.search(why):
            if not (RESTORE.search(why) or REPEAT.search(why)):
                flag(1, "竖划还原未说明依据")
            elif target != r["target"]:
                flag(1, "复原异于原候选")
            else:
                flag(2, "复核重文或题头")
        if pic == "二" and a and (a == plain(r["before"])[-1:]) and not REPEAT.search(why):
            flag(1, "疑将重文读作二")
        if [c for c in a if c in NEG] != [c for c in b if c in NEG]:
            flag(1, "否定字变化")
        if [c for c in a if c in NUM] != [c for c in b if c in NUM]:
            flag(1, "数词变化")
        left, right = plain(r["before"])[-3:], plain(r["after"])[:4]
        era = lambda t: [m.group() for m in ERA.finditer(left+t+right)
                         if m.start() < len(left)+len(t) and m.end() > len(left)]
        if (era(a) != era(b) or NAME.search(why) or
                re.match("[零〇一二三四五六七八九十廿元]{0,3}年",right)):
            flag(1, "年号或纪年")
    return sorted(tags)


def load_json(path):
    return json.loads(path.read_bytes())


def baseline():
    with (OUT / "中档复核.csv").open("r", encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["复核意见"] == "需复核"]
    table = {r["本机原页"].rsplit("/", 1)[-1]: r for r in rows}
    if len(table) != TOTAL or len(table) != len(rows):
        raise ValueError("原中档复核表的需复核记录与本轮冻结范围不一致")
    return table


def case_error(r, ref):
    if r["g"] not in INDEX or r["k"] not in group(INDEX[r["g"]]["k"]):
        return "卷页对应不符"
    if (str(r["g"]), r["old"], r["target"], str(r["rev"]), r["kind"], context(r)) != (
            ref["全书页"], ref["点校稿"], ref["候选字（勿批量替换）"], ref["修订号"], ref["首轮类型"], ref["上下文"]):
        return "稿字、候选、卷页、修订号或上下文不符"
    if (r.get("title"),str(r.get("line")),r["method"]) != (ref["卷名"],ref["行号"],ref["主要依据"]):
        return "卷名、行号或原分组不符"
    if r["loc"] not in (0,1,2) or not r["boxes"] or any(
            len(b)!=4 or min(b[:2])<0 or min(b[2:])<=0 for b in r["boxes"]):
        return "原图框无效"


@lru_cache(maxsize=32)
def receipt(batch):
    if not isinstance(batch,str) or Path(batch).name != batch:
        raise ValueError("批次名无效")
    info = load_json(WORK/"回执"/(batch+".json"))
    if info["batch"] != batch or info.get("error") or not info.get("usage"):
        raise ValueError("缺少有效推断回执")
    if len(set(info["ids"])) != len(info["ids"]) or len(info["pictures"]) != len(info["ids"]):
        raise ValueError("送审图片与条目未一一对应")
    info["answers"] = json.loads(info["output"])
    if set(info["answers"])!={f"T{i+1}" for i in range(len(info["ids"]))}:
        raise ValueError("回执缺少对应图号或有多余图号")
    return info


@lru_cache(maxsize=1)
def source_pixels(g, digest):
    data = image(g).read_bytes()
    if sha256(data).hexdigest()!=digest:
        raise ValueError("核图原页摘要不符")
    with Image.open(io.BytesIO(data)) as im:
        return im.copy()


def result_error(r, v, pixels=False, second=False):
    if v["id"] != r["id"] or v["g"] != r["g"] or v["index"] != r["index"]:
        return "结果与原条目不匹配"
    if v["action"] not in ACTION or v["level"] not in LEVELS:
        return "建议或置信度不合格式"
    for key in ("reading","target","why","method","when","picture","sha256"):
        if not isinstance(v[key],str) or (not v[key].strip() and key not in ("reading","target")):
            return f"字段 {key} 不合格式"
    if not v.get("batch") and v.get("batch") != 0:
        return "缺少批次"
    if Path(v["picture"]).name != v["picture"]:
        return "图片名无效"
    entry = receipt(v["batch"])
    if entry.get("second",False)!=second:
        return "回执轮次不符"
    ordinal = entry["ids"].index(r["id"])
    picture = entry["pictures"][ordinal]
    if any(picture[field] != v[field] for field in ("picture","sha256","rect","point")):
        return "本条图片与实际发送的批次图片不一致"
    # 复用落盘时的纯转换，回放原始模型回答，确认条目未串用同一批次的邻图答案。
    from visual_run import save_case
    expected = save_case(r,entry["answers"][f"T{ordinal+1}"],picture,v["batch"])
    if any(v[k] != expected[k] for k in ("action","reading","target","why","method","level")):
        return "判读与批次回执中的对应回答不符"
    x,y,w,h = v["rect"]
    if min(x,y)<0 or min(w,h)<=0:
        return "送审图区域不合法"
    for a,b,d,e in r["boxes"]:
        if not (x<=a and y<=b and a+d<=x+w and b+e<=y+h):
            return "送审区域未覆盖原字框"
    left,top = (min(b[j] for b in r["boxes"]) for j in (0,1))
    right,bottom = (max(b[j]+b[j+2] for b in r["boxes"]) for j in (0,1))
    point = [round(((left+right)//2-x)*100/w),round(((top+bottom)//2-y)*100/h)]
    if point != v["point"]:
        return "送审图内定位点与原字框不匹配"
    data = (WORK / "原图局部" / v["picture"]).read_bytes()
    if sha256(data).hexdigest() != v["sha256"]:
        return "送审图片摘要不符"
    with Image.open(io.BytesIO(data)) as im:
        if im.size!=(w,h):
            return "图片尺寸与裁切范围不符"
        if pixels:
            page = source_pixels(r["g"],r["sourceSha"])
            if x+w>page.width or y+h>page.height or page.mode!=im.mode:
                return "原图裁切越界或颜色模式不符"
            if page.crop((x,y,x+w,y+h)).tobytes() != im.tobytes():
                return "送审图与原页存在像素差异"
        else:
            im.verify()


def audit(pixels=False):
    # 网页用本模块的 risks() 检查原始意见，在这里才导入最终仲裁逻辑。
    import visual_panel
    receipt.cache_clear()
    source_pixels.cache_clear()
    manifest = load_json(WORK / "清单.json")
    ref = baseline()
    by_id = {r["id"]:r for r in manifest}
    if len(by_id) != len(manifest) or by_id.keys()!=ref.keys():
        raise ValueError("清单与原需复核范围不同，或存在重复 ID")
    if {r["index"] for r in manifest} != set(range(1, TOTAL+1)):
        raise ValueError("清单序号不连续或重复")
    manifest.sort(key=lambda r:r["index"])
    found = {p.stem:p for p in (WORK/"结果").glob("*.json")}
    extra = {p.stem:p for p in (WORK/"再审").glob("*.json")}
    errors = [{"id":s,"error":"结果超出清单"} for s in found.keys()-by_id.keys()]
    errors.extend({"id":s,"error":"再审缺少首轮对应项"} for s in extra.keys()-found.keys())
    pending, checked = [], []
    mapping = defaultdict(set)
    for r in manifest:
        ident = r["id"]
        try:
            error = case_error(r,ref[ident])
            if error:
                raise ValueError(error)
            if ident not in found:
                pending.append(ident)
                continue
            first = load_json(found[ident])
            error = result_error(r,first,pixels)
            if error:
                raise ValueError(error)
            second = None
            if ident in extra:
                second = load_json(extra[ident])
                error = result_error(r,second,pixels,second=True)
                if error:
                    raise ValueError("再审"+error)
                if first["batch"]==second["batch"] or first["picture"]==second["picture"]:
                    raise ValueError("再审未使用新回执与图片")
                if second["rect"][2] < first["rect"][2]:
                    raise ValueError("再审图宽度小于首轮图")
            if hasattr(visual_panel,"finalize"):
                published = visual_panel.finalize(r,first,second)
            elif second is None:
                published = visual_panel.safety(r,first)
            else:
                raise ValueError("缺少网页再审仲裁函数")
            v = {**first,**published,"first":first,"second":second}
            tags = risks(r,first)
        except (OSError,ValueError,KeyError,TypeError,IndexError,AttributeError,SyntaxError) as ex:
            errors.append(dict(id=ident,g=r["g"],error=str(ex)))
            continue
        if first["action"]=="change" and pua(r["old"]):
            mapping[r["old"]].add(first["target"])
        checked.append((r,v,tags))
    flagged = []
    for r,v,tags in checked:
        first,second = v["first"],v["second"]
        if first["action"]=="change" and len(mapping.get(r["old"],()))>1:
            tags.append((1,"同一私用码有多个拟字"))
            tags.sort()
        if tags:
            flagged.append(dict(id=r["id"],g=r["g"],index=r["index"],priority="P"+str(tags[0][0]),
                                flags=[t[1] for t in tags],action=first["action"],level=first["level"],
                                old=r["old"],candidate=r["target"],target=first["target"],reading=first["reading"],
                                context=context(r),why=first["why"],url=ref[r["id"]]["本机原页"],
                                second_action=second and second["action"],final_action=v["action"],final_target=v["target"]))
    flagged.sort(key=lambda x:(x["priority"],x["index"]))
    rounds = [(v["first"],v["second"]) for _,v,_ in checked if v["second"]]
    summary = dict(when=datetime.now().astimezone().isoformat(timespec="seconds"),total=TOTAL,
                   done=len(checked),remaining=len(pending),invalid=len(errors),ready=len(checked)==TOTAL and not errors,
                   pixels=pixels,pages=len({r["g"] for r,v,tags in checked}),
                   batches=len({ans["batch"] for _,v,_ in checked for ans in (v["first"],v["second"]) if ans}),
                   rechecked=len(rounds),
                   disagreements=sum((a["action"],a["target"])!=(b["action"],b["target"]) for a,b in rounds),
                   raw_counts=Counter(v["first"]["action"] for r,v,tags in checked),
                   second_counts=Counter(s["action"] for _,s in rounds),
                   counts=Counter(v["action"] for r,v,tags in checked),
                   priority=Counter(x["priority"] for x in flagged),
                   flags=Counter(f for x in flagged for f in x["flags"]))
    return summary, errors, pending, checked, flagged, ref


def save_csv(filename, rows):
    path = OUT / filename
    tmp = path.with_name(path.name+f".{os.getpid()}.tmp")
    with tmp.open("w",encoding="utf-8-sig",newline="") as f:
        w = csv.writer(f)
        for row in rows:
            w.writerow(["'"+x if isinstance(x,str) and x.lstrip().startswith(("=","+","-","@")) else x for x in row])
    tmp.replace(path)


def export(checked, ref):
    rows = [["序号","最终意见","置信度","点校稿","影印实读","拟改字","操作","判读依据","说明","首轮复看级别","首轮复看提示",
             "稿本卷名","修订号","全书页","卷内页","右起栏","定位","行号","上下文","原候选","前轮分类","前轮依据",
             "本机原页","结果ID","首轮批次","首轮时间","首轮图SHA256","原稿私用码",
             "首轮实读","首轮拟字","首轮理由","再审批次","再审时间","再审图SHA256","再审实读","再审拟字","再审理由",
             "有无二次核图","首轮动作","再审动作"]]
    pairs = defaultdict(list)
    for r,v,tags in checked:
        ident,old,target = r["id"],r["old"],v["target"]
        source = ref[ident]
        first,second = v["first"],v["second"] or {}
        edit = v["action"]=="change"
        # 保留和存疑没有拟写入字，以前轮候选作并列展示，与核图页筛选一致。
        pair = (old, target if edit else r["target"])
        pairs[pair].append((r,v,tags))
        op = ("删除" if not target else "补入" if not old else "替换") if edit else "不改"
        rows.append([r["index"],ACTION[v["action"]],v["level"],old,v["reading"],target,op,v["method"],v["why"],
                     "P"+str(tags[0][0]) if tags else "","、".join(t[1] for t in tags),source["卷名"],r["rev"],r["g"],
                     INDEX[r["g"]]["p"],r.get("col") or "",["整栏","估位","字位"][r["loc"]],source["行号"],context(r),
                     r["target"],r["kind"],r["method"],source["本机原页"],ident,first["batch"],first["when"],first["sha256"],
                     "、".join(f"U+{ord(c):04X}" for c in old if pua(c)),
                     first["reading"],first["target"],first["why"],
                     *[second.get(key,"") for key in ("batch","when","sha256","reading","target","why")],
                     "有" if second else "无",ACTION[first["action"]],ACTION.get(second.get("action"),"")])
    grouped = [["点校稿","对照字（建议改用拟字，其余用原候选）","总处数","涉及稿卷数",*ACTION.values(),
                "P0","P1","P2","首处原页"]]
    for pair,items in sorted(pairs.items(),key=lambda x:-len(x[1])):
        counts = Counter(v["action"] for r,v,tags in items)
        flags = Counter(tags[0][0] for r,v,tags in items if tags)
        grouped.append([*pair,len(items),len({r["k"] for r,v,tags in items}),*[counts[a] for a in ACTION],
                        *[flags[i] for i in range(3)],ref[items[0][0]["id"]]["本机原页"]])
    if len(rows)!=TOTAL+1 or sum(r[2] for r in grouped[1:])!=TOTAL:
        raise ValueError("统计总数与清单不符")
    save_csv("GPT逐条核图.csv",rows)
    save_csv("GPT逐条核图按字对汇总.csv",grouped)
    print("已导出",len(rows)-1,"条，",len(grouped)-1,"组")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pixels",action="store_true",help="逐像素核对送审图与影印原页")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--dry-run",action="store_true",help="只显示统计，不写文件")
    modes.add_argument("--export",action="store_true",help="全量且无数据错误时另存两份 CSV")
    args = parser.parse_args()
    summary, errors, pending, checked, flagged, ref = audit(args.pixels)
    print(json.dumps(summary, ensure_ascii=False))
    if errors:
        print("前五个数据错误",errors[:5])
    if not args.dry_run:
        write(WORK/"风险.json",flagged)
        write(WORK/"核验.json",dict(**summary,errors=errors,pending=pending))
    if args.export:
        if not summary["ready"]:
            print("记录未齐或数据异常，跳过导出")
            return 1
        export(checked,ref)
    return int(bool(errors))


if __name__=="__main__":
    raise SystemExit(main())
