"""Local CLI. Passphrases are read from environment or a non-echoing prompt."""
from __future__ import annotations
import argparse,getpass,json,os,sys
from pathlib import Path
from core.ingestion import MemoryStore
from core.consolidation import run_sleep_cycle
from core.seed_packer import SeedPacker
from integrations.mcp_server import MemoryTools

def password():return os.environ.get('CHRONOSEED_SEED_PASSPHRASE') or getpass.getpass('Seed passphrase: ')
def main(argv=None):
    p=argparse.ArgumentParser(prog='chronoseed');p.add_argument('--root',type=Path,default=Path.home()/'.chronoseed');sub=p.add_subparsers(dest='command',required=True)
    init=sub.add_parser('init');init.add_argument('--owner',default='local-user')
    sub.add_parser('status');sub.add_parser('commit');sub.add_parser('mcp-config')
    ing=sub.add_parser('ingest');ing.add_argument('content');ing.add_argument('--modality',choices=['text','note','preference','decision','fact'],default='note');ing.add_argument('--salience',type=float,default=.5)
    q=sub.add_parser('query');q.add_argument('question');q.add_argument('--max-tokens',type=int,default=768)
    a=p.parse_args(argv);root=a.root.expanduser().resolve();seed=root/'identity.cseed';pending=root/'staging'
    try:
        if a.command=='mcp-config':
            # No secret is printed: configure the environment in the client separately.
            result={'mcpServers':{'chronoseed':{'command':sys.executable,'args':['-m','integrations.mcp_server','--seed',str(seed),'--root',str(pending),'--live-commit'],'env':{'CHRONOSEED_SEED_PASSPHRASE':'REPLACE_WITH_YOUR_LOCAL_PASSPHRASE'}}}}
        else:
            secret=password()
            if a.command=='init':
                if seed.exists():raise ValueError('Identity already exists')
                root.mkdir(parents=True,exist_ok=True,mode=0o700)
                from tempfile import TemporaryDirectory
                with TemporaryDirectory() as tmp:
                    s=MemoryStore(Path(tmp)/'initial.sqlite',a.owner,passphrase=secret);run_sleep_cycle(s);SeedPacker(s).export_seed(seed,secret)
                tools=MemoryTools(seed,secret,pending);result=tools.memory_status()
            else:
                tools=MemoryTools(seed,secret,pending)
                if a.command=='status':result=tools.memory_status()
                elif a.command=='ingest':result=tools.memory_ingest(a.content,a.modality,a.salience)
                elif a.command=='commit':result=tools.memory_commit()
                else:result=tools.memory_query(a.question,a.max_tokens)
        print(json.dumps(result,ensure_ascii=False,indent=2));return 0
    except (ValueError,OSError,RuntimeError) as exc:
        print('ChronoSeed: '+str(exc),file=sys.stderr);return 1
if __name__=='__main__':raise SystemExit(main())
