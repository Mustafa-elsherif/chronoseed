"""Run the complete offline lifecycle with fictional events; no user data."""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import secrets,json
from chronoseed.core.ingestion import MemoryEvent, MemoryStore
from chronoseed.core.consolidation import run_sleep_cycle
from chronoseed.core.seed_packer import SeedPacker
from chronoseed.core.adapter import MockAdapter


def main():
    with TemporaryDirectory(prefix='chronoseed-demo-') as root:
        store=MemoryStore(Path(root)/'memory.sqlite','fictional-demo')
        data=[('a','2024-01-01T00:00:00Z','I prefer Python',.85),
              ('b','2024-02-01T00:00:00Z','My favorite snack is chips',.03),
              ('c','2026-01-01T00:00:00Z','I switched to Rust',.95),
              ('d','2026-12-20T00:00:00Z','I prefer Rust',.95)]
        for id,ts,text,salience in data:
            print('INGEST',json.dumps(store.ingest(MemoryEvent(id=id,timestamp=ts,modality='preference',content=text,salience_score=salience))))
        report=run_sleep_cycle(store,datetime(2026,12,25,tzinfo=timezone.utc));print('SLEEP',json.dumps(report))
        path=Path(root)/'identity.cseed';passphrase=secrets.token_urlsafe(32)
        seed=SeedPacker(store).export_seed(path,passphrase)
        print('SEED',json.dumps({'bytes':path.stat().st_size,'owner':seed.metadata.owner_id,'anchor_count':len(seed.anchors)}))
        fresh=MockAdapter();fresh.load(path,passphrase)
        print('QUERY',json.dumps(fresh.query('Which programming language do I prefer?'),ensure_ascii=False))
        assert 'Rust' in fresh.query('Which programming language do I prefer?')['answer']
        print('PASS: offline portable identity lifecycle')
if __name__=='__main__':main()
