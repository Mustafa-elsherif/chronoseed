"""Exercise four tools through the official MCP client for both server backends."""
import asyncio,os,sys
from pathlib import Path
from tempfile import TemporaryDirectory
from chronoseed.core.ingestion import MemoryStore
from chronoseed.core.consolidation import run_sleep_cycle
from chronoseed.core.seed_packer import SeedPacker
async def main():
    from mcp import ClientSession,StdioServerParameters
    from mcp.client.stdio import stdio_client
    with TemporaryDirectory() as root:
        for i,extra in enumerate(([],['--sdk'])):
            p=Path(root)/str(i);p.mkdir();s=MemoryStore(p/'initial.sqlite');run_sleep_cycle(s);pw='fictional-rc1-mcp-password';SeedPacker(s).export_seed(p/'demo.cseed',pw)
            params=StdioServerParameters(command=sys.executable,args=['-m','chronoseed.integrations.mcp_server','--seed',str(p/'demo.cseed'),'--root',str(p/'stage'),'--live-commit',*extra],env={**os.environ,'CHRONOSEED_SEED_PASSPHRASE':pw})
            async with stdio_client(params) as (read,write):
                async with ClientSession(read,write) as session:
                    await session.initialize();assert 'memory_commit' in {t.name for t in (await session.list_tools()).tools}
                    assert not (await session.call_tool('memory_ingest',{'content':'I prefer Rust','modality':'preference','salience':.99})).isError
                    assert not (await session.call_tool('memory_commit',{})).isError
                    q=await session.call_tool('memory_query',{'query':'Which language?'});assert not q.isError and 'Rust' in q.model_dump_json()
                    print('RC1 MCP COMMIT PASSED:',extra or 'stdio')
if __name__=='__main__':asyncio.run(main())
