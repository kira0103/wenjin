"""用已校核的坐标和原栏重建离线页面及配套包，不接触点校稿。"""
import base64
import json
from pathlib import Path
import zipfile

here = Path(__file__).resolve().parent
root = here.parent / '结果/跨卷复测'
out = root / 'outputs/防字核校129'


def build():
    catalog = json.loads((here / '底表.json').read_bytes())
    images = {}
    for row in catalog['rows']:
        name = row['img']
        if name not in images:
            images[name] = 'data:image/png;base64,' + base64.b64encode((root / name).read_bytes()).decode()
    payload = json.dumps(dict(catalog, imgs=images),ensure_ascii=False).replace('</','<\\/')
    template = (here / '页面.html').read_text('utf8')
    assert template.count('=DATA;') == 1
    page = out / '三卷防字影印.html'
    out.mkdir(parents=True,exist_ok=True)
    tmp = page.with_suffix('.tmp')
    tmp.write_text(template.replace('=DATA;', '=' + payload + ';'),encoding='utf8')
    tmp.replace(page)
    excel = out / '三卷防字校勘.xlsx'
    if excel.exists():
        bundle = out / '三卷防字校勘及影印.zip'
        tmp = bundle.with_suffix('.zip.tmp')
        with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
            for f in (excel,page):
                z.write(f,f.name)
        tmp.replace(bundle)
    print(page, len(catalog['rows']), len(images))


if __name__ == '__main__':
    build()
