"""Explicit encrypted file handoff; no passphrase sent to relay."""
import json,os
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request,urlopen,HTTPRedirectHandler,build_opener
from core.seed_packer import _read_file,atomic_write,MAX_BYTES
from .relay_server import opaque
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise ValueError('Relay redirects are forbidden')
def base_url(value):
    u=urlsplit(value)
    if u.username or u.password or u.query or u.fragment or u.path not in ('','/') or not u.hostname or (u.scheme!='https' and not (u.scheme=='http' and u.hostname in ('127.0.0.1','localhost','::1'))):raise ValueError('Relay requires HTTPS or loopback HTTP')
    return value.rstrip('/')
def call(base,path,token=None,data=None):
    headers={'Authorization':'Bearer '+token} if token else {}
    if data is not None:headers['Content-Type']='application/octet-stream'
    with build_opener(NoRedirect()).open(Request(base_url(base)+path,data=data,headers=headers),timeout=20) as r:
        b=r.read(MAX_BYTES+1)
    if len(b)>MAX_BYTES:raise ValueError('Response too large')
    return b
def pair(root,relay,receive=False,pull=False):
    root=Path(root);pending=root/'pairing.json'
    if pull:
        if pending.is_symlink():raise ValueError('Invalid pairing file')
        d=json.loads(pending.read_text());dest=root/'received.cseed'
        if dest.exists():raise ValueError('received.cseed already exists')
        blob=call(d['relay'],'/sync/pull',d['token'])
        if not opaque(blob):raise ValueError('Invalid seed framing')
        atomic_write(dest,blob,overwrite=False);pending.unlink();return {'received':str(dest),'note':'Authenticate by mounting before replacing any seed'}
    base=base_url(relay);d=json.loads(call(base,'/sync/pair',data=b''))
    if receive:
        if pending.exists():raise ValueError('Existing receive pairing; finish or remove expired pairing')
        atomic_write(pending,json.dumps({'relay':base,'token':d['pull_token']}).encode(),overwrite=False)
        return {'relay':base,'action':'push','token':d['push_token'],'expires_in':d['expires_in']}
    blob=_read_file(root/'identity.cseed')
    if not opaque(blob):raise ValueError('Invalid seed framing')
    call(base,'/sync/push',d['push_token'],blob)
    return {'relay':base,'action':'pull','token':d['pull_token'],'expires_in':d['expires_in']}
