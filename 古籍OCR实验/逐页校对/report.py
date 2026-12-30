"""根据已经核验且版本一致的全书对照，汇总每卷与每页，保留定位链接。"""
from build import *
from collections import Counter

def output(file,rows):
    with (OUT/file).open('w',encoding='utf-8-sig',newline='') as f:
        csv.writer(f).writerows(rows)

def run_report(snapshot=False):
    result=read(CACHE/'质量检查.json')
    assert not result['数据错误'] and result['范围']=='全量' and result['逐字节核图']
    totals=result['统计']['覆盖']
    units_now=units()
    assert len(read(CACHE/'复读/已完成.json'))==366
    header=['全书页','分卷文件','卷名','卷内页','原PDF','原PDF页','册次','册内页','页类','稿本与修订号',
        '优先','其中高置信','待辨','字形等','GPT 原读','索引时间','本机链接']
    per_page=[header];per_vol=[['卷名','分卷文件','起始G','结束G','页数','优先','其中高置信','待辨','字形等','GPT 原读页数','索引时间','本机链接']]
    counts=Counter()
    for k,gs in VOLS.items():
        info=read(pathmeta(k));keys=group(k)
        live=metadata(keys,units_now)
        assert (info['key']==live or (snapshot and info['key']['vols']==live['vols'] and
                info['key']['version']==live['version'])), f'{k} 内容已更新，请先重算再做核验'
        import ast
        direct={int(i) for i,stamp in ast.literal_eval(info['key']['ocr'][k])[1]}
        name=units_now[k][2] if k!=END else '全书封底'
        versions=' / '.join(f'{q} v{units_now[q][3]}' for q in keys if q!=END)
        sums=Counter()
        for g,kind,main,review,ignore,high in info['pages']:
            if g not in gs:continue
            v=INDEX[g]
            per_page.append([g,k,name,v['p'],v['f'],v['fp'],v['book'],v['bp'],kind,versions,
                main,high,review,ignore,'已读' if g in direct else '待直读',info['at'],f'http://127.0.0.1:18183/#{g}'])
            sums.update(dict(main=main,high=high,review=review,ignore=ignore))
        counts.update(sums)
        per_vol.append([name,k,gs[0],gs[-1],len(gs),sums['main'],sums['high'],sums['review'],sums['ignore'],
            len(direct),info['at'],f'http://127.0.0.1:18183/#{gs[0]}'])
    assert len(per_page)==5151
    assert [row[0] for row in per_page[1:]]==list(range(1,5151))
    if not snapshot:assert counts['main']+counts['review']+counts['ignore']==totals['差异条目']
    output('逐页索引.csv',per_page);output('分卷统计.csv',per_vol)
    print(counts,totals)

if __name__=='__main__':run_report('--snapshot' in sys.argv)
