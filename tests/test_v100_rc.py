import json,sys,os,subprocess
from pathlib import Path
from datetime import datetime,timezone
import numpy as np
import pytest
from chronoseed.core.semantic import CachedEmbedding,NLIGate,NLIScores
from chronoseed.core.ingestion import MemoryStore,MemoryEvent
from chronoseed.core.consolidation import run_sleep_cycle
from chronoseed.core.seed_packer import SeedPacker,build_seed,encrypt_seed,decrypt_seed,import_seed,SeedError
from chronoseed.integrations.mcp_server import MemoryTools
from examples.nli_calibration_eval import CAL,TEST,LABELS
from chronoseed.cli.chronoseed_cli import main
PASS='release-test-only-password'
class Fake:
    name='fake'
    def __init__(self):self.calls=0
    def encode(self,text):self.calls+=1;return np.ones(4,np.float32)

def test_cache_lru():
    p=Fake();c=CachedEmbedding(p,2);x=c.encode('a');x[0]=99;assert c.encode('a')[0]==1 and p.calls==1
    c.encode('b');c.encode('c');c.encode('a');assert p.calls==4 and c.hits==1;c.clear();c.encode('a');assert p.calls==5

def test_gate():
    g=NLIGate(.45,.5,.6)
    assert g.classify(.1,NLIScores(.01,.01,.98))=='neutral'
    assert g.classify(.8,NLIScores(.05,.32,.63))=='neutral'
    assert g.classify(.8,NLIScores(.01,.01,.98))=='contradiction'
    assert g.classify(.8,NLIScores(.98,.01,.01))=='entailment'
    assert all(len(CAL[k])==len(TEST[k])==10 for k in LABELS)

def seed(tmp):
    s=MemoryStore(tmp/'original.sqlite');s.ingest(MemoryEvent(timestamp='2024-01-01T00:00:00Z',content='I prefer Python',modality='preference',salience_score=.99));s.ingest(MemoryEvent(timestamp='2025-12-01T00:00:00Z',content='I prefer Rust',modality='preference',salience_score=.99));run_sleep_cycle(s,datetime(2026,1,1,tzinfo=timezone.utc));p=tmp/'identity.cseed';SeedPacker(s).export_seed(p,PASS,compression='none');return s,p

def test_profiles_roundtrip(tmp_path):
    s,p=seed(tmp_path);full=build_seed(s);compact=build_seed(s,profile='compact')
    assert len(full.anchors)==2 and len(compact.anchors)==1 and compact.anchors[0].value=='Rust'
    assert import_seed(p,PASS).metadata.schema_version=='1.0'
    for codec in ('none','zlib','lzma','zstd'):
        data=encrypt_seed(full,PASS,compression=codec);assert decrypt_seed(data,PASS)==full
        with pytest.raises(SeedError):decrypt_seed(data[:-1]+bytes([data[-1]^1]),PASS)
    assert len(encrypt_seed(compact,PASS))<len(encrypt_seed(full,PASS,compression='none'))

def test_commit_hot_reload(tmp_path):
    _,p=seed(tmp_path);t=MemoryTools(p,PASS,tmp_path/'staged');t.memory_ingest('I prefer Java','preference',.99);assert 'Rust' in t.memory_query('language')['answer'];assert t.memory_commit()['committed']==1
    assert 'Java' in t.memory_query('language')['answer'] and t.memory_status()['pending']==0
    fresh=MemoryTools(p,PASS,tmp_path/'staged');assert 'Java' in fresh.memory_query('language')['answer'];assert {a.value for a in fresh.adapter.seed.anchors if a.status=='superseded'}=={'Python','Rust'}
    assert fresh.memory_commit()['committed']==0

def test_failed_replace_recovery(tmp_path,monkeypatch):
    _,p=seed(tmp_path);t=MemoryTools(p,PASS,tmp_path/'staged');t.memory_ingest('I prefer Java','preference',.99);old=p.read_bytes()
    import chronoseed.core.live_commit as m
    with monkeypatch.context() as patch:
        patch.setattr(m,'atomic_write',lambda *a,**kw:(_ for _ in ()).throw(OSError('injected')))
        with pytest.raises(OSError):t.memory_commit()
    assert p.read_bytes()==old and t.memory_status()['pending']==1;assert t.memory_commit()['committed']==1

def test_crash_after_replace(tmp_path,monkeypatch):
    _,p=seed(tmp_path);t=MemoryTools(p,PASS,tmp_path/'staged');t.memory_ingest('I prefer Java','preference',.99)
    import chronoseed.core.live_commit as m
    original=m.atomic_write
    def fail(*a,**kw):original(*a,**kw);raise OSError('crash after replace')
    with monkeypatch.context() as patch:
        patch.setattr(m,'atomic_write',fail)
        with pytest.raises(OSError):t.memory_commit()
    fresh=MemoryTools(p,PASS,tmp_path/'staged');assert fresh.memory_status()['pending']==0 and 'Java' in fresh.memory_query('language')['answer']
    assert fresh.memory_commit()['committed']==0

def test_cli(tmp_path,monkeypatch,capsys):
    monkeypatch.setenv('CHRONOSEED_SEED_PASSPHRASE',PASS);args=['--root',str(tmp_path/'cli')]
    for cmd in (['init'],['ingest','I prefer Rust','--modality','preference','--salience','.99'],['commit'],['status'],['query','Which language?'],['mcp-config']):
        assert main(args+cmd)==0;result=json.loads(capsys.readouterr().out)
        if cmd[0]=='query':assert 'Rust' in result['answer']
        if cmd[0]=='mcp-config':assert PASS not in json.dumps(result) and '--live-commit' in result['mcpServers']['chronoseed']['args']

def test_mcp_commit_discovery(tmp_path):
    _,p=seed(tmp_path);from chronoseed.integrations.mcp_server import StdioServer
    s=StdioServer(MemoryTools(p,PASS,tmp_path/'staged'));s.dispatch({'jsonrpc':'2.0','id':1,'method':'initialize','params':{}});s.dispatch({'jsonrpc':'2.0','method':'notifications/initialized'});r=s.dispatch({'jsonrpc':'2.0','id':2,'method':'tools/list'});assert 'memory_commit' in {t['name'] for t in r['result']['tools']}

def test_cross_instance_refresh(tmp_path):
    _,p=seed(tmp_path);a=MemoryTools(p,PASS,tmp_path/'staged');b=MemoryTools(p,PASS,tmp_path/'staged');a.memory_ingest('I prefer Java','preference',.99);b.memory_commit();assert 'Java' in a.memory_query('language')['answer']

