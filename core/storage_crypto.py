"""Authenticated field encryption; plaintext metadata is limited to IDs/times/weights."""
from __future__ import annotations
import base64, hashlib, hmac, os, secrets
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes
from cryptography.exceptions import InvalidTag

ITERATIONS = 600_000

def derive_key(passphrase: str, salt: bytes) -> bytes:
    if not 12 <= len(passphrase) <= 1024:
        raise ValueError('Passphrase must contain 12–1024 characters')
    return PBKDF2HMAC(algorithm=hashes.SHA256(),length=32,salt=salt,iterations=ITERATIONS).derive(passphrase.encode())

class StorageCipher:
    def __init__(self,path:Path,passphrase:str|None=None):
        # Local convenience key is NOT protection against theft of the entire directory.
        keyfile=path.with_name(path.name+'.key')
        if passphrase is None:
            if keyfile.is_symlink(): raise ValueError('Key symlink forbidden')
            try:
                fd=os.open(keyfile,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            except FileExistsError: pass
            else:
                with os.fdopen(fd,'w') as f: f.write(secrets.token_urlsafe(48));f.flush();os.fsync(f.fileno())
            fd=os.open(keyfile,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
            with os.fdopen(fd) as f:passphrase=f.read(1025).strip()
        saltfile=path.with_name(path.name+'.salt')
        if saltfile.is_symlink():raise ValueError('Salt symlink forbidden')
        try:fd=os.open(saltfile,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        except FileExistsError:pass
        else:
            with os.fdopen(fd,'wb') as f:f.write(os.urandom(16));f.flush();os.fsync(f.fileno())
        fd=os.open(saltfile,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
        with os.fdopen(fd,'rb') as f:salt=f.read(17)
        if len(salt)!=16:raise ValueError('Invalid storage salt')
        key=derive_key(passphrase,salt);self.aes=AESGCM(key);self.index_key=hmac.digest(key,b'chronoseed-index-v2','sha256')
    def index(self,value:str)->str:return hmac.new(self.index_key,value.encode(),hashlib.sha256).hexdigest()
    def seal(self,value:str,aad:str)->str:
        nonce=os.urandom(12);return 'enc2:'+base64.b64encode(nonce+self.aes.encrypt(nonce,value.encode(),aad.encode())).decode()
    def open(self,value:str,aad:str)->str:
        if not value.startswith('enc2:'):raise ValueError('Legacy plaintext store requires explicit migration')
        try:
            b=base64.b64decode(value[5:],validate=True);return self.aes.decrypt(b[:12],b[12:],aad.encode()).decode()
        except (InvalidTag,ValueError,UnicodeError) as e:raise ValueError('Local storage authentication failed') from e
