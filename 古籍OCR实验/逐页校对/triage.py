"""首轮优先组中档的再判断。保留原识读、置信度、稿文、分组和判读键。"""
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import json, re
import build
from source import CACHE, HERE, INDEX, read, write, pua, group

FOLDER = CACHE / "中档复核"
LABELS = {"change":"建议改", "check":"需复核", "keep":"可保留", "variant":"版本异读"}
# 只匹配整个单字对。禁止把本表用于 OCR 对齐或全文替换。
FORMS = set("""
諌諫 𨽻隸 宻密 鳯鳳 亷廉 徴徵 専專 熈熙 𤓰瓜 晩晚 従從 扵於 荘莊 靣面 觧解 凖準
噐器 庻庶 聼聽 羙美 輙輒 冝宜 纎纖 雁鴈 戯戲 隣鄰 聨聯 騐驗 碁棋 羮羹 曵曳 冩寫
囬回 蘓蘇 捜搜 飬養 闗關 譲讓 冐冒 綘絳 畱留 鐡鐵 浄淨 穂穗 栢柏 刄刃 吿告 濶闊
渇渴 慿憑 廵巡 簮簪 桞柳 縦縱 夘卯 罸罰 讐讎 圎圓 覊羈 塜塚 娯娛 撃擊 恠怪 徤健
鎻鎖 聮聯 涙淚 繋繫 纒纏 軄職 勅敕 棃梨 抜拔 仭仞 氷冰 聦聰 虗虛 朢望 戸戶 賔賓
痩瘦 圏圈 爼俎 薫薰 遟遲 屛屏 頥頤 濳潛 倶俱 夣夢 鵞鵝 鑚鑽 尭堯 覔覓 潄漱 莭節
纉纘 彚彙 塲場 畆畝 戱戲 効效 穪稱 吴吳 侄姪 檐簷 妝粧 隐隱 暖煖 皷鼓 繞遶 痹痺
焰燄 稳穩 聽听 仿倣 胭臙 慎愼 僣僭 塡填 姫姬 諡謚 廸迪 静靜 亜亞 咒呪
""".split())
DIGITS = set("零〇一二三四五六七八九十百千萬億廿卅壹貳參肆伍陸柒捌玖拾佰仟")
TITLES = ("太守","將軍","大夫","尚書","刺史","郎中","侍郎","字曰","諱","年號","元年","公曰","封為","為相")
INSPECTED = {}
for name in ("版本抽核", "文本抽核", "补充抽核"):
    notes = read(HERE / (name + ".json"))
    if INSPECTED.keys() & notes.keys():
        raise ValueError("原图核读有重复记录")
    INSPECTED.update(notes)

def load_evidence(name):
    f = FOLDER / (name+".json")
    return read(f) if f.is_file() else {}

LM = load_evidence("语境")
PARALLELS = load_evidence("别卷同文")

def _checksum(value):
    return sha256(json.dumps(value,ensure_ascii=False,separators=(",",":")).encode("utf8")).hexdigest()

# 缓存只存中档索引。稿件与 OCR 版本归入 sig，规则和旁证另行校验。
# 人工判读、GPT 复看及合入状态始终在索引之外读取。
POLICY = _checksum([sha256(Path(__file__).read_bytes()).hexdigest(),INSPECTED,LM,PARALLELS])

def medium(x):
    return x["tier"] == "main" and x["confidence"] == "中"

def proposed(x):
    if x.get("source") == "专项复核":
        m = re.search("「([^」]+)」",x["rec"])
        if m:
            return m[1]
    return x["o"]

def preference(pair, i, margin, loss):
    # 两次是同一语言模型的不同输入，只作语境提示，不是独立票数或识字准确率。
    return bool(pair and len(pair)==2 and all(pair) and
                all(v[i] >= -loss and v[i]-v[1-i] >= margin for v in pair))

def assess(x, old):
    ident, raw, kind = x["id"], x["o"], x["kind"]
    new = proposed(x)
    lm = LM.get(ident)
    hits = PARALLELS.get(ident) or [None,None]
    before, after = x["before"], x["after"]
    direct = x.get('direct')
    def result(action, method, reason):
        if action == 'change':
            assert new and new != old and not set(new) & set("丨亅□")
            rec = ("改为" if old else "补入") + "「" + new + "」"
        elif action == 'check':
            rec = "先核原页，暂不增删改字"
        elif action == 'variant':
            rec = "暂留稿文，原刻异读另记"
        else:
            rec = "保留原稿"
        return dict(action=action, method=method, reason=reason, suggestion=rec,
                    target=new, parallels=hits if any(hits) else None)
    if ident in INSPECTED:
        act, reason = INSPECTED[ident]
        return result({"改":"change","留":"keep","核":"check"}[act], "原图复看", reason)
    if x.get("source") == "卷首影印核读":
        if x["rec"].startswith("保留") or "依体例" in x["rec"]:
            return result("keep","卷首用字",x["why"])
        return result("check","卷首核读",x["why"])
    if kind=="防字":
        if raw in ("丨","亅") or "据题头" in x["rec"]:
            return result("check","竖划还原","先查大字题头及回指范围。竖划本身不作错字，也不直接写入正文。")
        if not direct or direct != new or "分歧" in x["why"]:
            return result("check","防字异读","专项、拟录字与 GPT 直读未完全互证。需看原栏笔画。")
        if x["loc"]!=2 or "估位" in x["why"]:
            return result("check","防字估位","拟字有识读支持，但框可能指到邻字，须核对上、下文。")
        if preference(lm,0,4,2):
            return result("check","语境冲突","识读指向拟字，语境更支持原稿的「防」。")
        return result("change","防字互证","专项核读有字位框，GPT 直读与拟录字相同。影印异写按专项拟字录入。")
    if kind=="私用区字" or any(pua(c) for c in old):
        if (kind=="私用区字" and x["loc"]==2 and direct==raw==new and
            "分歧" not in x["why"] and "估位" not in x["why"]):
            return result("change","编码互证","私用码的拟录字、专项影印读法和 GPT 直读逐字相同。仅建议转换编码。")
        return result("check","私用码核形","拟录码位和影印读法须分开核实，不能将形近的通行字直接写回。")
    if not old or not raw:
        return result("check","增删待核","核前后栏及题头。重文、漏读或串栏都可能造成假缺字，暂缓增删。")
    if len(old)!=1 or len(new)!=1 or set(raw+old)&set("丨亅□"):
        return result("check","整段核读","多字或占位符须连同上下文处理，不作逐字替换。")
    if old+new in FORMS or new+old in FORMS:
        return result("keep","字形差异","此单字对按字形差异处理。沿用稿本写法，保留原页读数供查。")
    if old=="貞" and new=="正" and after.startswith(("觀","元")):
        return result("keep","年号异写","稿中年号作「貞"+after[0]+"」，原刻的「正」另记。")
    if (old=='揚' and new=='楊' and after.startswith('州')):
        return result("keep","地名用字","地名沿用「揚州」，保留影印异读供校记。")
    if set(old+new) & DIGITS:
        return result("check","数字或专名","可能改变年代、数量或人名。需核原刻及引文，不能据词频定夺。")
    if kind!="版本待核":
        if old=='防' and x.get('source')=='GPT 直读' and x['loc']==2 and x.get('local') and x.get('ref') and (
            build.keytext(x['local'])==build.keytext(new)==build.keytext(x['ref'])) and not preference(lm,0,4,2):
            return result("change","防字参校","GPT 与本机识读及四库参校相合，有字位框。")
        if old+new in ('着著','著着'):
            return result("variant","着著用字","两字有通用处，也可能涉及人名或实义。依句义取舍，暂不统一。")
        return result("check","拟字待核","核实原刻、拟字及词义，避免将识读共误或版本差异当作错字。")
    if new=="虜" or old=="虜":
        return result("variant","称谓异文","涉及称谓差异，两本用字各自记录，暂不改正文。")
    risk = (before.endswith(("姓","字","諱","號","名曰","年號","刺史","太守")) or
            after.startswith(TITLES) or old+new in ("傅傳","傳傅","逄逢","逢逄","邱丘","丘邱","桓威","宏弘"))
    if risk:
        return result("check","疑涉专名","可能涉及专名、职官或避讳，先核人名与出处。")
    if hits[0] and hits[1]:
        return result("variant","两读均见","本书其他卷可找到两种读法，不能据出现次数决定取舍。")
    if (hits[0] and preference(lm,1,3,2.5)) or (hits[1] and preference(lm,0,3,2.5)):
        return result("check","语境冲突","别卷同文与上下文提示不一致，核对引书或上下文。")
    for i,act in enumerate(("keep","change")):
        if hits[i] and not hits[1-i] and preference(lm,i,4,1.5):
            return result(act,"别卷同文","另卷稿文与该页 GPT 直读均有下列同文，遮字检查也支持"+("原稿。" if i==0 else "影印读法。"))
    if preference(lm,0,5,1.5) and not hits[1]:
        return result("keep","稿文义顺","四库参校与现稿一致，两种上下文均明显偏向原稿。保留异读供查。")
    if preference(lm,1,7,.5) and not hits[0] and raw==x.get("local")==x.get("ctc") and not any(
            c in old+raw for c in "不非無有弗未否"):
        return result("change","影印与文义","GPT、整栏和小字行原字相同，遮字语境明显支持该字。四库仍作稿字，改前请看原刻。")
    if preference(lm,1,3,2.5) or (hits[1] and len(hits[1][0])>=5):
        return result("check","影印有旁证","语境或别卷同文偏向原刻，仍须排除形近误识和版本改写。")
    return result("variant","版本未决","稿与四库相合，影印识读不同。现有证据不足以定错，暂不改，异读可查。")

def annotate(pg, docs):
    for x in pg["issues"]:
        if medium(x):
            x["second"] = assess(x, docs[x["k"]][x["a"]:x["b"]])
            # G268 末栏「會沂泗」接两行小字，首轮题头估位落在上一行竖划。
            if x['id']=="ec0fdfdf7fda0d3d21c1d401-1" and pg['g']==268:
                x['boxes']=[[145,352,101,103]]
                for link in pg["links"]:
                    if link[:3]==[x["k"],x["a"],x["b"]]:
                        link[3:7]=x['boxes'][0]

@lru_cache(maxsize=400)
def volume_rows(folder, k, sig):
    root = Path(folder)
    cache = root/"中档索引"/(k+".json")
    stamp = [sig,POLICY]
    if cache.is_file():
        try:
            item = read(cache)
            rows = item["rows"]
            if isinstance(rows,list) and item["checksum"]==_checksum([stamp,rows]):
                return rows
        except (OSError,ValueError,KeyError,TypeError):
            pass
    docs = {key:read(root/"稿"/(key+".json"))["text"] for key in group(k) if key!=build.END}
    rows = []
    for key in group(k):
        for g in build.VOLS[key]:
            pg = read(root/"页"/f"{g}.json")
            if pg["sig"]!=sig:
                raise ValueError("本卷正在更新，请稍后再看中档复核。")
            for x in pg["issues"]:
                if not medium(x):
                    continue
                old = docs[x["k"]][x["a"]:x["b"]]
                item = assess(x, old)
                rows.append([g, x["id"], item["action"], old, item["target"], item["method"],
                             x["before"][-6:], x["after"][:6],x['k']])
    try:
        write(cache,dict(checksum=_checksum([stamp,rows]),rows=rows))
    except OSError:
        # 即使当前环境不能写索引，仍可查看重算结果。
        pass
    return rows

def overview():
    rows = []
    for k in build.VOLS:
        if k != group(k)[0]:
            continue
        with build.LOCK:
            f = build.pathmeta(k)
            if f.is_file():
                rows.extend(volume_rows(str(build.PAGES), k, read(f)["sig"]))
    return rows
