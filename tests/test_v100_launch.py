import json
from pathlib import Path
from fastapi.testclient import TestClient
from chronoseed.core.seed_packer import decrypt_seed
from chronoseed.cli.chronoseed_cli import main
from chronoseed.sync.relay_server import create_relay
from chronoseed.mobile.bridge import create_mobile

PASS='fictional-launch-passphrase';AUTH={'Authorization':'Bearer '+'x'*32}

def make_seed(tmp_path,monkeypatch,capsys):
    monkeypatch.setenv('CHRONOSEED_SEED_PASSPHRASE',PASS);root=tmp_path/'identity';args=['--root',str(root)]
    for cmd in (['init'],['ingest','I prefer Rust','--modality','preference'],['commit']):
        assert main(args+cmd)==0;capsys.readouterr()
    return root

def cap(t):return {'Authorization':'Bearer '+t}

def test_relay_round_trip(tmp_path,monkeypatch,capsys):
    root=make_seed(tmp_path,monkeypatch,capsys);blob=(root/'identity.cseed').read_bytes()
    with TestClient(create_relay()) as c:
        p=c.post('/sync/pair').json();h=cap(p['push_token'])|{'Content-Type':'application/octet-stream'}
        assert c.get('/sync/pull',headers=cap(p['pull_token'])).status_code==409
        assert c.post('/sync/push',headers=h,content=b'plaintext').status_code==422
        assert c.post('/sync/push',headers=h,content=blob).status_code==200
        assert c.post('/sync/push',headers=h,content=blob).status_code==404
        assert c.get('/sync/pull',headers=cap(p['push_token'])).status_code==404
        r=c.get('/sync/pull',headers=cap(p['pull_token']));assert r.content==blob and r.headers['cache-control']=='no-store'
        assert any(a.value=='Rust' for a in decrypt_seed(r.content,PASS).anchors)
        assert c.get('/sync/pull',headers=cap(p['pull_token'])).status_code==404

def test_expiry_and_pair_body():
    now=[0.0]
    with TestClient(create_relay(ttl=3,clock=lambda:now[0],max_pairs=1)) as c:
        assert c.post('/sync/pair',json={'passphrase':'do not send'}).status_code==400
        p=c.post('/sync/pair').json();assert c.post('/sync/pair').status_code==429
        now[0]=4;assert c.get('/sync/pull',headers=cap(p['pull_token'])).status_code==404
        assert c.post('/sync/pair').status_code==200

def test_cli_pair(tmp_path,monkeypatch,capsys):
    root=make_seed(tmp_path,monkeypatch,capsys);client=TestClient(create_relay());import chronoseed.sync.client as m
    def call(base,path,token=None,data=None):
        headers=cap(token) if token else {}
        if data is not None:headers['Content-Type']='application/octet-stream'
        r=client.request('POST' if data is not None else 'GET',path,headers=headers,content=data);assert r.status_code==200;return r.content
    monkeypatch.setattr(m,'call',call);args=['--root',str(root),'pair','--relay','http://127.0.0.1:8766']
    assert main(args)==0;p=json.loads(capsys.readouterr().out);assert p['action']=='pull' and PASS not in json.dumps(p)
    assert call(p['relay'],'/sync/pull',p['token'])==(root/'identity.cseed').read_bytes()
    assert main(args+['--receive'])==0;p=json.loads(capsys.readouterr().out);assert p['action']=='push'
    call(p['relay'],'/sync/push',p['token'],(root/'identity.cseed').read_bytes());assert main(['--root',str(root),'pair','--pull'])==0
    assert (root/'received.cseed').read_bytes()==(root/'identity.cseed').read_bytes()

def test_mobile_bridge(tmp_path,monkeypatch,capsys):
    root=make_seed(tmp_path,monkeypatch,capsys)
    with TestClient(create_mobile(root,PASS,token='x'*32)) as c:
        assert c.get('/mobile/status').status_code==401
        assert c.get('/mobile/status',headers=AUTH).json()['active_anchors']==1
        assert c.post('/mobile/ingest',headers=AUTH,json={'content':'I prefer Java','modality':'preference','salience':.99}).status_code==200
        assert c.post('/mobile/commit',headers=AUTH,json={}).json()['committed']==1
        assert 'Java' in c.post('/mobile/query',headers=AUTH,json={'query':'language'}).json()['answer']
        b=c.get('/mobile/export',headers=AUTH).content;assert any(a.value=='Java' and a.status=='active' for a in decrypt_seed(b,PASS).anchors)
        assert c.get('/mobile/status',headers=AUTH|{'Host':'evil.example'}).status_code==400

def test_pwa_assets(tmp_path,monkeypatch,capsys):
    root=make_seed(tmp_path,monkeypatch,capsys)
    with TestClient(create_mobile(root,PASS,token='x'*32)) as c:
        r=c.get('/');assert r.status_code==200 and 'Content-Security-Policy' in r.headers and 'Mount seed' in r.text
        m=c.get('/manifest.json').json();assert m['display']=='standalone' and m['start_url']=='./'
        for icon in m['icons']:assert c.get('/'+icon['src']).content.startswith(b'\x89PNG')
        for name in ('app.js','crypto.js','style.css','sw.js','icon-180.png'):assert c.get('/'+name).status_code==200
        sw=c.get('/sw.js').text;assert "r.headers.has('authorization')" in sw and '/mobile/' not in sw
