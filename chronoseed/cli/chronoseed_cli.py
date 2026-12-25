"""Local CLI. Passphrases are read from environment or a non-echoing prompt."""
from __future__ import annotations
import argparse,getpass,json,os,sys
from pathlib import Path
from chronoseed.core.ingestion import MemoryStore
from chronoseed.core.consolidation import run_sleep_cycle
from chronoseed.core.seed_packer import SeedPacker,import_seed,encrypt_seed,atomic_write
from chronoseed.integrations.mcp_server import MemoryTools

def password():return os.environ.get('CHRONOSEED_SEED_PASSPHRASE') or getpass.getpass('Seed passphrase: ')
def main(argv=None):
    p=argparse.ArgumentParser(prog='chronoseed');p.add_argument('--root',type=Path,default=Path.home()/'.chronoseed');sub=p.add_subparsers(dest='command',required=True)
    init=sub.add_parser('init');init.add_argument('--owner',default='local-user')
    sub.add_parser('status');sub.add_parser('commit');sub.add_parser('mcp-config')
    ing=sub.add_parser('ingest');ing.add_argument('content');ing.add_argument('--modality',choices=['text','note','preference','decision','fact'],default='note');ing.add_argument('--salience',type=float,default=.5)
    q=sub.add_parser('query');q.add_argument('question');q.add_argument('--max-tokens',type=int,default=768)
    pair=sub.add_parser('pair');pair.add_argument('--relay');pair.add_argument('--receive',action='store_true');pair.add_argument('--pull',action='store_true')
    pair.add_argument('--qr',action='store_true',help='Print terminal QR to stderr even when redirected')
    exp=sub.add_parser('export');exp.add_argument('path',type=Path);exp.add_argument('--compression',choices=['zlib','none','lzma','zstd'],default='zlib')
    mob=sub.add_parser('mobile');mob.add_argument('--port',type=int,default=8767);mob.add_argument('--host',action='append',default=[])
    a=p.parse_args(argv);root=a.root.expanduser().resolve();seed=root/'identity.cseed';pending=root/'staging'
    try:
        if a.command=='pair':
            from chronoseed.sync.client import pair
            if a.pull and a.receive:raise ValueError('Choose receive or pull')
            if not a.pull and not a.relay:raise ValueError('--relay required')
            result=pair(root,a.relay,a.receive,a.pull,passphrase=None if a.receive or a.pull else password())
            if not a.pull and (a.qr or sys.stderr.isatty()):
                from chronoseed.sync.client import print_pair_qr
                print_pair_qr(result,sys.stderr)
        elif a.command=='export':
            destination=a.path.expanduser().resolve()
            if destination.suffix!='.cseed' or a.path.is_symlink():raise ValueError('Expected a new .cseed file')
            secret=password()
            atomic_write(destination,encrypt_seed(import_seed(seed,secret),secret,compression=a.compression),overwrite=False)
            result={'exported':str(destination),'compression':a.compression}
        elif a.command=='mobile':
            from chronoseed.mobile.bridge import serve
            serve(root,password(),a.port,tuple(a.host));return 0
        elif a.command=='mcp-config':
            # No secret is printed: configure the environment in the client separately.
            result={'mcpServers':{'chronoseed':{'command':sys.executable,'args':['-m','chronoseed.integrations.mcp_server','--seed',str(seed),'--root',str(pending),'--live-commit'],'env':{'CHRONOSEED_SEED_PASSPHRASE':'REPLACE_WITH_YOUR_LOCAL_PASSPHRASE'}}}}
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
