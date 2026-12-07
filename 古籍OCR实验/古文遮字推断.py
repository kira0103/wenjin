"""用 CUDA 对每个实字独立遮挡，保存上下文模型前 40 项供视觉候选复核。"""
import json
import sys
from pathlib import Path
import torch
from transformers import AutoModelForMaskedLM

ROOT=Path(__file__).resolve().parent
LAB=ROOT/"结果/卷三十三复验"
model_dir=ROOT/"运行缓存/古汉语遮字模型"


if __name__=="__main__":
    prefix=sys.argv[1] if len(sys.argv)>1 else "脱稿"
    pages=json.loads((LAB/f"{prefix}遮字输入.json").read_bytes())
    vocab=(model_dir/"vocab.txt").read_text(encoding="utf-8").splitlines()
    ids={w:i for i,w in enumerate(vocab)}
    assert torch.cuda.is_available()
    model=AutoModelForMaskedLM.from_pretrained(str(model_dir),dtype=torch.float16,local_files_only=True).to("cuda").eval()
    output=[]
    for s in pages:
        page=[]
        for a in range(0,len(s),24):
            rows=[]
            masks=[]
            for i in range(a,min(a+24,len(s))):
                left=s[max(0,i-24):i]
                right=s[i+1:i+25]
                body=[ids["[CLS]"],*[ids.get(c,ids["[UNK]"]) for c in left],ids["[MASK]"],
                      *[ids.get(c,ids["[UNK]"]) for c in right],ids["[SEP]"]]
                masks.append(1+len(left))
                rows.append(body+[ids["[PAD]"]]*(51-len(body)))
            x=torch.tensor(rows,device="cuda")
            with torch.inference_mode():
                logits=model(input_ids=x,attention_mask=x.ne(ids["[PAD]"])).logits
                logp=logits[range(len(rows)),masks].float().log_softmax(-1)
                vals,ix=logp.topk(40)
            for indices,values in zip(ix.tolist(),vals.tolist()):
                page.append({vocab[k]:round(v,3) for k,v in zip(indices,values) if len(vocab[k])==1})
        output.append(page)
    (LAB/f"{prefix}遮字预测.json").write_text(json.dumps(output,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
