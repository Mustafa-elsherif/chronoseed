"""Explicit local-weight integration smoke; no downloading or real user data."""
import argparse,json
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime,timezone
from chronoseed.core.semantic import load_embedding,load_nli
from chronoseed.core.ingestion import MemoryStore,MemoryEvent
from chronoseed.core.consolidation import run_sleep_cycle
from chronoseed.core.seed_packer import build_seed

def main():
    p=argparse.ArgumentParser();p.add_argument('--embedding',required=True);p.add_argument('--nli',required=True);p.add_argument('--backend',choices=['torch','onnx'],default='torch');a=p.parse_args()
    if not Path(a.embedding).is_dir() or not Path(a.nli).is_dir():raise SystemExit('Both local model directories are required')
    emb=load_embedding(a.embedding,a.backend);nli=load_nli(a.nli)
    samples=[('I prefer Python','I no longer prefer Python.', 'contradiction'),('I live in Cairo','Cairo is where I live.','entailment'),('I prefer Python','My cat is asleep.','neutral')]
    rows=[]
    for x,y,label in samples:
        scores=vars(nli.score(x,y));rows.append(dict(expected=label,predicted=max(scores,key=scores.get),scores=scores))
    with TemporaryDirectory() as temp:
        store=MemoryStore(Path(temp)/'memory.sqlite',embedding_provider=emb,nli_provider=nli)
        store.ingest(MemoryEvent(timestamp='2024-01-01T00:00:00Z',modality='preference',content='I prefer Python',salience_score=.99))
        event=store.ingest(MemoryEvent(timestamp='2025-12-01T00:00:00Z',modality='preference',content='I dropped Python for Rust because of speed',salience_score=.99))
        run_sleep_cycle(store,datetime(2026,1,1,tzinfo=timezone.utc));assert any(x.value=='Rust' and x.status=='active' for x in build_seed(store).anchors)
        print(json.dumps(dict(embedding=emb.name,nli=nli.name,classification_examples=rows,correct=sum(x['expected']==x['predicted'] for x in rows),conflicts=event['conflicts'],scope='Three illustrative NLI pairs and structured switch; not population accuracy'),indent=2))
if __name__=='__main__':main()
