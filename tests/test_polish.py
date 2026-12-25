import io,json
from pathlib import Path
from urllib.parse import urlsplit,unquote
from fastapi.testclient import TestClient
from chronoseed.core.seed_packer import import_seed,encrypt_seed,decrypt_seed
from chronoseed.sync.client import browser_bytes,print_pair_qr,pair_link
from chronoseed.sync.relay_server import create_relay
from tests.test_v100_launch import make_seed,PASS

def test_mobile_codec_and_export(tmp_path,monkeypatch,capsys):
    from chronoseed.cli.chronoseed_cli import main
    root=make_seed(tmp_path,monkeypatch,capsys)
    seed=import_seed(root/'identity.cseed',PASS)
    raw=encrypt_seed(seed,PASS,compression='lzma')
    (root/'identity.cseed').write_bytes(raw)
    out=browser_bytes(raw,PASS)
    assert out!=raw and decrypt_seed(out,PASS)==seed
    assert browser_bytes(out,PASS)==out
    target=tmp_path/'mobile.cseed'
    assert main(['--root',str(root),'export',str(target),'--compression','zlib'])==0
    assert decrypt_seed(target.read_bytes(),PASS)==seed and (root/'identity.cseed').read_bytes()==raw

def test_qr_fragment():
    payload={'relay':'https://relay.example','action':'pull','token':'x'*43,'expires_in':900}
    link=pair_link(payload);u=urlsplit(link)
    parts=u.fragment.removeprefix('pair=').split('~')
    assert not u.query and [unquote(parts[0]),parts[1],parts[2],int(parts[3])]==list(payload.values())
    stream=io.StringIO();print_pair_qr(payload,stream)
    assert len(stream.getvalue().splitlines())>20 and PASS not in stream.getvalue()

def test_relay_health_and_cors():
    from pytest import raises
    with raises(ValueError):create_relay(origins=('*',))
    origin='https://mustafa-elsherif.github.io'
    with TestClient(create_relay(origins=(origin,))) as c:
        assert c.get('/health').json()=={'status':'ok'}
        headers={'Origin':origin,'Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'authorization,content-type'}
        assert c.options('/sync/push',headers=headers).headers['access-control-allow-origin']==origin
        assert c.options('/sync/push',headers=headers|{'Origin':'https://evil.example'}).status_code==400
