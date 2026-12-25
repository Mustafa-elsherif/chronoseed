"""Official SDK client smoke test using fictional seed; requires requirements-mcp.txt."""
import asyncio,os,sys,json
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime,timezone
from chronoseed.core.ingestion import MemoryStore,MemoryEvent
from chronoseed.core.consolidation import run_sleep_cycle
from chronoseed.core.seed_packer import SeedPacker

async def main():
    from mcp import ClientSession,StdioServerParameters
    from mcp.client.stdio import stdio_client
    with TemporaryDirectory() as root:
        p=Path(root);store=MemoryStore(p/'origin.sqlite');store.ingest(MemoryEvent(timestamp='2025-12-01T00:00:00Z',modality='preference',content='I prefer Rust',salience_score=.99));run_sleep_cycle(store,datetime(2026,1,1,tzinfo=timezone.utc));secret='fictional-mcp-demo-only';SeedPacker(store).export_seed(p/'demo.cseed',secret)
        for extra in ([],['--sdk']):
            server=StdioServerParameters(command=sys.executable,args=['-m','chronoseed.integrations.mcp_server','--seed',str(p/'demo.cseed'),'--root',str(p/'pending'),*extra],env={**os.environ,'CHRONOSEED_SEED_PASSPHRASE':secret})
            async with stdio_client(server) as (read,write):
                async with ClientSession(read,write) as session:
                    await session.initialize();tools=await session.list_tools();assert {x.name for x in tools.tools}=={'memory_query','memory_ingest','memory_status'}
                    result=await session.call_tool('memory_query',{'query':'Which language?','max_tokens':256});assert not result.isError and 'Rust' in result.model_dump_json();print('SDK client passed:', 'official server' if extra else 'minimal server')
if __name__=='__main__':asyncio.run(main())
