"""Authenticated loopback-only FastAPI process. No cloud calls by default."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import asynccontextmanager
import hmac
import os
import secrets
import threading
from datetime import datetime
from pathlib import Path
from typing import Literal, Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from starlette.middleware.trustedhost import TrustedHostMiddleware
from chronoseed import __version__
from chronoseed.core.ingestion import MemoryEvent, MemoryStore
from chronoseed.core.consolidation import SleepConfig, run_sleep_cycle
from chronoseed.core.seed_packer import SeedPacker
from chronoseed.core.adapter import LLMProviderAdapter, MockAdapter


class SleepRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: datetime | None = None
    config: SleepConfig = Field(default_factory=SleepConfig)
    wipe_raw_after_consolidation: bool = True


class SeedRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    filename: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,95}\.cseed$")
    passphrase: SecretStr = Field(min_length=12, max_length=1024)


class ExportRequest(SeedRequest):
    overwrite: bool = False
    profile: Literal["compact","full"] = "full"
    compression: Literal["none","zlib","lzma","zstd"] = "zlib"


class QueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=4096)


class ReinforceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: str = Field(min_length=1, max_length=128)


class BodyLimit:
    def __init__(self, app, max_bytes: int = 65_536):
        self.app = app; self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") != "POST":
            return await self.app(scope, receive, send)
        chunks = []; size = 0
        while True:
            msg = await receive()
            if msg["type"] == "http.disconnect": return
            if msg["type"] != "http.request": continue
            b = msg.get("body", b""); size += len(b)
            if size > self.max_bytes:
                return await JSONResponse({"detail": "Request too large"}, 413)(scope, receive, send)
            chunks.append(b)
            if not msg.get("more_body", False): break
        sent = False; body = b"".join(chunks)
        async def replay():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()
        return await self.app(scope, replay, send)


def create_app(root: str | Path = ".chronoseed", owner_id: str = "local-user", *, token: str | None = None, adapter: LLMProviderAdapter | None = None, sleep_interval: float = 0, storage_passphrase: str | None = None) -> FastAPI:
    root = Path(root).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    seeds = root / "seeds"
    seeds.mkdir(exist_ok=True, mode=0o700)
    if seeds.is_symlink(): raise ValueError("Seed directory cannot be a symlink")
    auth_token = token or os.getenv("CHRONOSEED_API_TOKEN") or secrets.token_urlsafe(32)
    if len(auth_token) < 24: raise ValueError("API token must be at least 24 characters")
    store = MemoryStore(root / "memory.sqlite", owner_id, passphrase=storage_passphrase)
    packer = SeedPacker(store); provider = adapter or MockAdapter(); lock = threading.RLock()
    if not 0 <= sleep_interval <= 86400:
        raise ValueError("Sleep interval must be 0–86400 seconds")
    @asynccontextmanager
    async def lifespan(app):
        stop = asyncio.Event()
        async def scheduler():
            while not stop.is_set():
                try:
                    await asyncio.wait_for(stop.wait(), timeout=sleep_interval)
                except TimeoutError:
                    try:
                        app.state.last_sleep = await asyncio.to_thread(run_sleep_cycle, store)
                        app.state.scheduler_error = None
                    except Exception as exc:
                        # No event bodies, provider responses or secrets in logs.
                        app.state.scheduler_error = type(exc).__name__
        task = asyncio.create_task(scheduler()) if sleep_interval else None
        try:
            yield
        finally:
            stop.set()
            if task: await task
            provider.unload()
    app = FastAPI(title="ChronoSeed local API", version=__version__, docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.last_sleep = None; app.state.scheduler_error = None
    app.state.api_token = auth_token; app.state.store = store; app.state.adapter = provider
    app.add_middleware(BodyLimit)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "[::1]", "testserver"])

    @app.exception_handler(422)
    async def invalid_request(request: Request, exc):
        return JSONResponse({"detail": "Invalid request"}, status_code=422)

    # FastAPI's default validation errors can include submitted plaintext secrets.
    from fastapi.exceptions import RequestValidationError
    @app.exception_handler(RequestValidationError)
    async def invalid_body(request: Request, exc: RequestValidationError):
        return JSONResponse({"detail": "Invalid request schema"}, status_code=422)

    def authorize(authorization: Annotated[str | None, Header()] = None):
        if not hmac.compare_digest((authorization or "").encode(), ("Bearer " + auth_token).encode()):
            raise HTTPException(401, "Unauthorized", headers={"WWW-Authenticate": "Bearer"})
    auth = [Depends(authorize)]

    @app.get("/health")
    def health(): return {"status": "ok", "mode": "local-first", "version": __version__}

    @app.post("/ingest", dependencies=auth)
    def ingest(event: MemoryEvent):
        try: return store.ingest(event)
        except ValueError as exc: raise HTTPException(409, str(exc)) from exc

    @app.post("/reinforce", dependencies=auth)
    def reinforce(r: ReinforceRequest): return {"reinforced": store.reinforce(r.event_id)}

    @app.post("/consolidate", dependencies=auth)
    def consolidate(r: SleepRequest):
        try: return run_sleep_cycle(store, r.as_of, r.config, wipe_raw_after_consolidation=r.wipe_raw_after_consolidation)
        except ValueError as exc: raise HTTPException(422, str(exc)) from exc

    @app.post("/seed/export", dependencies=auth)
    def export(r: ExportRequest):
        try:
            seed = packer.export_seed(seeds / r.filename, r.passphrase.get_secret_value(), overwrite=r.overwrite, profile=r.profile, compression=r.compression)
            return {"filename": r.filename, "schema_version": seed.metadata.schema_version, "integrity_hash": seed.metadata.integrity_hash, "anchors": len(seed.anchors)}
        except FileExistsError as exc: raise HTTPException(409, "Seed already exists") from exc
        except (ValueError, OSError) as exc: raise HTTPException(400, "Export failed; consolidate pending events and check destination") from exc

    @app.post("/seed/load", dependencies=auth)
    def load(r: SeedRequest):
        try:
            with lock: seed = provider.load(seeds / r.filename, r.passphrase.get_secret_value())
            return {"mounted": True, "owner_id": seed.metadata.owner_id, "as_of": seed.metadata.as_of, "anchors": len(seed.anchors)}
        except (ValueError, OSError) as exc: raise HTTPException(400, "Seed load or authentication failed") from exc

    @app.post("/seed/unload", dependencies=auth)
    def unload():
        with lock: provider.unload()
        return {"mounted": False}

    @app.post("/query", dependencies=auth)
    def query(r: QueryRequest):
        try:
            with lock: return provider.query(r.query)
        except ValueError as exc: raise HTTPException(400, str(exc)) from exc
        except (OSError, KeyError, TypeError) as exc: raise HTTPException(502, "Provider failed") from exc

    @app.get("/status", dependencies=auth)
    def status():
        with lock: return {"store": store.counts(), "mounted": provider.seed is not None, "provider": type(provider).__name__, "sleep_interval_seconds": sleep_interval, "last_automatic_sleep": app.state.last_sleep, "scheduler_error": app.state.scheduler_error, "storage_encrypted": True, "embedding_provider":store.embedding_provider.name,"nli_provider":store.nli_provider.name if store.nli_provider else None}

    return app


def main() -> None:
    import uvicorn
    p = argparse.ArgumentParser(description="ChronoSeed local-only API")
    p.add_argument("--root", default=".chronoseed")
    p.add_argument("--owner", default="local-user")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--sleep-interval", type=float, default=3600, help="Automatic consolidation interval in seconds; 0 disables")
    args = p.parse_args()
    app = create_app(args.root, args.owner, sleep_interval=args.sleep_interval)
    if not os.getenv("CHRONOSEED_API_TOKEN"):
        print("Local bearer token (keep private): " + app.state.api_token, flush=True)
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__": main()
