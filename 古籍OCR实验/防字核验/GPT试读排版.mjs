import {pathToFileURL} from "node:url";
import {homedir} from "node:os";
import {join} from "node:path";
const {Browser}=await import(pathToFileURL(join(process.env.CODEX_HOME||join(homedir(),'.codex'),'skills/design-taste-frontend/scripts/lib/cdp.mjs')).href);
import * as fs from 'node:fs/promises';
const folder='古籍OCR实验/结果/全书防字核验/GPT试读/';
await fs.mkdir(folder,{recursive:true});
const data=JSON.parse(await fs.readFile('古籍OCR实验/防字核验/全书底表.json','utf8'));
let seed=1215;
const sample=[];
for(const group of ['前集','后集','续集','别集','外集']){
 const pool=data.rows.filter(x=>x.tab.startsWith(group)&&x.state==='待核'&&x.quality==='字位较稳'&&['r','l'].includes(x.side)&&!x.legacy&&x.ref!=='丨'&&x.page);
 for(let i=0;i<10;i++){
  seed=(seed*16807)%2147483647;
  const [x]=pool.splice(Math.floor(seed/2147483647*pool.length),1);
  const src=data.src[x.tab].file.slice(0,-4)+'_'+String(x.page).padStart(2,'0')+'_'+String(x.col).padStart(2,'0')+'.png';
  sample.push({key:x.key,src,y:x.y,side:x.side});
 }
}
await fs.writeFile(folder+'样本.json',JSON.stringify(sample,null,2));
const size={width:1400,height:1190};
const b=await Browser.launch(size);
try{
 const p=await b.newPage(size);
 await fs.writeFile(folder+'影印排版.html','<!doctype html><meta charset=utf-8><body></body>');
 await p.goto(pathToFileURL(folder+'影印排版.html').href,{settleMs:100});
 for(const x of sample)x.src=pathToFileURL('古籍OCR实验/运行缓存/全书防/PDF复读/'+x.src).href;
 await p.eval(async sample=>{
 document.body.style='margin:0;display:grid;grid-template-columns:repeat(10,140px);background:white';
 document.body.innerHTML='';
 for(const [i,x] of sample.entries()){
   const d=document.createElement('div');
   d.style='position:relative;width:139px;height:237px;overflow:hidden;color:#1b426a;text-align:center;font:bold 17px sans-serif';
   d.innerHTML='<img style="width:137px;position:absolute;top:129px;left:1px;transform:translateY(-'+x.y+'%)" src="'+x.src+'"><div style="position:absolute;top:0;background:#e7f2f9;width:100%;height:21px">'+(i+1)+'</div><div style="position:absolute;top:95px;height:66px;width:65px;border:1px solid #df531f;left:'+(x.side==='r'?70:2)+'px"></div>';
   document.body.append(d);
 }
 await Promise.all([...document.images].map(i=>i.decode()));
 },sample);
 await p.screenshot({path:folder+'盲读.png'});await fs.unlink(folder+'影印排版.html');
}finally{await b.close()}process.exit(0)
