from 全书切栏 import BASE, OUT, CACHE
import json
from collections import Counter
from pathlib import Path
def generate():
    book=json.loads((CACHE/'索引.json').read_bytes())
    rows,src=book['rows'],book['src']
    assert len(rows)==sum(v['count'] for v in src.values())
    for row in rows:
        if row['page']:
            k=row.get('alternate') or src[row['tab']]['file'][:-4]
            assert (OUT/'影印'/k/f"{row['page']}.jpg").is_file()
            assert 1<=row['col']<=14 and 0<=row['y']<=100
    assert all((OUT/'影印'/k/f'{i}.jpg').is_file() for k,p in book['frames'].items()
               for i,f in enumerate(p,1) if f)
    for field in ['state','quality']:
        print(Counter(r[field] for r in rows))
    html=(BASE/'全书页面.html').read_text('utf8')
    assert html.count('=DATA;')==1
    payload=json.dumps(book,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')
    index=OUT/'全书防字核验.html'
    temp=index.with_suffix('.tmp')
    temp.write_text(html.replace('=DATA;','='+payload+';'),encoding='utf8')
    temp.replace(index)
    del book['frames']
    (BASE/'全书底表.json').write_text(json.dumps(book,ensure_ascii=False,separators=(',',':')),'utf8')
    print('字位',len(rows),'无拟字',sum(not x['c'] for x in rows))
if __name__=='__main__':generate()
