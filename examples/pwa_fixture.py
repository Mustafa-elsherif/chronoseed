"""Generate fictional browser fixtures, never real user data."""
from pathlib import Path
from tempfile import TemporaryDirectory
from chronoseed.core.ingestion import MemoryStore,MemoryEvent,utc_now
from chronoseed.core.consolidation import run_sleep_cycle
from chronoseed.core.seed_packer import build_seed,encrypt_seed
PASS='fictional-launch-passphrase'
def main():
    out=Path('artifacts/pwa');out.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory() as tmp:
        s=MemoryStore(Path(tmp)/'memory.sqlite',passphrase=PASS)
        s.ingest(MemoryEvent(timestamp=utc_now(),modality='preference',content='I prefer Rust',salience_score=.99));run_sleep_cycle(s)
        seed=build_seed(s)
        for codec in ('none','zlib','lzma'):(out/(codec+'.cseed')).write_bytes(encrypt_seed(seed,PASS,compression=codec))
if __name__=='__main__':main()
