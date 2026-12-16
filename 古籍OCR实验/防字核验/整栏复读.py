"""不输入点校稿或四库本，仅从 PDF 提取的直立整栏独立识别。"""
from pathlib import Path
import sys,re,time,json,hashlib
from PIL import Image
base=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(base))
from 新版识别 import WEIGHTS,torch,AutoProcessor,AutoModelForImageTextToText
work=base/'运行缓存/全书防/PDF复读'
def run():
    q=json.loads((work/'jobs.json').read_bytes())
    folder=work/'VL18'
    folder.mkdir(exist_ok=True)
    todo=[]
    for _,name,sha,_ in q:
        f=folder/(name+'.json')
        if not f.exists() or json.loads(f.read_bytes())['sha']!=sha:todo.append((name,sha))
    print('jobs',len(q),len(todo),torch.cuda.get_device_name())
    if not todo:return
    model=AutoModelForImageTextToText.from_pretrained(str(WEIGHTS['1.8']),dtype=torch.bfloat16,local_files_only=True,use_kernels=False).eval().to('cuda')
    proc=AutoProcessor.from_pretrained(str(WEIGHTS['1.8']),local_files_only=True)
    proc.tokenizer.padding_side='left'
    prompt=proc.apply_chat_template([dict(role='user',content=[dict(type='image'),dict(type='text',text='OCR:')])],tokenize=False,add_generation_prompt=True)
    @torch.inference_mode()
    def readbatch(images):
        inputs=proc(text=[prompt]*len(images),images=images,padding=True,return_tensors='pt').to(model.device)
        ids=model.generate(**inputs,max_new_tokens=84,do_sample=False,use_cache=True)
        return proc.tokenizer.batch_decode(ids[:,inputs['input_ids'].shape[-1]:].tolist(),skip_special_tokens=True)
    t=time.time();i=0;size=32
    while i<len(todo):
        batch=todo[i:i+size]
        images=[Image.open(work/(n+'.png')).convert('RGB') for n,_ in batch]
        try:results=readbatch(images)
        except torch.cuda.OutOfMemoryError:
            if size<3:raise
            size//=2;torch.cuda.empty_cache();continue
        for (name,sha),s in zip(batch,results):
            dst=folder/(name+'.json')
            tmp=dst.with_suffix('.tmp')
            tmp.write_text(json.dumps(dict(text=s,sha=sha,model='PaddleOCR-VL-1.8'),ensure_ascii=False),'utf8')
            tmp.replace(dst)
        i+=len(batch)
        print(i,len(todo),round(time.time()-t,2),max(map(len,results)),batch[0][0],results[0][:60].replace('\n',' '))
if __name__=='__main__':run()
