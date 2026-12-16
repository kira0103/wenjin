"""核验页间只做跳转，判读保留在各自卷下。"""
import os
import json
import re
from pathlib import Path
from html import escape

ROOT=Path(__file__).resolve().parent/"结果"
OUT=ROOT/"跨卷复测"
INDEX=OUT/"跨卷对照.html"
SAMPLE=ROOT/"卷三十三复验/P0优化/人工判读复测.html"
DIRECT=ROOT/"卷三十三复验/人工核验/逐条核验.html"


def link(path,target):
    return escape(os.path.relpath(path,target.parent).replace(os.sep,"/"))


def attach(html,target,volume="xj-033"):
    manifest=OUT/"抽样.json"
    if not manifest.exists():return html
    vols=json.loads(manifest.read_bytes())["volumes"]
    choices=[("xj-033","续集第三十三卷 · 样本",SAMPLE)]
    for v in vols:
        k=Path(v["pdf"]).stem
        dest=OUT/k
        if target.parent.parent!=OUT and (dest/"通用P0/冻结识别.json").exists():
            dest=dest/"通用P0"
            if target.parent.name!="通用P0" and (dest.parent/"通用P1/冻结识别.json").exists():
                dest=dest.parent/"通用P1"
        choices.append((k,v["title"],dest/"逐条核验.html"))
    options="".join(f'<option value="{link(p,target)}"{" selected" if k==volume else ""}>{escape(title)}</option>'
                    for k,title,p in choices)
    nav=f'''<div id="volumeNav" style="display:flex;flex-wrap:wrap;align-items:center;gap:20px;margin:0 0 18px;font:15px/1.5 Microsoft YaHei,sans-serif">
<label>选择卷　<select id="volume" style="padding:6px 12px;font:inherit;border:1px solid #aaa89c;background:#fffefa;color:#282720;border-radius:4px" onchange="location.href=this.value">{options}</select></label>
<a style="color:#783c2f;text-underline-offset:4px" href="{link(INDEX,target)}">三卷独立评分</a></div><!-- volumeEnd -->'''
    links=[]
    if (OUT/volume/"通用P0/冻结识别.json").exists():
        if target.parent.name=="通用P0":
            links.append((OUT/volume/"逐条核验.html","查看首轮及原判读"))
        else:
            links.append((OUT/volume/"通用P0/逐条核验.html","切换到通用 P0"))
    if any((OUT/Path(v["pdf"]).stem/"通用P0/冻结识别.json").exists() for v in vols):
        links.append((OUT/"通用P0复测.html","P0 修复前后"))
    if (OUT/volume/"通用P1/冻结识别.json").exists():
        if target.parent.name!="通用P1":
            links.append((OUT/volume/"通用P1/逐条核验.html","切换到通用 P1"))
        links.append((OUT/"通用P1复测.html","P1 分轮复测"))
    nav=nav.replace("</div><!-- volumeEnd -->",''.join(f'<a href="{link(p,target)}">{s}</a>' for p,s in links)+"</div><!-- volumeEnd -->")
    html=re.sub(r'<div id="volumeNav".*?<!-- volumeEnd -->','',html,count=1,flags=re.S)
    assert "<header>" in html
    return html.replace("<header>",nav+"<header>",1)


def update_links():
    for target in (SAMPLE,DIRECT):
        if target.exists():
            html=target.read_text(encoding="utf8")
            result=attach(html,target)
            if html!=result:
                temp=target.with_suffix(".html.tmp")
                temp.write_text(result,encoding="utf8")
                temp.replace(target)
