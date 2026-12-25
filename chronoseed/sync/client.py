"""Explicit encrypted file handoff; no passphrase sent to relay."""
import json,os
from pathlib import Path
from urllib.parse import urlsplit,quote
from urllib.request import Request,urlopen,HTTPRedirectHandler,build_opener
from chronoseed.core.seed_packer import _read_file,atomic_write,MAX_BYTES,decrypt_seed,encrypt_seed,MAGIC_COMPRESSED,HEADER_LEN,_key
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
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
def browser_bytes(blob,passphrase):
    """Authenticate and preserve an existing zlib envelope; otherwise re-encrypt locally."""
    seed=decrypt_seed(blob,passphrase)
    if blob.startswith(MAGIC_COMPRESSED):
        header=blob[:HEADER_LEN]
        plain=AESGCM(_key(passphrase,header[7:23])).decrypt(header[-12:],blob[HEADER_LEN:],header)
        if plain.startswith(b'Z'):return blob
    return encrypt_seed(seed,passphrase,compression='zlib')

def pair_link(payload):
    # Fragment is not sent in HTTP requests. The PWA removes it immediately.
    return 'https://chronoseed-app.onrender.com/#pair='+quote(payload['relay'],safe=':/').replace('~','%7E')+'~'+payload['action']+'~'+payload['token']+'~'+str(int(payload['expires_in']))

def print_pair_qr(payload,stream):
    import qrcode
    qr=qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M,box_size=1,border=4)
    qr.add_data(pair_link(payload));qr.make(fit=True)
    print('Scan privately; this is a single-use transfer capability, not your passphrase.',file=stream)
    qr.print_ascii(out=stream,tty=stream.isatty(),invert=True)

def pair(root,relay,receive=False,pull=False,*,passphrase=None):
    root=Path(root);pending=root/'pairing.json'
    if pull:
        if pending.is_symlink():raise ValueError('Invalid pairing file')
        d=json.loads(pending.read_text());dest=root/'received.cseed'
        if dest.exists():raise ValueError('received.cseed already exists')
        blob=call(d['relay'],'/sync/pull',d['token'])
        if not opaque(blob):raise ValueError('Invalid seed framing')
        atomic_write(dest,blob,overwrite=False);pending.unlink();return {'received':str(dest),'note':'Authenticate by mounting before replacing any seed'}
    base=base_url(relay)
    if not receive:
        if passphrase is None:raise ValueError('Passphrase required for mobile-compatible export')
        blob=browser_bytes(_read_file(root/'identity.cseed'),passphrase)
        if not opaque(blob):raise ValueError('Invalid seed framing')
    d=json.loads(call(base,'/sync/pair',data=b''))
    if receive:
        if pending.exists():raise ValueError('Existing receive pairing; finish or remove expired pairing')
        atomic_write(pending,json.dumps({'relay':base,'token':d['pull_token']}).encode(),overwrite=False)
        return {'relay':base,'action':'push','token':d['push_token'],'expires_in':d['expires_in']}
    call(base,'/sync/push',d['push_token'],blob)
    return {'relay':base,'action':'pull','token':d['pull_token'],'expires_in':d['expires_in']}
