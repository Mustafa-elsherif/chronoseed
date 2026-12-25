from datetime import datetime,timezone
import json,os,sys,subprocess,sqlite3
import numpy as np
import pytest
from fastapi.testclient import TestClient
from chronoseed.core.ingestion import MemoryStore,MemoryEvent,Claim,embedding_for
from chronoseed.core.semantic import NLIScores,load_embedding,load_nli,project96
from chronoseed.core.consolidation import run_sleep_cycle
from chronoseed.core.seed_packer import SeedPacker,build_seed,import_seed
from chronoseed.core.adapter import training_pairs,export_peft_lora_config,MockAdapter
from chronoseed.api.main import create_app
from chronoseed.integrations.mcp_server import MemoryTools,StdioServer
from examples.benchmark_realistic import run
NOW=datetime(2026,1,1,tzinfo=timezone.utc);PASS='correct-horse-storage-key';TOKEN='local-test-token-1234567890'
def event(text,id='a',ts='2024-01-01T00:00:00Z'):
    return MemoryEvent(id=id,timestamp=ts,modality='preference',content=text,salience_score=.99)
class Emb:
    name='test-double-semantic-192'
    def encode(self,text):return np.ones(192,dtype=np.float32)
class NLI:
    name='test-double-nli'
    def score(self,a,b):return NLIScores(.01,.01,.98) if 'ditched' in b or 'no longer' in b else NLIScores(.01,.98,.01)

def test_semantic_interfaces(tmp_path):
    s=MemoryStore(tmp_path/'db.sqlite',embedding_provider=Emb(),nli_provider=NLI());s.ingest(event('I prefer Python'))
    r=s.ingest(event('I no longer use that language;'.rstrip(';'),'b','2025-12-01T00:00:00Z'))
    assert any(x.get('method')=='nli' for x in r['conflicts']);run_sleep_cycle(s,NOW)
    edges=[x[2] for x in s.graph().edges(data=True)];assert any(e['status']=='superseded' and e['value']=='Python' for e in edges);assert any(e['status']=='active' and 'no longer' in e['value'] for e in edges)
    assert project96(np.ones(192)).shape==(96,)

def test_unstructured_language_switch(tmp_path):
    s=MemoryStore(tmp_path/'db.sqlite');s.ingest(event('I prefer Python'));r=s.ingest(event('I dropped Python for Rust because of speed','b','2025-12-01T00:00:00Z'));assert r['conflicts'];run_sleep_cycle(s,NOW);assert any(a.value=='Rust' and a.status=='active' for a in build_seed(s).anchors)

def test_missing_weights(tmp_path):
    assert load_embedding(str(tmp_path/'absent')).name=='feature-hash-96';assert load_nli(str(tmp_path/'absent')) is None
    with pytest.raises(ValueError):NLIScores(.8,.8,.1)

def test_encrypted_at_rest_and_wrong_key(tmp_path):
    p=tmp_path/'db.sqlite';s=MemoryStore(p,passphrase=PASS);e=event('My favorite editor is SECRET_CANARY_872');s.ingest(e)
    assert b'SECRET_CANARY_872' not in p.read_bytes();assert b'favorite editor' not in p.read_bytes()
    run_sleep_cycle(s,NOW,wipe_raw_after_consolidation=False);assert s.counts()['raw']==1;assert build_seed(s).anchors[0].value=='SECRET_CANARY_872';assert b'SECRET_CANARY_872' not in p.read_bytes();assert not p.with_name(p.name+'.key').exists()
    with pytest.raises(ValueError):MemoryStore(p,passphrase='wrong-passphrase-123')
    s2=MemoryStore(p,passphrase=PASS);assert s2.graph().number_of_edges()==1;run_sleep_cycle(s2,NOW);assert s2.counts()['raw']==0;assert build_seed(s2).anchors

def test_ciphertext_tamper(tmp_path):
    s=MemoryStore(tmp_path/'db.sqlite',passphrase=PASS);s.ingest(event('I prefer Python'));run_sleep_cycle(s,NOW)
    with s.transaction() as c:
        old=c.execute("SELECT value FROM meta WHERE key='graph'").fetchone()[0];idx=20;c.execute("UPDATE meta SET value=? WHERE key='graph'",(old[:idx]+('A' if old[idx]!='A' else 'B')+old[idx+1:],))
    with pytest.raises(ValueError):s.graph()

def test_wipe_endpoint(tmp_path):
    with TestClient(create_app(tmp_path,token=TOKEN,storage_passphrase=PASS)) as c:
        h={'Authorization':'Bearer '+TOKEN};assert c.post('/ingest',headers=h,json=event('I prefer Python').model_dump(mode='json')).status_code==200
        assert c.post('/consolidate',headers=h,json={'as_of':NOW.isoformat(),'wipe_raw_after_consolidation':False}).json()['raw_deleted']==0
        assert c.post('/seed/export',headers=h,json={'filename':'test.cseed','passphrase':PASS}).status_code==200
        assert c.post('/consolidate',headers=h,json={'as_of':NOW.isoformat(),'wipe_raw_after_consolidation':True}).json()['raw_deleted']==1

def seed_file(tmp_path):
    s=MemoryStore(tmp_path/'origin.sqlite');s.ingest(event('I prefer Python'));s.ingest(event('I switched to Rust','b','2025-12-01T00:00:00Z'));run_sleep_cycle(s,NOW);p=tmp_path/'identity.cseed';SeedPacker(s).export_seed(p,PASS);return p

def test_mcp_stdio_actual_process(tmp_path):
    p=seed_file(tmp_path);messages=[{'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2025-11-25','capabilities':{},'clientInfo':{'name':'test','version':'1'}}},{'jsonrpc':'2.0','method':'notifications/initialized'},{'jsonrpc':'2.0','id':2,'method':'tools/list'},{'jsonrpc':'2.0','id':3,'method':'tools/call','params':{'name':'memory_query','arguments':{'query':'Which language?','max_tokens':256}}},{'jsonrpc':'2.0','id':4,'method':'tools/call','params':{'name':'memory_ingest','arguments':{'content':'I prefer Java','modality':'preference','salience':.9}}},{'jsonrpc':'2.0','id':5,'method':'tools/call','params':{'name':'memory_status','arguments':{}}}]
    r=subprocess.run([sys.executable,'-m','chronoseed.integrations.mcp_server','--seed',str(p),'--root',str(tmp_path/'mcp')],input='\n'.join(map(json.dumps,messages))+'\n',text=True,capture_output=True,env={**os.environ,'CHRONOSEED_SEED_PASSPHRASE':PASS},timeout=15,check=True);out={x['id']:x['result'] for x in map(json.loads,r.stdout.splitlines())};assert len(out[2]['tools'])==3;assert 'Rust' in out[3]['content'][0]['text'];assert json.loads(out[4]['content'][0]['text'])['staged'];assert json.loads(out[5]['content'][0]['text'])['pending']==1

def test_training_pairs_and_lora_config(tmp_path):
    seed=import_seed(seed_file(tmp_path),PASS);pairs=training_pairs(seed);assert len(pairs)==2 and 'Rust' in json.dumps(pairs) and 'Python' not in json.dumps(pairs);assert export_peft_lora_config()['task_type']=='CAUSAL_LM'
    with pytest.raises(ValueError):export_peft_lora_config(rank=0)

def test_diverse_benchmark():
    r=run();assert r['events']>=30 and r['contradiction_resolution_accuracy_pct']>=90 and r['recall_at_3_pct']>=90;assert r['compression_ratio']>0

def test_seed_wire_backward_compatible(tmp_path):
    seed=import_seed(seed_file(tmp_path),PASS);assert seed.metadata.schema_version=='1.0';a=MockAdapter();a.seed=seed;assert 'Rust' in a.query('language')['answer']
