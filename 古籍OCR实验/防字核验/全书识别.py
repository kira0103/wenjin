import paddle, paddle.inference as pi, numpy as np,time,json,yaml,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]/'运行缓存/全书防'
paddle.set_device('gpu')
folder='/root/.paddlex/official_models/PP-OCRv6_medium_rec'
cf=pi.Config(folder+'/inference.json',folder+'/inference.pdiparams')
cf.enable_use_gpu(500,0)
cf.disable_glog_info()
net=pi.create_predictor(cf)
chars=['']+yaml.safe_load(open(folder+'/inference.yml'))['PostProcess']['character_dict']+[' ']
def recog(x):
    x=paddle.to_tensor(x).unsqueeze(1).expand([-1,3,-1,-1]).cast('float32')/127.5-1
    y=net.run([x])[0]
    v,i=paddle.topk(y,1,axis=-1)
    v=v.squeeze(-1).numpy()
    i=i.squeeze(-1).numpy()
    keep=(i!=0)&(i!=np.roll(i,1,axis=1))
    keep[:,0]=i[:,0]!=0
    return [[''.join(chars[k] for k in row[m]),np.where(m)[0].tolist(),len(row),(conf[m]*100).astype(int).tolist()] for row,m,conf in zip(i,keep,v)]
def run():
    t=time.time();n=0
    for f in sorted(root.glob('*.npy')):
        dst=f.with_suffix('.ctc')
        if dst.exists():continue
        a=np.load(f)
        rows=[]
        for j in range(0,len(a),40):
            rows.extend(recog(a[j:j+40]))
        tmp=dst.with_suffix('.temp')
        tmp.write_text(json.dumps(rows,ensure_ascii=False))
        tmp.replace(dst)
        n+=len(a)
        print(f.name,n,round(time.time()-t,2),rows[0][0],flush=True)
if __name__=='__main__':run()
