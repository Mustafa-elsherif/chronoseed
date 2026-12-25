"""Explicit offline PEFT fine-tuning on a local base model; no dataset files written."""
from __future__ import annotations
import argparse,getpass,os
from pathlib import Path
from chronoseed.core.adapter import export_peft_lora_config,training_pairs
from chronoseed.core.seed_packer import import_seed

def train(model_path:Path,seed_path:Path,output:Path,password:str,*,steps:int=20,lr:float=2e-4,device:str='cpu'):
    if not model_path.is_dir() or output.exists() or not 1<=steps<=1000:raise ValueError('Local model directory, new output directory and bounded steps required')
    os.environ['HF_HUB_OFFLINE']='1';os.environ['TRANSFORMERS_OFFLINE']='1'
    import torch
    from transformers import AutoTokenizer,AutoModelForCausalLM
    from peft import LoraConfig,get_peft_model
    torch.manual_seed(42)
    pairs=training_pairs(import_seed(seed_path,password))
    if not pairs:raise ValueError('No active anchors')
    tokenizer=AutoTokenizer.from_pretrained(str(model_path),local_files_only=True,trust_remote_code=False)
    base=AutoModelForCausalLM.from_pretrained(str(model_path),local_files_only=True,trust_remote_code=False).to(device)
    model=get_peft_model(base,LoraConfig(**export_peft_lora_config()));model.train()
    optim=torch.optim.AdamW((p for p in model.parameters() if p.requires_grad),lr=lr)
    data=[]
    for pair in pairs:
        messages=pair['messages']
        prompt=tokenizer.apply_chat_template(messages[:-1],tokenize=False,add_generation_prompt=True)
        completion=messages[-1]['content']+(tokenizer.eos_token or '')
        p=tokenizer(prompt,add_special_tokens=False)['input_ids'];a=tokenizer(completion,add_special_tokens=False)['input_ids']
        if not a or len(p)+len(a)>512:continue
        ids=torch.tensor([p+a],device=device);labels=torch.tensor([[-100]*len(p)+a],device=device);data.append((ids,labels))
    if not data:raise ValueError('No examples within the token limit')
    losses=[]
    for step in range(steps):
        ids,labels=data[step%len(data)];optim.zero_grad();loss=model(input_ids=ids,attention_mask=torch.ones_like(ids),labels=labels).loss
        if not torch.isfinite(loss):raise RuntimeError('Nonfinite training loss')
        loss.backward();torch.nn.utils.clip_grad_norm_(model.parameters(),1.0);optim.step();losses.append(float(loss.detach()))
    # The trained weights may memorize private values. Only write with explicit consent.
    output.mkdir(mode=0o700,parents=True);model.save_pretrained(str(output),safe_serialization=True);tokenizer.save_pretrained(str(output))
    if os.name=='posix':
        for f in output.rglob('*'):
            if f.is_file():f.chmod(0o600)
    return {'steps':steps,'examples':len(data),'initial_loss':losses[0],'final_loss':losses[-1],'scope':'Training smoke only; no generalization or forgetting guarantee; adapter weights are sensitive.'}

def main():
    p=argparse.ArgumentParser();p.add_argument('--model',type=Path,required=True);p.add_argument('--seed',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--steps',type=int,default=20);p.add_argument('--device',choices=['cpu','cuda'],default='cpu');p.add_argument('--accept-sensitive-output',action='store_true');a=p.parse_args()
    if not a.accept_sensitive_output:raise SystemExit('Trained weights may contain private memory. Explicit --accept-sensitive-output required.')
    print(train(a.model,a.seed,a.output,getpass.getpass('Seed passphrase: '),steps=a.steps,device=a.device))
if __name__=='__main__':main()
