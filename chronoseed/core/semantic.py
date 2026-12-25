"""Pluggable offline semantic models. No downloads, no remote calls."""
from __future__ import annotations
from dataclasses import dataclass
from collections import OrderedDict
from threading import RLock
import os
from pathlib import Path
from typing import Protocol
import numpy as np

class EmbeddingProvider(Protocol):
    name: str
    def encode(self,text:str)->np.ndarray: ...

@dataclass(frozen=True)
class NLIScores:
    entailment:float
    neutral:float
    contradiction:float
    def __post_init__(self):
        x=np.array([self.entailment,self.neutral,self.contradiction]);
        if not np.isfinite(x).all() or (x<0).any() or (x>1).any() or abs(x.sum()-1)>1e-3:raise ValueError('Invalid NLI distribution')

class NLIProvider(Protocol):
    name:str
    def score(self,premise:str,hypothesis:str)->NLIScores: ...

class LexicalEmbedding:
    name='feature-hash-96'
    def encode(self,text):
        from .ingestion import embedding_for
        return embedding_for(text)

class SentenceEmbedding:
    def __init__(self,path:Path,backend:str='torch'):
        from sentence_transformers import SentenceTransformer
        self.model=SentenceTransformer(str(path),local_files_only=True,trust_remote_code=False,backend=backend,device='cpu')
        self.name='sentence-transformers:'+path.name+':'+backend
    def encode(self,text):return np.asarray(self.model.encode(text,normalize_embeddings=True,show_progress_bar=False),np.float32)

class CachedEmbedding:
    """Bounded process-local cache; copies prevent callers mutating cached vectors."""
    def __init__(self, provider:EmbeddingProvider, capacity:int=512):
        if not 1<=capacity<=8192:raise ValueError('Invalid cache capacity')
        self.provider=provider;self.name=provider.name;self.capacity=capacity
        self._cache=OrderedDict();self._lock=RLock();self.hits=0;self.misses=0
    def encode(self,text):
        with self._lock:
            if text in self._cache:
                self.hits+=1;self._cache.move_to_end(text);return self._cache[text].copy()
            v=np.asarray(self.provider.encode(text),np.float32)
            self.misses+=1
            if len(text)<=8192:
                self._cache[text]=v.copy()
                if len(self._cache)>self.capacity:self._cache.popitem(last=False)
            return v.copy()
    def clear(self):
        with self._lock:self._cache.clear()

class OnnxEmbedding:
    """MiniLM tokenizer + CPU ONNX graph + attention-masked mean pooling."""
    def __init__(self,path:Path):
        import onnxruntime as ort
        from transformers import AutoTokenizer
        model=Path(os.getenv('CHRONOSEED_ONNX_FILE',str(path/'onnx'/'model_quint8_avx2.onnx')))
        if not model.is_file():raise FileNotFoundError(model)
        self.tokenizer=AutoTokenizer.from_pretrained(str(path),local_files_only=True,trust_remote_code=False)
        opts=ort.SessionOptions();opts.intra_op_num_threads=2;opts.inter_op_num_threads=1
        self.session=ort.InferenceSession(str(model),sess_options=opts,providers=['CPUExecutionProvider'])
        self.name='onnx:'+model.name;self.inputs={i.name:i.type for i in self.session.get_inputs()}
    def encode(self,text):
        x=self.tokenizer(text,return_tensors='np',truncation=True,max_length=256)
        feed={k:np.asarray(x[k] if k in x else np.zeros_like(x['input_ids']),dtype=np.int64 if typ=='tensor(int64)' else np.int32) for k,typ in self.inputs.items()}
        values=self.session.run(None,feed)
        hidden=next((v for v in values if v.ndim==3),None)
        if hidden is None:raise ValueError('Expected token embeddings from ONNX model')
        mask=x['attention_mask'][...,None];v=(hidden*mask).sum(1)[0]/max(float(mask.sum()),1)
        return np.asarray(v/max(float(np.linalg.norm(v)),1e-8),np.float32)

@dataclass(frozen=True)
class NLIGate:
    similarity_threshold:float=.50
    margin:float=.80
    probability:float=.95
    def __post_init__(self):
        if not -1<=self.similarity_threshold<=1 or not 0<=self.margin<=1 or not 0<=self.probability<=1:raise ValueError('Invalid NLI thresholds')
    def classify(self,sim:float,scores:NLIScores|None)->str:
        if sim<self.similarity_threshold or scores is None:return 'neutral'
        if scores.contradiction>=self.probability and scores.contradiction-max(scores.neutral,scores.entailment)>=self.margin:return 'contradiction'
        if scores.entailment>=self.probability and scores.entailment-max(scores.neutral,scores.contradiction)>=self.margin:return 'entailment'
        return 'neutral'

class LocalNLI:
    def __init__(self,path:Path):
        from transformers import AutoTokenizer,AutoModelForSequenceClassification
        self.tokenizer=AutoTokenizer.from_pretrained(str(path),local_files_only=True,trust_remote_code=False)
        self.model=AutoModelForSequenceClassification.from_pretrained(str(path),local_files_only=True,trust_remote_code=False).eval()
        self.labels={str(v).lower():int(k) for k,v in self.model.config.id2label.items()}
        if set(self.labels)!={'entailment','neutral','contradiction'}:raise ValueError('NLI model must declare semantic label names')
        self.name='local-nli:'+path.name
    def score(self,premise,hypothesis):
        import torch
        with torch.inference_mode():
            x=self.tokenizer(premise,hypothesis,return_tensors='pt',truncation=True,max_length=512)
            p=self.model(**x).logits.softmax(-1)[0].tolist()
        return NLIScores(**{k:p[v] for k,v in self.labels.items()})

def load_embedding(path:str|None,backend='torch')->EmbeddingProvider:
    if not path or not Path(path).is_dir():return LexicalEmbedding()
    return CachedEmbedding(OnnxEmbedding(Path(path)) if backend=='onnx' else SentenceEmbedding(Path(path),backend))

def load_nli(path:str|None)->NLIProvider|None:
    return LocalNLI(Path(path)) if path and Path(path).is_dir() else None

def project96(v:np.ndarray)->np.ndarray:
    """Stable random projection; seed v1 lexical centroids are kept separately."""
    a=np.asarray(v,dtype=np.float32)
    if a.ndim!=1 or not 1<=len(a)<=16384 or not np.isfinite(a).all():raise ValueError('Invalid model vector')
    if len(a)!=96:
        rng=np.random.default_rng(202602);a=a@rng.choice(np.array([-1,1],np.float32),size=(len(a),96))/np.sqrt(96)
    n=np.linalg.norm(a)
    if n<=0:raise ValueError('Zero semantic vector')
    return np.asarray(a/n,np.float32)

def similarity(provider:EmbeddingProvider,a:str,b:str)->float:
    x,y=provider.encode(a),provider.encode(b)
    return float(np.dot(x,y)/max(float(np.linalg.norm(x)*np.linalg.norm(y)),1e-8))
