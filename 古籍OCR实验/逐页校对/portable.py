"""随仓库分发的逐条核验快照。只用 Python 标准库，无需读取工作台。"""
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import gzip
import json
import re
import zipfile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "结果/全书逐页校对"
BASE = OUT / "跨机资料"


@lru_cache(maxsize=1)
def snapshot():
    with gzip.open(BASE / "核验.json.gz", "rt", encoding="utf8") as f:
        data = json.load(f)
    if data["schema"] != 1 or not data["catalog"]["portable"]:
        raise ValueError("跨机资料版本不匹配，请重新拉取。")
    return data


@lru_cache(maxsize=1)
def gallery():
    data = json.loads((BASE/"图录.json").read_bytes())
    keys = {r[1] for r in snapshot()["visual"]["rows"]}
    if data["schema"] != 1 or set(data["images"]) != keys:
        raise ValueError("核验条目和图录版本不一致，请重新拉取。")
    return data


def page(g):
    pg = snapshot()["pages"][str(g)]
    docs = {k:dict(d, text=" "*d["offset"]+d["text"]) for k,d in pg["docs"].items()}
    return dict(pg, docs=docs)


def full_path(pg):
    if pg["k"] in ("intro","end"):
        return ROOT/"运行缓存/逐页校对/卷首/原页"/(str(pg["g"])+".jpg")
    return ROOT/"结果/全书防字核验/影印"/pg["k"]/(str(pg["p"])+".jpg")


@lru_cache(maxsize=64)
def _matches(file, stamp, digest):
    return sha256(file.read_bytes()).hexdigest()==digest


def has_full(pg):
    file=full_path(pg)
    return file.is_file() and _matches(file,file.stat().st_mtime_ns,gallery()["sources"].get(str(pg["g"])))


def for_display(g):
    pg=page(g)
    pg["partial"]=not has_full(pg)
    pg["crops"]={}
    for item in pg["issues"]:
        info=gallery()["images"][item["id"]]
        if info["g"]!=g:
            raise ValueError("影印局部与当前页不符。")
        pg["crops"][item["id"]]={"rect":info["rect"], "prev":info.get("prev")}
    return pg


def crop(ident, prev=False):
    info=gallery()["images"].get(ident)
    if not info or (prev and not info.get("prev")) or not re.fullmatch(r"局部[0-9]+\.zip",info["pack"]):
        raise ValueError("找不到该处影印。")
    with zipfile.ZipFile(BASE/info["pack"]) as z:
        raw=z.read(ident+("-prev" if prev else "")+".webp")
    if not prev and sha256(raw).hexdigest()!=info["sha256"]:
        raise ValueError("图片校验失败，请重新拉取。")
    return raw
