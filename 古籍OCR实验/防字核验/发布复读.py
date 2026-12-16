"""发布复读结果。原批次备份只创建一次，不触碰工作台或浏览器判读。"""
from 生成全书 import BASE, OUT, CACHE, generate
from pathlib import Path
import json
from shutil import copyfile

work=CACHE/'PDF复读'
def read(p):return json.loads(p.read_bytes())
def publish():
    old=read(work/'上一轮.json')
    new=read(work/'复读.json')
    assert all(old[k]==new[k] for k in ('batch','frames','src'))
    assert len(old['rows'])==len(new['rows'])
    for a,b in zip(old['rows'],new['rows']):
        assert all(a[k]==b[k] for k in ('key','line','pos','tab','ctx'))
        assert a['c']==b.get('before',b['c']) and a['state']==b['first']
        assert not b['page'] or 'vl_detail' in b,b['key']
    assert read(CACHE/'索引.json')['src']==new['src']
    backup=work/'上轮备份'
    backup.mkdir(exist_ok=True)
    targets=[CACHE/'索引.json',BASE/'全书底表.json',OUT/'全书防字核验.html',OUT/'核验说明.md']
    for p in targets:
        if not (backup/p.name).exists():copyfile(p,backup/p.name)
    tmp=CACHE/'复读索引.tmp'
    copyfile(work/'复读.json',tmp)
    tmp.replace(targets[0])
    generate()

if __name__=='__main__':publish()
