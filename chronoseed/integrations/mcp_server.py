"""Local stdio MCP tools. Optional live commit; ingestion stages new events.
Supports the standard initialize/list/call lifecycle, with no network listener.
"""
from __future__ import annotations
import argparse, getpass, json, os, sys, threading
from contextlib import nullcontext
from pathlib import Path
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from typing import Literal
from chronoseed import __version__
from chronoseed.core.adapter import MockAdapter, ContextInjector
from chronoseed.core.ingestion import MemoryStore, MemoryEvent, utc_now
from chronoseed.core.live_commit import LiveCommit

class QueryArgs(BaseModel):
    model_config=ConfigDict(extra='forbid')
    query:str=Field(min_length=1,max_length=4096)
    max_tokens:int=Field(default=768,ge=64,le=8192)
class IngestArgs(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    content:str=Field(min_length=1,max_length=8192)
    modality:Literal['text','note','preference','decision','fact']='note'
    salience:float=Field(default=.5,ge=0,le=1)
class StatusArgs(BaseModel):
    model_config=ConfigDict(extra='forbid')

class MemoryTools:
    def __init__(self,seed_path:Path,passphrase:str,root:Path,*,live_commit:bool=True,auto_commit:int=0):
        self.adapter=MockAdapter();seed=self.adapter.load(seed_path,passphrase)
        pending=root/'pending.sqlite'
        storage_secret=passphrase if live_commit and not pending.with_name(pending.name+'.key').exists() else None
        self.store=MemoryStore(pending,seed.metadata.owner_id,passphrase=storage_secret,embedding_provider=self.adapter.injector.embedding_provider)
        self.lock=threading.RLock();self.live=LiveCommit(seed_path,passphrase,self.store) if live_commit else None
        self.auto_commit=auto_commit
        if not 0<=auto_commit<=1000:raise ValueError("Invalid auto commit count")
        if self.live:self.adapter.seed=self.live.current()
    def memory_query(self,query:str,max_tokens:int=768)->dict:
        args=QueryArgs(query=query,max_tokens=max_tokens)
        with self.lock:
            if self.live:
                fresh=self.live.current()
                if self.adapter.seed.metadata.integrity_hash!=fresh.metadata.integrity_hash:self.adapter.unload();self.adapter.seed=fresh
            previous=self.adapter.injector
            try:self.adapter.injector=ContextInjector(args.max_tokens,embedding_provider=previous.embedding_provider);return self.adapter.query(args.query)
            finally:self.adapter.injector=previous
    def memory_ingest(self,content:str,modality:str='note',salience:float=.5)->dict:
        args=IngestArgs(content=content,modality=modality,salience=salience)
        with self.lock:
            with self.live.locked() if self.live else nullcontext():
                if self.live:self.live.recover()
                result=self.store.ingest(MemoryEvent(timestamp=utc_now(),modality=args.modality,content=args.content,salience_score=args.salience))
            if self.live and self.auto_commit and self.store.counts()['raw']>=self.auto_commit:
                return {'id':result['id'],'staged':True,'auto_commit':self.memory_commit()}
            return {'id':result['id'],'staged':True,'mounted_seed_unchanged':True,'note':'New events are staged separately; no automatic modification of the mounted identity.'}
    def memory_commit(self)->dict:
        with self.lock:
            if self.live is None:raise ValueError('Live commit not enabled')
            seed,count=self.live.commit();self.adapter.unload();self.adapter.seed=seed
            return {'committed':count,'pending':self.store.counts()['raw'],'integrity_hash':seed.metadata.integrity_hash,'active_anchors':sum(a.status=='active' for a in seed.anchors)}
    def memory_status(self)->dict:
        with self.lock:
            if self.live:
                fresh=self.live.current()
                if self.adapter.seed.metadata.integrity_hash!=fresh.metadata.integrity_hash:self.adapter.unload();self.adapter.seed=fresh
            s=self.adapter.seed
            return {'mounted':s is not None,'owner_id':s.metadata.owner_id if s else None,'as_of':s.metadata.as_of if s else None,'active_anchors':sum(a.status=='active' for a in s.anchors) if s else 0,'pending':self.store.counts()['raw'],'schema_version':s.metadata.schema_version if s else None,'transport':'stdio'}

TOOLS={
 'memory_query':(QueryArgs,'Query the active mounted seed, without raw chat history.'),
 'memory_ingest':(IngestArgs,'Stage a new local event; does not mutate the mounted seed.'),
 'memory_status':(StatusArgs,'Return mounted identity and pending event counts.'),
 'memory_commit':(StatusArgs,'Consolidate staged events, atomically replace seed and hot reload.')}
VERSIONS=('2025-11-25','2025-06-18','2025-03-26','2024-11-05')
class StdioServer:
    def __init__(self,tools:MemoryTools):self.tools=tools;self.initialized=False;self.ready=False;self.methods={k:v for k,v in TOOLS.items() if k!='memory_commit' or tools.live is not None}
    def dispatch(self,msg):
        ident=msg.get('id');method=msg.get('method');params=msg.get('params',{})
        def error(code,message):return {'jsonrpc':'2.0','id':ident,'error':{'code':code,'message':message}}
        if msg.get('jsonrpc')!='2.0' or not isinstance(method,str) or not isinstance(params,dict):return error(-32600,'Invalid request')
        if method=='notifications/initialized':
            self.ready=self.initialized;return None
        if 'id' not in msg:return None
        if method=='initialize':
            requested=params.get('protocolVersion');self.initialized=True;self.ready=False
            result={'protocolVersion':requested if requested in VERSIONS else VERSIONS[0],'capabilities':{'tools':{'listChanged':False}},'serverInfo':{'name':'chronoseed','version':__version__}}
        elif method=='ping':result={}
        elif not self.ready:return error(-32002,'Server not initialized')
        elif method=='tools/list':result={'tools':[{'name':n,'description':d,'inputSchema':m.model_json_schema()} for n,(m,d) in self.methods.items()]}
        elif method=='tools/call':
            name=params.get('name')
            if name not in self.methods:return error(-32602,'Unknown tool')
            try:
                args=self.methods[name][0].model_validate(params.get('arguments',{}));out=getattr(self.tools,name)(**args.model_dump());result={'content':[{'type':'text','text':json.dumps(out,ensure_ascii=False)}],'isError':False}
            except (ValidationError,ValueError,OSError,RuntimeError):result={'content':[{'type':'text','text':'Memory tool rejected the request.'}],'isError':True}
        else:return error(-32601,'Method not found')
        return {'jsonrpc':'2.0','id':ident,'result':result}
    def run(self):
        while True:
            raw=sys.stdin.buffer.readline(65537)
            if not raw:break
            if len(raw)>65536:
                while raw and not raw.endswith(b'\n'):raw=sys.stdin.buffer.readline(65537)
                out={'jsonrpc':'2.0','id':None,'error':{'code':-32600,'message':'Message too large'}}
            else:
                try:
                    msg=json.loads(raw);out=self.dispatch(msg) if isinstance(msg,dict) else {'jsonrpc':'2.0','id':None,'error':{'code':-32600,'message':'Invalid request'}}
                except (ValueError,TypeError):out={'jsonrpc':'2.0','id':None,'error':{'code':-32700,'message':'Parse error'}}
            if out is not None:print(json.dumps(out,ensure_ascii=False),flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument('--seed',type=Path,required=True);p.add_argument('--root',type=Path,default=Path('.chronoseed/mcp'));p.add_argument('--sdk',action='store_true',help='Use optional official MCP Python SDK');p.add_argument('--live-commit',action='store_true');p.add_argument('--auto-commit',type=int,default=0);a=p.parse_args()
    password=os.getenv('CHRONOSEED_SEED_PASSPHRASE')
    if not password:raise SystemExit('Set CHRONOSEED_SEED_PASSPHRASE in the local client environment (never in command arguments).')
    tools=MemoryTools(a.seed,password,a.root,live_commit=a.live_commit or bool(a.auto_commit),auto_commit=a.auto_commit)
    if a.sdk:
        from mcp.server.fastmcp import FastMCP
        server=FastMCP('ChronoSeed')
        @server.tool()
        def memory_query(query:str,max_tokens:int=768)->dict:
            """Query the active mounted seed, without raw chat history."""
            return tools.memory_query(query,max_tokens)
        @server.tool()
        def memory_ingest(content:str,modality:str='note',salience:float=.5)->dict:
            """Stage a local event without mutating the mounted seed."""
            return tools.memory_ingest(content,modality,salience)
        @server.tool()
        def memory_status()->dict:
            """Return mounted identity and pending event counts."""
            return tools.memory_status()
        if tools.live:
            @server.tool()
            def memory_commit()->dict:
                """Atomically commit staged memories and refresh the mounted identity."""
                return tools.memory_commit()
        server.run(transport='stdio')
    else:StdioServer(tools).run()
if __name__=='__main__':main()
