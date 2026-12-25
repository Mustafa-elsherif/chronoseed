"""End-to-end 2024→2026 lifecycle, encryption, portability and failure cases."""
from datetime import datetime, timezone
from pathlib import Path
import shutil
import json
import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from chronoseed.core.ingestion import MemoryEvent, Claim, MemoryStore, DIM, embedding_for
from chronoseed.core.consolidation import run_sleep_cycle, SleepConfig, decay
from chronoseed.core.seed_packer import SeedPacker, SeedError, import_seed, encrypt_seed, decrypt_seed, build_seed
from chronoseed.core.adapter import MockAdapter, ContextInjector, OpenAICompatibleAdapter
from chronoseed.api.main import create_app

PASS = 'test-only-correct-horse-chronoseed'
TOKEN = 'test-only-local-token-1234567890'
AUTH = {'Authorization': 'Bearer ' + TOKEN}
NOW = datetime(2026, 12, 25, tzinfo=timezone.utc)


def event(id, ts, content, salience=.85, modality='preference', claim=None):
    return MemoryEvent(id=id,timestamp=ts,content=content,salience_score=salience,modality=modality,claim=claim)


def history():
    return [event('py-1','2024-01-01T00:00:00Z','I prefer Python'),
            event('py-2','2024-07-01T00:00:00Z','I prefer Python'),
            event('trivia','2024-02-01T00:00:00Z','My favorite snack is chips',.08),
            event('raw','2024-03-01T00:00:00Z','RAW_TRANSCRIPT_CANARY_9a3f9',.03,'text'),
            event('rust-1','2026-01-03T00:00:00Z','I switched to Rust'),
            event('rust-2','2026-11-30T00:00:00Z','I prefer Rust'),
            event('name','2026-12-20T00:00:00Z','My name is Alex',.9,'fact')]


@pytest.fixture
def packed(tmp_path):
    s=MemoryStore(tmp_path/'source.sqlite','alice')
    for e in history(): s.ingest(e)
    r=run_sleep_cycle(s,NOW)
    p=tmp_path/'identity.cseed';seed=SeedPacker(s).export_seed(p,PASS)
    return s,r,p,seed


def test_two_year_portability(packed,tmp_path):
    store,report,path,seed=packed
    assert report['pruned']==1 and report['merged']==2 and report['superseded']==1
    assert store.counts()['raw']==0
    graph=store.graph();edges=list(graph.edges(data=True,keys=True)); assert len(edges)==3
    python=next(e[3] for e in edges if e[3]['value']=='Python')
    rust=next(e[3] for e in edges if e[3]['value']=='Rust')
    assert python['status']=='superseded' and python['valid_to']=='2026-01-03T00:00:00.000000Z'
    assert rust['status']=='active' and rust['authority']>python['authority']
    assert not any(e[3]['value']=='chips' for e in edges)
    assert b'Rust' not in path.read_bytes() and b'RAW_TRANSCRIPT_CANARY' not in path.read_bytes()
    assert 'RAW_TRANSCRIPT_CANARY' not in seed.model_dump_json()
    assert 'chips' not in seed.model_dump_json()
    fresh=MockAdapter();fresh.load(path,PASS)
    result=fresh.query('Which programming language do I prefer?')
    assert 'Rust' in result['answer'] and 'Python' not in result['answer']
    assert all(a['value']!='Python' for a in result['kernel']['anchors'])
    assert fresh.seed.graph().number_of_edges()==3
    assert 'Alex' in fresh.query('What is my name?')['answer']
    assert 'does not contain' in fresh.query('What is my shoe size?')['answer']
    assert MemoryStore(store.path,'alice').graph().number_of_edges()==3


def test_conflict_on_ingest(tmp_path):
    s=MemoryStore(tmp_path/'db.sqlite');s.ingest(history()[0]);r=s.ingest(history()[4]);assert r['conflicts'][0]['value']=='Python'
    assert s.ingest(history()[4])['duplicate']
    with pytest.raises(ValueError):s.ingest(event('rust-1','2026-01-03T00:00:00Z','I prefer Java'))


def test_out_of_order_and_reversion(tmp_path):
    s=MemoryStore(tmp_path/'db.sqlite')
    for e in [event('c','2026-01-01T00:00:00Z','I prefer Python'),event('a','2024-01-01T00:00:00Z','I prefer Python'),event('b','2025-01-01T00:00:00Z','I switched to Rust')]:s.ingest(e)
    run_sleep_cycle(s,NOW)
    edges=sorted([e[2] for e in s.graph().edges(data=True)],key=lambda x:x['valid_from'])
    assert [x['value'] for x in edges]==['Python','Rust','Python']
    assert [x['status'] for x in edges]==['superseded','superseded','active']
    assert edges[0]['valid_to']==edges[1]['valid_from']


def test_pruned_tombstone(tmp_path):
    s=MemoryStore(tmp_path/'db.sqlite');s.ingest(history()[2]);run_sleep_cycle(s,NOW)
    r=s.ingest(event('late','2025-01-01T00:00:00Z','My favorite snack is chips',1))
    assert r['ignored_forgotten_history'];run_sleep_cycle(s,NOW)
    assert s.graph().number_of_edges()==0


def test_decay_and_reinforcement(tmp_path):
    cfg=SleepConfig();assert decay(.3,600,0,cfg)<decay(.3,0,0,cfg)
    assert decay(.3,600,4,cfg)>decay(.3,600,0,cfg)
    s=MemoryStore(tmp_path/'db.sqlite');s.ingest(history()[2]);assert s.reinforce('trivia')
    run_sleep_cycle(s,NOW);assert s.graph().number_of_edges()==1


def test_future_and_backward_sleep(tmp_path):
    s=MemoryStore(tmp_path/'db.sqlite');s.ingest(event('f','2027-01-01T00:00:00Z','I prefer Rust'))
    run_sleep_cycle(s,NOW);assert s.counts()['raw']==1
    with pytest.raises(ValueError):build_seed(s)
    with pytest.raises(ValueError):run_sleep_cycle(s,datetime(2025,1,1,tzinfo=timezone.utc))


def test_envelope_wrong_password_and_tamper(packed):
    _,_,path,seed=packed;blob=path.read_bytes()
    with pytest.raises(SeedError):import_seed(path,'wrong-password-123456')
    modified=bytearray(blob);modified[-1]^=1
    with pytest.raises(SeedError):decrypt_seed(bytes(modified),PASS)
    with pytest.raises(SeedError):decrypt_seed(b'CSEED',PASS)
    assert encrypt_seed(seed,PASS)!=encrypt_seed(seed,PASS)
    forged=seed.model_copy(deep=True);forged.micro_adapter.A[0][0]=.5
    with pytest.raises(SeedError):encrypt_seed(forged,PASS)


def test_failed_load_preserves_mount(packed):
    _,_,path,_=packed;a=MockAdapter();a.load(path,PASS)
    with pytest.raises(SeedError):a.load(path,'wrong-password-123456')
    assert 'Rust' in a.query('What programming language?')['answer']


def test_no_overwrite(packed):
    s,_,p,_=packed
    with pytest.raises(FileExistsError):SeedPacker(s).export_seed(p,PASS)
    assert import_seed(p,PASS).metadata.owner_id=='alice'


def test_projection_and_budget(packed):
    _,_,path,_=packed;a=MockAdapter(ContextInjector(250));a.load(path,PASS)
    result=a.query('Which language?');assert result['budget_used']<=250 and 'Rust' in result['answer']
    vector=embedding_for('programming language Rust');out=a.project(vector);assert out.shape==(DIM,) and np.isfinite(out).all() and not np.allclose(out,vector)
    with pytest.raises(ValueError):a.peft_state_dict('q_proj')
    torch=pytest.importorskip('torch');layer=torch.nn.Linear(DIM,DIM,bias=False);x=torch.tensor(vector)
    original=layer(x).detach();hook=a.attach_projection(layer,allow_untrained_projection=True);changed=layer(x).detach();hook.remove()
    assert not torch.allclose(original,changed) and torch.allclose(original,layer(x))
    state=a.peft_state_dict('memory_projection',allow_untrained_projection=True)
    assert state['base_model.model.memory_projection.lora_A.weight'].shape==(4,DIM)


def test_schema_and_local_provider():
    with pytest.raises(ValidationError):event('x','2024-01-01T00:00:00','I prefer Rust')
    with pytest.raises(ValidationError):MemoryEvent(timestamp=NOW,modality='text',content='x',embedding=[0]*DIM)
    with pytest.raises(ValueError):OpenAICompatibleAdapter('https://example.com/v1','test')
    assert OpenAICompatibleAdapter('http://127.0.0.1:11434/v1','test').url.endswith('/chat/completions')


def test_full_api_fresh_process_style(tmp_path):
    with TestClient(create_app(tmp_path/'a','alice',token=TOKEN)) as c:
        assert c.post('/query',json={'query':'language'}).status_code==401
        for e in history():assert c.post('/ingest',json=e.model_dump(mode='json'),headers=AUTH).status_code==200
        r=c.post('/consolidate',json={'as_of':NOW.isoformat()},headers=AUTH);assert r.status_code==200 and r.json()['pruned']==1
        req={'filename':'portable.cseed','passphrase':PASS};assert c.post('/seed/export',json=req,headers=AUTH).status_code==200
        assert c.post('/seed/export',json=req,headers=AUTH).status_code==409
        assert c.post('/seed/load',json={'filename':'../x.cseed','passphrase':PASS},headers=AUTH).status_code==422
        assert c.post('/seed/load',json={'filename':'x.cseed','passphrase':'short'},headers=AUTH).json()=={'detail':'Invalid request schema'}
        assert c.post('/query',content=b'x'*65537,headers=AUTH).status_code==413
    with TestClient(create_app(tmp_path/'b','different-local-owner',token=TOKEN)) as c:
        shutil.copyfile(tmp_path/'a'/'seeds'/'portable.cseed',tmp_path/'b'/'seeds'/'portable.cseed')
        assert c.get('/status',headers=AUTH).json()['store']['observations']==0
        assert c.post('/seed/load',json=req,headers=AUTH).status_code==200
        response=c.post('/query',json={'query':'Which programming language do I prefer?'},headers=AUTH)
        assert response.status_code==200 and 'Rust' in response.json()['answer']
        assert c.post('/seed/unload',headers=AUTH).json()['mounted'] is False
        assert c.post('/query',json={'query':'language'},headers=AUTH).status_code==400


def test_reinforcement_requires_fresh_sleep(tmp_path):
    s=MemoryStore(tmp_path/'db.sqlite');s.ingest(history()[0]);run_sleep_cycle(s,NOW)
    assert s.reinforce('py-1')
    with pytest.raises(ValueError):build_seed(s)
    run_sleep_cycle(s,NOW);assert build_seed(s).anchors[0].reinforcement==1


def test_owner_binding(tmp_path):
    path=tmp_path/'db.sqlite';MemoryStore(path,'alice')
    with pytest.raises(ValueError):MemoryStore(path,'bob')


def test_json_schema_and_strict_timestamp():
    schema=MemoryEvent.model_json_schema();assert 'embedding' in schema['properties']
    with pytest.raises(ValidationError):MemoryEvent(timestamp=1700000000,modality='text',content='x')
    assert event('x','2026-01-01T02:00:00+02:00','I prefer Rust').model_dump(mode='json')['timestamp']=='2026-01-01T00:00:00.000000Z'


def test_auto_sleep(tmp_path):
    import time
    with TestClient(create_app(tmp_path/'auto',token=TOKEN,sleep_interval=.05)) as c:
        e=event('auto','2024-01-01T00:00:00Z','My favorite snack is chips',.01)
        assert c.post('/ingest',json=e.model_dump(mode='json'),headers=AUTH).status_code==200
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            d=c.get('/status',headers=AUTH).json()
            if d['last_automatic_sleep'] and d['store']['raw']==0:break
            time.sleep(.04)
        assert d['store']['raw']==0 and d['last_automatic_sleep'] is not None and d['scheduler_error'] is None


def test_host_guard_and_no_validation_leak(tmp_path):
    with TestClient(create_app(tmp_path/'api',token=TOKEN)) as c:
        assert c.get('/health',headers={'Host':'evil.invalid'}).status_code==400
        secret='sensitive-passphrase'
        r=c.post('/seed/load',json={'filename':'bad/name.cseed','passphrase':secret},headers=AUTH)
        assert r.status_code==422 and secret not in r.text


def test_openai_compatible_payload_only_kernel(packed):
    from unittest.mock import Mock
    _,_,path,_=packed;a=OpenAICompatibleAdapter('http://127.0.0.1:11434/v1','local-model');a.load(path,PASS)
    response=Mock();response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=False)
    response.read.return_value=b'{"choices":[{"message":{"content":"Rust"}}]}'
    a.opener=Mock();a.opener.open.return_value=response
    assert a.query('Which programming language?')['answer']=='Rust'
    req=a.opener.open.call_args.args[0];body=json.loads(req.data)
    data=json.loads(body['messages'][1]['content'])
    assert data['memory_data']['anchors'] and 'Rust' in json.dumps(data) and 'Python' not in json.dumps(data)
    assert 'RAW_TRANSCRIPT_CANARY' not in req.data.decode()
