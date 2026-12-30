"""宋本卷首逐字对照。原页序号、栏次固定，稿文、版本及各处偏移随工作台更新。"""
from contextlib import closing
from functools import lru_cache
import json
from pathlib import Path
import re
import sqlite3
from tempfile import NamedTemporaryFile
import time

from PIL import Image
from opencc import OpenCC
from rapidfuzz.distance import Levenshtein


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PDF = ROOT.parent / "中华再造善本_合璧事类备要"
CACHE = ROOT / "运行缓存/逐页校对/卷首"
ORIGINAL = CACHE / "原页"
DB = ROOT.parent / ".local/portal-data-current/workspaces/5f802b4c0d5a4dea84d1f21e5fd9a251/library.sqlite"
UID = "113ae2a769b81a785b93c9f2"
PAGES = (*range(1, 133), 5150)

# 仅用于序、跋、总目的字形匹配。余/餘、云/雲、征/徵有义别，单列检查。
FOLD = str.maketrans("爲摉弔携托嵗賔舎歴寳刋覧敘敍輓", "為搜吊攜託歲賓舍歷寶刊覽叙叙挽")
HAN = re.compile(r"[㐀-鿿豈-﫿\U00020000-\U000323af\ue000-\uf8ff□]")


@lru_cache(maxsize=1)
def converter():
    return OpenCC("t2s")


@lru_cache(maxsize=4096)
def fold_char(ch):
    if ch in "余餘云雲征徵于於":
        return ch
    folded = converter().convert(ch)
    return folded if len(folded) == 1 else ch


def fold(s):
    # 旧稿曾为简体，逐字转换可保证返回串与原字符数一一对应。
    return "".join(map(fold_char, s.translate(FOLD)))


def write_file(target, data):
    target.parent.mkdir(exist_ok=True, parents=True)
    with NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        path = Path(tmp.name)
        tmp.write(data)
    try:
        for n in range(6):
            try:
                path.replace(target)
                return
            except PermissionError:
                if n == 5:
                    raise
                time.sleep(0.1)
    finally:
        path.unlink(missing_ok=True)


def ensure_jpegs():
    """取 PDF 内嵌 JPEG 的原字节，跳过已经存在的原页，不切栏或重新编码。"""
    for num, gs in [("01", PAGES[:-1]), ("08", PAGES[-1:])]:
        missing = [g for g in gs if not (ORIGINAL / f"{g}.jpg").is_file()]
        if not missing:
            continue
        import pymupdf
        with pymupdf.open(next(PDF.glob(f"*宋刻本{num}.pdf"))) as doc:
            for g in missing:
                page = doc[g - 1 if num == "01" else -1]
                images = page.get_images()
                if len(images) != 1:
                    raise ValueError(f"G{g} 原页结构改变，请检查 PDF 版本")
                img = doc.extract_image(images[0][0])
                if img["ext"] != "jpeg":
                    raise ValueError(f"G{g} 原图并非 JPEG")
                write_file(ORIGINAL / f"{g}.jpg", img["image"])


def description(g):
    if g in {1, 43, 84, 131}:
        return "封面", "书衣及书签，卷首点校稿无对应正文。"
    if g in {42, 83, 130, 5150}:
        return "封底", "册末书衣，卷首点校稿无对应正文。"
    if g in {41, 44, 82, 85, 129, 132}:
        return "空白页", "无正文，纸面透印不作本页文字。"
    if g == 2:
        return "影印说明", "影印本据中国国家图书馆藏宋刻本印制，另列原书版框尺寸。卷首点校稿无此页。"
    for last, title in [(32, "前集"), (33, "前集、后集"), (59, "后集"), (60, "后集、续集"),
                        (80, "续集"), (81, "续集、别集"), (108, "别集"),
                        (109, "别集、外集"), (128, "外集")]:
        if g <= last:
            return title + "分目", ("本页为各卷分目。当前卷首材料收录总目，未收逐卷分目。"
                                 "可查阅原页，未将各条与卷中正文或总目强行配对。")
    raise ValueError(f"G{g} 未分类")


def page_cells(g, layout):
    """依实测栏线和字距，从右向左读。总目每栏先上后下，集题、首尾题另定起点。"""
    cols, edges, h = layout["cols"], layout["edges"], layout["pitch"]
    gutter = len(cols) // 2 if g != 12 else len(cols)
    if len(edges) != len(cols) + (2 if g != 12 else 1):
        raise ValueError(f"G{g} 栏线和转写数量不符")
    for c, col in enumerate(cols):
        e = c + (c >= gutter)
        right, left = edges[e:e+2]
        for part, line in enumerate(col.split()):
            y = layout["lower" if part else "top"]
            if (g, c) in {(8, 0), (12, 7)}:
                y = 160
            elif line in ("後集", "續集", "別集", "外集"):
                y = 265
            for i, ch in enumerate(line):
                yield ch, g, [left, y + h*i, right-left, h]


def draft(text):
    """保留未经换行转换的 Python 索引。定位书前另收的四库提要及总目前的四库冠题。"""
    indices = [m.start() for m in HAN.finditer(text)]
    letters = fold("".join(text[i] for i in indices))
    extras = {}
    if "提要" in letters[:70]:
        head = re.search(r"总校官.{0,6}陆费墀", letters)
        if head:
            extras[3] = (0, indices[head.end()-1]+1)
        else:
            start = re.search(r"(?:古今)?合璧事类备要原?[序叙]类书之编", letters)
            if start:
                extras[3] = (0, indices[start.start()])
    crown = re.search("钦定四库全书(?=(?:古今)?合璧事类备要总目)", letters)
    if crown:
        extras[8] = (indices[crown.start()], indices[crown.end()-1]+1)
    offsets = [i for i in indices if not any(a <= i < b for a,b in extras.values())]
    return offsets, "".join(text[i] for i in offsets), extras


def verdict(g, before, after):
    """建议只在当前原文与识读组合吻合时生效。置信度是推荐动作的判断，非模型概率。"""
    if after == "余" and before == "餘":
        return "异文", "余", "影印作「余」，此处为第一人称自称。", "高"
    if before == "雲" and after == "云":
        return "异文", "云", "跋末「之助云」用作句尾语气词，原页无雨字头。", "高"
    if "□" in after:
        return "污损", "存疑，暂不补字", "「國戚」下字迹被墨覆盖。G19 分目由國戚門接親屬門，不宜据此另添门类。", "低"
    special = {
        (3, "辨", "辯"): ("异文", "保留「辨」，校记原字", "原字中部似言旁，字义可通。", "中"),
        (3, "原", "元"): ("异文", "校记宋本作「事物紀元」", "「事物紀」在右起第七栏末，下一栏起字为「元」。此处为书名，宜保留异文。", "高"),
        (3, "藝", "事"): ("异文", "校记此处作「事文類聚」", "第八栏作「曰事文類聚」，次栏另见「藝文類」。两处书名须一并复核。", "高"),
        (3, "事", "藝"): ("异文", "校记此处作「藝文類」", "第九栏「花谷」后作「藝文類出焉何」。与前一处书名合看，可能是有意校订。", "高"),
        (3, "聚", ""): ("疑衍", "保留补字并出校记", "第九栏「類」后直连「出」。如据书名补「聚」，宜说明底本脱字。", "中"),
        (4, "□", "耶"): ("缺字", "耶", "右起第三栏「不得其要」之后字左耳右阝，接「分門目」。", "高"),
        (4, "防", "抽"): ("异文", "抽", "右起第六栏「之抽繹」的第二字左扌右由，与后字连读为「抽繹」。", "高"),
        (5, "", "備"): ("疑脱", "校记「所」下有「備」", "末栏作「今之所備編正將」。可能是底本衍字，建议先记异文。", "高"),
        (6, "古今合璧事類備要跋", ""): ("编题", "保留并注明编补", "原序署名后直接接「記問之學」，无独立跋题。框示接续处。", "高"),
        (7, "郡人", ""): ("疑衍", "校记本作「新莆田守」", "上栏只有「云」，下一栏直接从「新」字起。若据他本补「郡人」，宜注明。", "高"),
        (9, "哀", "喪"): ("异文", "喪", "「國」下字可与左邻「喪紀」及 G31 分目「國喪」对读。", "中"),
        (11, "徵", "征"): ("异文", "征", "总目作「征役」，右半为「正」。如全书统一用「徵」，可依体例保留。", "中"),
        (12, "於", "于"): ("异文", "依体例保留或作「于」", "刊记「盛行于世」的「于」为原刻用字。", "中"),
        (12, "", "古今合璧事類備要總目終"): ("尾题", "按体例另录尾题", "刊记与尾题隔三空栏，属版式差异，可独立著录。", "高"),
    }
    if (g, before, after) in special:
        return special[g, before, after]
    if not after:
        return "疑衍", "核查是否保留", "影印未见对应字，框示接续位置。", "低"
    return "异文" if before else "疑脱", after, "对照卷首原页的逐栏识读，请复核框中字形。", "中"


def align(text, pages, layout):
    cells = [cell for g, page in layout.items() for cell in page_cells(g, page)]
    source = "".join(ch for ch, g, box in cells)
    offsets, target, extras = draft(text)
    t, s = fold(target), fold(source)
    if not target or Levenshtein.normalized_similarity(t, s) < .55:
        raise ValueError("卷首材料已经大幅改变，须重新确认可对应的篇目。")
    assignments = []

    # 单独处理序题，避免把「古今」「原」等编补书名拆成数个正文错误。
    title = re.match(r"(?:古今)?合璧事类备要原?[序叙]", t)
    if title and title.group() != fold(layout[3]["cols"][0]):
        start = offsets[0]
        if start and text[start-1] == "《" and "》" in text[start:offsets[title.end()-1]]:
            start -= 1
        pages[3]["issues"].append(dict(
            a=start, b=offsets[title.end()-1]+1, o=layout[3]["cols"][0],
            boxes=[box for ch,g,box in cells[:len(layout[3]["cols"][0])]],
            rec="按体例保留编题，另记原题", kind="编题", confidence="高",
            why="原页首栏作「合璧事類備要叙」。可按整理体例统一标题。"))

    for op, a, b, i, j in Levenshtein.opcodes(t, s):
        for k in range(a, b):
            # 脱衍不移动后续框。原稿独有的文字无确定字框，仅在差异卡标出邻字。
            ch, g, box = cells[min(i+k-a, len(cells)-1)] if i < j else cells[min(i, len(cells)-1)]
            assignments.append(g)
            if i < j:
                p = offsets[k]
                pages[g]["links"].append([p, p+1, *box, 1 if ch == "□" else 2])
        if op == "equal" or (title and a < title.end() and b <= title.end()):
            continue
        # 原页多出的字落在稿文下一字前。末尾的尾题接在刊记句号之后。
        left = offsets[a] if a < len(offsets) else len(text.rstrip())
        right = offsets[b-1]+1 if b > a else left
        if left and text[left-1] == "《" and "》" in text[left:right]:
            left -= 1
        g = cells[min(i, len(cells)-1)][1]
        around = cells[i:j] if i != j else cells[max(0, i-1):i+1]
        boxes = [box for _, n, box in around if n == g]
        before, after = target[a:b], source[i:j]
        kind, rec, why, confidence = verdict(g, before, after)
        pages[g]["issues"].append(dict(
            a=left, b=right, o=after, boxes=boxes, rec=rec, why=why,
            kind=kind, confidence=confidence))

    # 逐页正文从未清洗稿文截取。保留全部空白、标点和编补文字，且不将四库冠题划归前页。
    starts = {}
    for g, offset in zip(assignments, offsets):
        starts.setdefault(g, offset)

    def start_of_span(k):
        while k > 0 and (text[k-1].isspace() or text[k-1] in "「『《“‘〈（【"):
            k -= 1
        return k

    spans = [(g, start_of_span(extras.get(g, (offset,))[0])) for g, offset in starts.items()]
    spans[0] = (spans[0][0], 0)
    for index, (g, first) in enumerate(spans):
        end = spans[index+1][1] if index+1 < len(spans) else len(text)
        if g in extras:
            body = start_of_span(starts[g])
            if first < body:
                pages[g]["parts"].append([first, body])
                note = "《四库》提要" if g == 3 else "《四库》冠题"
                pages[g]["memo"] = f"稿首另收{note}，宋本无对应文字，此段不参与比对。" + pages[g]["memo"]
                first = body
        pages[g]["parts"].append([first, end])


def compare(text):
    layout = {int(k): v for k, v in json.loads((HERE/"原页识读.json").read_text("utf-8")).items()}
    pages = {}
    for g in PAGES:
        if g in layout:
            typ, memo = layout[g]["type"], layout[g]["memo"]
        else:
            typ, memo = description(g)
        with Image.open(ORIGINAL/f"{g}.jpg") as image:
            w, h = image.size
        pages[g] = dict(type=typ, memo=memo, w=w, h=h, parts=[], links=[], issues=[])
    align(text, pages, layout)
    return {str(g): p for g,p in pages.items()}


def build(uid: str, rev: int, text: str) -> dict:
    """传入工作台同一版的未清洗原文。写入并返回卷首.json，其中页码键为字符串。"""
    if uid != UID:
        raise ValueError("给定稿件并非卷首材料")
    ensure_jpegs()
    result = dict(uid=uid, rev=rev, text=text, pages=compare(text))
    write_file(CACHE/"卷首.json", json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode())
    return result


if __name__ == "__main__":
    with closing(sqlite3.connect(DB.as_uri()+"?mode=ro", uri=True)) as con:
        row = con.execute("SELECT id,revision,content FROM research_units WHERE id=?", (UID,)).fetchone()
    result = build(*row)
    cards = list(result["pages"].values())
    print(f"卷首 v{row[1]}，{len(cards)} 页，{sum(bool(p['parts']) for p in cards)} 页有对照稿，"
          f"{sum(len(p['issues']) for p in cards)} 处待核。")
