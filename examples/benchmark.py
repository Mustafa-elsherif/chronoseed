"""Small reproducible single-process benchmark on fictional repeated preferences."""
import argparse,json,platform,secrets,time
from datetime import datetime,timedelta,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from chronoseed.core.ingestion import MemoryEvent,MemoryStore,Claim
from chronoseed.core.consolidation import run_sleep_cycle
from chronoseed.core.seed_packer import SeedPacker
from chronoseed.core.adapter import MockAdapter

def main():
    p=argparse.ArgumentParser();p.add_argument('--events',type=int,default=1000);a=p.parse_args()
    if not 20<=a.events<=20000:raise ValueError('events must be 20–20000')
    start=datetime(2024,1,1,tzinfo=timezone.utc);end=datetime(2026,12,25,tzinfo=timezone.utc)
    with TemporaryDirectory() as root:
        store=MemoryStore(Path(root)/'db.sqlite','fictional-benchmark');raw_bytes=0
        t=time.perf_counter()
        for i in range(a.events):
            slot=i%20;ts=start+(end-start)*(i/a.events)
            value='Rust' if slot==0 and i>=a.events//2 else 'Python' if slot==0 else 'value-'+str(slot)
            predicate='programming_language' if slot==0 else 'attribute_'+str(slot)
            e=MemoryEvent(id='event-'+str(i),timestamp=ts,modality='fact',content='Fictional observation '+str(i),salience_score=.85,claim=Claim(predicate=predicate,value=value))
            raw_bytes+=len(e.model_dump_json().encode());store.ingest(e)
        ingest_s=time.perf_counter()-t;t=time.perf_counter();report=run_sleep_cycle(store,end);sleep_s=time.perf_counter()-t
        path=Path(root)/'seed.cseed';passphrase=secrets.token_urlsafe(32);t=time.perf_counter();SeedPacker(store).export_seed(path,passphrase);export_s=time.perf_counter()-t
        adapter=MockAdapter();t=time.perf_counter();adapter.load(path,passphrase);load_s=time.perf_counter()-t
        t=time.perf_counter()
        for _ in range(100):r=adapter.query('Which programming language do I prefer?')
        query_s=(time.perf_counter()-t)/100;assert 'Rust' in r['answer']
        result=dict(events=a.events,raw_event_json_bytes=raw_bytes,encrypted_seed_bytes=path.stat().st_size,raw_to_seed_ratio=raw_bytes/path.stat().st_size,ingest_seconds=ingest_s,ingest_events_per_second=a.events/ingest_s,sleep_seconds=sleep_s,export_seconds=export_s,load_seconds=load_s,mean_mock_query_ms=query_s*1000,active=report['active'],superseded=report['superseded'],merged=report['merged'],python=platform.python_version(),scope='Synthetic repeated structured events; single local process, no LLM, no semantic-model accuracy or production SLA claim')
        print(json.dumps(result,indent=2))
if __name__=='__main__':main()
