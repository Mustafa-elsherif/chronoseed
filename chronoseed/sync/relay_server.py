"""Volatile, bounded ciphertext relay. Capabilities authorize one upload and one download."""
from __future__ import annotations
import argparse, asyncio, hashlib, secrets, threading, time, os
from urllib.parse import urlsplit
from contextlib import asynccontextmanager
from dataclasses import dataclass
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response
from fastapi.middleware.cors import CORSMiddleware
from chronoseed.core.seed_packer import MAGIC,MAGIC_COMPRESSED,HEADER_LEN,MAX_BYTES

@dataclass
class Transfer:
    expires: float
    push: str
    pull: str
    blob: bytes|None=None

def opaque(blob: bytes)->bool:
    # Framing only. The recipient authenticates the AES-GCM tag with its key.
    return HEADER_LEN+16 < len(blob)<=MAX_BYTES and blob.startswith((MAGIC,MAGIC_COMPRESSED))

def digest(token: str)->str:return hashlib.sha256(token.encode()).hexdigest()

def create_relay(*,ttl:float=900,clock=time.monotonic,origins:tuple[str,...]=(),max_pairs:int=32,max_total:int=32*1024*1024)->FastAPI:
    if not 0<ttl<=900 or not 1<=max_pairs<=256 or max_total<1:raise ValueError('Invalid relay limits')
    for origin in origins:
        u=urlsplit(origin)
        if u.scheme not in ('https','http') or not u.hostname or u.username or u.password or u.path or u.query or u.fragment or '*' in origin or (u.scheme=='http' and u.hostname not in ('127.0.0.1','localhost','::1')):raise ValueError('Use exact HTTPS origins or loopback HTTP origins')
    slots:dict[str,Transfer]={};lock=threading.RLock()
    def prune():
        for k in list(slots):
            if slots[k].expires<=clock():del slots[k]
    @asynccontextmanager
    async def lifespan(app):
        async def cleanup():
            while True:
                await asyncio.sleep(min(ttl,5))
                with lock:prune()
        task=asyncio.create_task(cleanup())
        try:yield
        finally:
            task.cancel()
            try:await task
            except asyncio.CancelledError:pass
            with lock:slots.clear()
    app=FastAPI(title='ChronoSeed ciphertext relay',docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
    if origins:app.add_middleware(CORSMiddleware,allow_origins=list(origins),allow_methods=['POST','GET'],allow_headers=['Authorization','Content-Type'])
    @app.middleware('http')
    async def nocache(request,call_next):
        response=await call_next(request);response.headers['Cache-Control']='no-store';response.headers['X-Content-Type-Options']='nosniff';return response
    def token(request):
        h=request.headers.get('authorization','')
        if not h.startswith('Bearer ') or not 40<=len(h[7:])<=100:raise HTTPException(401,'Missing transfer capability')
        return digest(h[7:])
    @app.get('/health')
    def health():return {'status':'ok'}
    @app.post('/sync/pair')
    async def pair(request:Request):
        async for chunk in request.stream():
            if chunk:raise HTTPException(400,'Pairing does not accept a body')
        with lock:
            prune()
            if len(slots)>=max_pairs:raise HTTPException(429,'Relay capacity reached')
            push,pull=secrets.token_urlsafe(32),secrets.token_urlsafe(32)
            key=digest(pull);slots[key]=Transfer(clock()+ttl,digest(push),key)
        return {'push_token':push,'pull_token':pull,'expires_in':ttl}
    @app.post('/sync/push')
    async def push(request:Request):
        cap=token(request)
        if request.headers.get('content-type','')!='application/octet-stream':raise HTTPException(415,'Expected encrypted binary seed')
        with lock:
            prune();key=next((k for k,v in slots.items() if v.push==cap and v.blob is None),None)
            if key is None:raise HTTPException(404,'Unknown, expired or consumed capability')
        chunks=[];size=0
        async for b in request.stream():
            size+=len(b)
            if size>MAX_BYTES:raise HTTPException(413,'Seed too large')
            chunks.append(b)
        blob=b''.join(chunks)
        if not opaque(blob):raise HTTPException(422,'Unsupported encrypted seed framing')
        with lock:
            prune();v=slots.get(key)
            if v is None or v.push!=cap or v.blob is not None:raise HTTPException(404,'Capability expired or consumed')
            if sum(len(s.blob or b'') for s in slots.values())+len(blob)>max_total:raise HTTPException(429,'Relay capacity reached')
            v.blob=blob;v.push=''
        return {'stored':True,'bytes':len(blob)}
    @app.get('/sync/pull')
    def pull(request:Request):
        cap=token(request)
        with lock:
            prune();v=slots.get(cap)
            if v is None:raise HTTPException(404,'Unknown, expired or consumed capability')
            if v.blob is None:raise HTTPException(409,'Upload not ready')
            blob=v.blob;del slots[cap]
        return Response(blob,media_type='application/octet-stream')
    return app

def main():
    import uvicorn
    p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=int(os.getenv('PORT','8766')));p.add_argument('--origin',action='append',default=[]);p.add_argument('--host',choices=['127.0.0.1','0.0.0.0'],default='127.0.0.1');a=p.parse_args()
    origins=tuple(a.origin or [x.strip() for x in os.getenv('CHRONOSEED_RELAY_ORIGINS','').split(',') if x.strip()])
    if a.host=='0.0.0.0' and not origins:raise ValueError('Public relay requires explicit CHRONOSEED_RELAY_ORIGINS')
    uvicorn.run(create_relay(origins=origins),host=a.host,port=a.port,access_log=False,workers=1,limit_concurrency=32,timeout_keep_alive=5)
if __name__=='__main__':main()
