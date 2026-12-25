"""Actual quantized CPU session, matched torch baseline and cached query benchmark."""
import argparse,json,time,statistics
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime,timezone,timedelta
import numpy as np
from chronoseed.core.semantic import load_embedding,SentenceEmbedding,OnnxEmbedding,CachedEmbedding
from chronoseed.core.ingestion import MemoryStore,MemoryEvent,Claim
from chronoseed.core.consolidation import run_sleep_cycle
from chronoseed.core.seed_packer import build_seed,encrypt_seed
from chronoseed.core.adapter import ContextInjector,MockAdapter
from examples.benchmark_realistic import EVENTS,PARAPHRASES

def run(path):
    torch=SentenceEmbedding(Path(path));onnx=OnnxEmbedding(Path(path));cached=CachedEmbedding(onnx)
    with TemporaryDirectory() as root:
        s=MemoryStore(Path(root)/'data.sqlite','fictional-onnx');start=datetime(2024,1,1,tzinfo=timezone.utc)
        for i,(slot,value,text) in enumerate(EVENTS):s.ingest(MemoryEvent(timestamp=start+timedelta(days=i*17),content=text,modality='preference',claim=Claim(predicate=slot,value=value),salience_score=.95))
        run_sleep_cycle(s,datetime(2026,1,1,tzinfo=timezone.utc));seed=build_seed(s);compact=build_seed(s,profile='compact')
        expected={slot:value for slot,value,_ in EVENTS}
        def sample(provider,repeats=1):
            a=MockAdapter(ContextInjector(embedding_provider=provider));a.seed=seed;lat=[];hits=0
            for _ in range(repeats):
                for slot,q in PARAPHRASES.items():
                    t=time.perf_counter();rank=a.injector.rank(seed,q)[:3];a.query(q);lat.append((time.perf_counter()-t)*1000)
                    hits+=any(x.predicate==slot and x.value==expected[slot] for x in rank)
            return dict(mean_ms=statistics.mean(lat),p95_ms=float(np.quantile(lat,.95)),recall_at_3=hits/len(lat),queries=len(lat))
        # Use same ranking implementation with explicit uncached wrapper bypass.
        def uncached(provider):
            class NoCache(CachedEmbedding):
                def encode(self,text):return self.provider.encode(text)
            return NoCache(provider)
        reference=torch.encode('I prefer Rust');test=onnx.encode('I prefer Rust');cos=float(reference@test);assert cos>.95 and test.shape==(384,)
        baseline=sample(uncached(torch));cold=sample(uncached(onnx));sample(cached);warm=sample(cached,3)
        sizes={f'{profile}_{codec}':len(encrypt_seed(z,'fictional-onnx-password',compression=codec)) for profile,z in [('full',seed),('compact',compact)] for codec in ('none','zlib','lzma','zstd')}
        return dict(provider=onnx.name,session_providers=onnx.session.get_providers(),torch_onnx_cosine=cos,torch_uncached=baseline,onnx_uncached=cold,onnx_warm=warm,cache_hits=cached.hits,cache_misses=cached.misses,encrypted_sizes=sizes,scope='Same CPU runner, 14 fictional queries; rank plus mock response, no LLM generation. Warm cache excludes initial model loading.')
def main():
    p=argparse.ArgumentParser();p.add_argument('--embedding',required=True);p.add_argument('--output',type=Path,default=Path('benchmarks/onnx-performance.json'));a=p.parse_args();r=run(a.embedding);a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(r,indent=2)+'\n');print('ONNX_PERFORMANCE_JSON='+json.dumps(r))
if __name__=='__main__':main()
