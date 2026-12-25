"""Private same-origin mobile bridge, using the CLI identity and staging store."""
import hmac,os,secrets
from pathlib import Path
from fastapi import FastAPI,Header,HTTPException,Depends,Request
from fastapi.responses import FileResponse,Response,JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware
from chronoseed.integrations.mcp_server import MemoryTools,IngestArgs,QueryArgs
from chronoseed.core.seed_packer import encrypt_seed
from chronoseed.api.main import BodyLimit
from chronoseed.core.adapter import ContextInjector

def pwa_directory():
    """The web app: beside the package when installed, in mobile/pwa in a checkout."""
    package=Path(__file__).parents[1]
    for path in (package/'pwa',package.parent/'mobile'/'pwa'):
        if (path/'manifest.json').is_file():return path
    raise FileNotFoundError('The web app is missing from this installation')

def create_mobile(root,secret,*,token=None,hosts=()):
    root=Path(root);tools=MemoryTools(root/'identity.cseed',secret,root/'staging');key=token or secrets.token_urlsafe(32)
    if len(key)<24:raise ValueError('Token too short')
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None);app.state.token=key
    app.add_middleware(BodyLimit);app.add_middleware(TrustedHostMiddleware,allowed_hosts=['localhost','127.0.0.1','[::1]','testserver',*hosts])
    @app.middleware('http')
    async def headers(request,call_next):
        r=await call_next(request);r.headers['Cache-Control']='no-store';r.headers['X-Content-Type-Options']='nosniff';r.headers['Referrer-Policy']='no-referrer';r.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self' https: http://localhost:* http://127.0.0.1:*; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'";return r
    @app.exception_handler(RequestValidationError)
    async def invalid(request,exc):return JSONResponse({'detail':'Invalid request'},422)
    def auth(authorization:str|None=Header(None)):
        if not hmac.compare_digest(authorization or '', 'Bearer '+key):raise HTTPException(401,'Unauthorized')
    protected=[Depends(auth)]
    @app.get('/mobile/status',dependencies=protected)
    def status():return tools.memory_status()
    @app.post('/mobile/ingest',dependencies=protected)
    def ingest(args:IngestArgs):return tools.memory_ingest(**args.model_dump())
    @app.post('/mobile/commit',dependencies=protected)
    def commit():return tools.memory_commit()
    @app.post('/mobile/query',dependencies=protected)
    def query(args:QueryArgs):
        result=tools.memory_query(**args.model_dump());return result
    @app.get('/mobile/export',dependencies=protected)
    def export():
        tools.memory_status();data=encrypt_seed(tools.adapter.seed,secret,compression='zlib')
        return Response(data,media_type='application/octet-stream',headers={'Content-Disposition':'attachment; filename="identity.cseed"'})
    @app.exception_handler(ValueError)
    async def rejected(request,exc):return JSONResponse({'detail':'Memory operation rejected'},400)
    app.mount('/',StaticFiles(directory=pwa_directory(),html=True),name='pwa');return app

def serve(root,secret,port=8767,hosts=()):
    import uvicorn
    app=create_mobile(root,secret,token=os.getenv('CHRONOSEED_MOBILE_TOKEN'),hosts=hosts)
    print('Private mobile bearer token: '+app.state.token,flush=True)
    uvicorn.run(app,host='127.0.0.1',port=port,access_log=False)
