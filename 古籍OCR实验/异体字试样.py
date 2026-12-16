"""按犭、厶、月的结构绘制实验字形，限本字典私用码使用。需要 fontTools。"""
from pathlib import Path
from base64 import b64encode
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

out=Path(__file__).resolve().parent/"结果"/"异体字试样"
out.mkdir(parents=True,exist_ok=True)
glyph="uF398D"
fb=FontBuilder(1000,isTTF=True)
fb.setupGlyphOrder([".notdef",glyph])
fb.setupCharacterMap({0xF398D:glyph})
pen=TTGlyphPen(None)
def point(x,y):return (x,880-y)
def stroke(*path):
    pen.moveTo(point(*path[0]))
    for v in path[1:]:
        if len(v)==2:pen.lineTo(point(*v))
        else:pen.qCurveTo(point(*v[:2]),point(*v[2:]))
    pen.closePath()

# 犭
stroke((285,50),(364,103),(327,118),(220,259,39,361),(29,347),(202,214,285,50))
stroke((71,88),(243,206,296,434),(346,635,301,824),(282,909,190,925),(185,880,83,847),(88,830),(210,855,230,830),(270,767,253,549),(237,293,59,101))
stroke((236,324),(277,393),(192,554,32,669),(20,653),(155,513,236,324))
# 厶
stroke((625,39),(717,84),(676,103),(550,222,463,275),(828,247),(838,273),(439,329),(407,351),(366,271),(415,260),(554,146,625,39))
stroke((737,134),(895,196,934,293),(956,365,907,361),(885,358,865,305),(825,219,727,148))
# 月
stroke((456,367),(524,404),(507,640),(499,841,336,939),(322,925),(444,806,448,635))
stroke((483,395),(824,395),(853,359),(926,414),(890,435),(890,839),(893,917,793,942),(788,895,676,874),(677,855),(833,881,825,839),(825,424),(483,424))
stroke((486,536),(819,536),(819,565),(486,565))
stroke((484,682),(819,682),(819,712),(484,712))
fb.setupGlyf({".notdef":TTGlyphPen(None).glyph(),glyph:pen.glyph()})
fb.setupHorizontalMetrics({".notdef":(1000,0),glyph:(1000,20)})
fb.setupHorizontalHeader(ascent=880,descent=-120)
fb.setupNameTable({"familyName":"Wenjin Variant A02523","styleName":"Regular",
    "uniqueFontIdentifier":"WenjinVariantA02523-Regular-v1","fullName":"Wenjin Variant A02523 Regular",
    "psName":"WenjinVariantA02523-Regular","version":"Version 1.0"})
fb.setupOS2(sTypoAscender=880,sTypoDescender=-120,usWinAscent=880,usWinDescent=120)
fb.setupPost()
font=out/"WenjinVariant-A02523.ttf"
fb.save(font)
assert TTFont(font).getBestCmap()=={0xF398D:glyph}
html="""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>狷 · 异体字试样</title>
<style>
@font-face{font-family:WenjinVariant;src:url(data:font/ttf;base64,BASE64) format('truetype');unicode-range:U+F398D}
*{box-sizing:border-box}body{margin:0;background:#faf8f1;color:#302a21;font:16px/1.6 "Microsoft YaHei",sans-serif}
main{max-width:685px;margin:34px auto;padding:0 22px}header,section{display:flex;justify-content:space-between;align-items:baseline}header{border-bottom:2px solid #463a30;padding-bottom:14px;flex-wrap:wrap}
h1{font:600 24px SimSun,serif;margin:0}small,a{color:#765135;font-size:14px}
section{border-bottom:1px solid #c6bca8;padding:18px 0 20px;text-align:center}section div{flex:1}section div+div{border-left:1px solid #d5cebf}
span,textarea{font-family:WenjinVariant,SimSun,serif}span{display:block;font-size:clamp(54px,14vw,98px);line-height:1.4}
button{color:white;background:#723b2e;border:0;padding:9px 16px;border-radius:4px;font:inherit;cursor:pointer}
textarea{width:100%;font-size:31px;padding:10px;background:#fffefa;border:1px solid #bdb1a0;resize:vertical}
</style><main><header><h1>狷 · 异体字试样</h1><a href="https://dict.variants.moe.edu.tw/dictView.jsp?ID=27187">A02523-002 ↗</a></header>
<section><div><small>补绘字形　U+F398D</small><span id="sample">&#xF398D;者</span></div>
<div><small>通行字形　U+72F7</small><span>狷者</span></div></section>
<p><button id="copy">复制异体字</button>　<small id="note">可将字典里的原字粘贴到下方试读。</small></p>
<textarea aria-label="试读" rows="2">&#xF398D;者有所不為也。</textarea>
<p>本页内嵌了按「⿰犭䏍」结构补绘的单字字体。复制纯文本时字体不会随字带走，其他应用需要使用对应字体才能显示。</p></main>
<script>
document.querySelector('button').onclick=async()=>{const area=document.querySelector('textarea'),note=document.querySelector('#note');
try{await navigator.clipboard.writeText(String.fromCodePoint(0xF398D));note.textContent='已复制 U+F398D。'}
catch{const range=document.createRange();range.setStart(document.querySelector('#sample').firstChild,0);range.setEnd(document.querySelector('#sample').firstChild,2);getSelection().removeAllRanges();getSelection().addRange(range);note.textContent='已选中异体字，按 Ctrl+C 复制。'}}
</script></html>"""
(out/"狷字试显.html").write_text(html.replace("BASE64",b64encode(font.read_bytes()).decode("ascii")),encoding="utf-8")
