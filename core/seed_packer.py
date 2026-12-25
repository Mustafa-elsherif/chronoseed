"""Versioned, authenticated encrypted .cseed files; no executable serialization."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import stat
import tempfile
import zlib
import lzma
from pathlib import Path
from typing import Any, Literal

import numpy as np
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from .ingestion import DIM, Claim, MemoryStore, canonical, digest, parse_stamp, stamp, utc_now
from .storage_crypto import derive_key

MAGIC = b"CSEED\x00\x01"
MAGIC_COMPRESSED = b"CSEED\x00\x02"
ITERATIONS = 600_000
MAX_BYTES = 16 * 1024 * 1024
RANK = 4
HEADER_LEN = len(MAGIC) + 16 + 12


class SeedError(ValueError):
    pass


class Metadata(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal["1.0"] = "1.0"
    created_at: str
    as_of: str
    owner_id: str = Field(pattern=r"^[\w.-]{1,80}$")
    integrity_hash: str = Field(pattern=r"^[a-f0-9]{64}$")

    @field_validator("created_at", "as_of")
    @classmethod
    def date(cls, value: str) -> str:
        if stamp(parse_stamp(value)) != value:
            raise ValueError("Noncanonical UTC timestamp")
        return value


class Anchor(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)
    anchor_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    subject: str
    predicate: str
    value: str
    valid_from: str
    valid_to: str | None
    last_seen: str
    weight: float = Field(ge=0, le=1)
    authority: float = Field(ge=0, le=1)
    status: Literal["active", "superseded", "dormant"]
    reinforcement: int = Field(ge=0)
    observations: int = Field(ge=1)
    centroid: list[int] = Field(min_length=DIM, max_length=DIM)
    centroid_scale: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def validate_anchor(self) -> Anchor:
        Claim(subject=self.subject, predicate=self.predicate, value=self.value)
        for value in (self.valid_from, self.valid_to, self.last_seen):
            if value is not None and stamp(parse_stamp(value)) != value:
                raise ValueError("Invalid anchor date")
        if self.last_seen < self.valid_from or (self.valid_to is not None and self.valid_to < self.last_seen):
            raise ValueError("Invalid temporal interval")
        if (self.valid_to is not None) != (self.status == "superseded"):
            raise ValueError("Invalid supersession")
        if any(not -127 <= x <= 127 for x in self.centroid):
            raise ValueError("Invalid int8 centroid")
        return self

    def vector(self) -> np.ndarray:
        return np.asarray(self.centroid, dtype=np.float32) * self.centroid_scale


class MicroState(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)
    kind: Literal["lexical-low-rank-projection-v1"] = "lexical-low-rank-projection-v1"
    dimension: Literal[96] = DIM
    rank: Literal[4] = RANK
    alpha: float = Field(default=1.0, ge=0, le=1)
    A: list[list[float]]
    B: list[list[float]]

    @model_validator(mode="after")
    def shapes(self) -> MicroState:
        a, b = np.asarray(self.A, dtype=float), np.asarray(self.B, dtype=float)
        if a.shape != (RANK, DIM) or b.shape != (DIM, RANK) or not np.isfinite(a).all() or not np.isfinite(b).all() or np.max(np.abs(a)) > 1 or np.max(np.abs(b)) > 1:
            raise ValueError("Invalid low-rank projection")
        return self


class NeuralSeed(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    metadata: Metadata
    anchors: list[Anchor] = Field(max_length=10000)
    micro_adapter: MicroState

    @model_validator(mode="after")
    def consistency(self) -> NeuralSeed:
        slots: set[tuple[str, str]] = set()
        ids: set[str] = set()
        for a in self.anchors:
            if a.anchor_id in ids or a.last_seen > self.metadata.as_of or (a.valid_to and a.valid_to > self.metadata.as_of):
                raise ValueError("Invalid or duplicate anchor")
            ids.add(a.anchor_id)
            if a.status != "superseded":
                slot = (a.subject, a.predicate)
                if slot in slots:
                    raise ValueError("Multiple current values for one slot")
                slots.add(slot)
        return self

    def graph(self):
        """Reconstruct the distilled temporal knowledge graph in memory."""
        import networkx as nx
        g = nx.MultiDiGraph(owner_id=self.metadata.owner_id, as_of=self.metadata.as_of)
        for a in self.anchors:
            sid = "subject:" + a.subject
            vid = "value:" + digest([a.subject, a.predicate, a.value.casefold()])[:32]
            g.add_node(sid, kind="subject", label=a.subject)
            g.add_node(vid, kind="value", label=a.value)
            g.add_edge(sid, vid, key=a.anchor_id, **a.model_dump())
        return g


def projection(anchors: list[Anchor]) -> MicroState:
    a = np.zeros((RANK, DIM), dtype=np.float32)
    active = [x.vector() for x in anchors if x.status == "active"]
    if active:
        # Low-rank SVD basis of structured anchor centroids. Not trained LLM weights.
        _, _, v = np.linalg.svd(np.stack(active), full_matrices=False)
        for i, row in enumerate(v[:RANK]):
            row = row * (1 if row[np.argmax(np.abs(row))] >= 0 else -1)
            a[i] = row
    return MicroState(A=a.tolist(), B=(a.T * 0.25).tolist())


def _key(passphrase: str, salt: bytes) -> bytes:
    try: return derive_key(passphrase, salt)
    except ValueError as exc: raise SeedError(str(exc)) from exc


def _unsigned(payload: dict[str, Any]) -> dict[str, Any]:
    return {**payload, "metadata": {k: v for k, v in payload["metadata"].items() if k != "integrity_hash"}}


def build_seed(store: MemoryStore, *, profile:Literal["compact","full"]="full") -> NeuralSeed:
    graph, as_of = store.snapshot()
    anchors = []
    for edge in graph["edges"]:
        d = {k: v for k, v in edge.items() if k not in {"source", "target", "key"}}
        v = np.asarray(d.pop("centroid"), dtype=np.float32)
        scale = max(float(np.max(np.abs(v))) / 127, 1e-8)
        d.update(centroid=np.clip(np.rint(v / scale), -127, 127).astype(int).tolist(), centroid_scale=scale)
        anchors.append(Anchor.model_validate(d))
    return pack_anchors(anchors,store.owner_id,as_of,profile=profile)

def pack_anchors(anchors:list[Anchor],owner_id:str,as_of:str,*,profile:Literal["compact","full"]="full")->NeuralSeed:
    if profile not in {"compact","full"}:raise SeedError("Unknown profile")
    anchors=sorted((a for a in anchors if profile=="full" or a.status=="active"),key=lambda a:(a.subject,a.predicate,a.valid_from,a.anchor_id))
    p = dict(metadata=dict(schema_version="1.0", created_at=stamp(utc_now()), as_of=as_of, owner_id=owner_id),
             anchors=[a.model_dump() for a in anchors], micro_adapter=projection(anchors if profile=="full" else []).model_dump())
    p["metadata"]["integrity_hash"] = digest(p)
    return NeuralSeed.model_validate(p)


def encrypt_seed(seed: NeuralSeed, passphrase: str, *, compression:Literal["none","zlib","lzma","zstd"]="zlib") -> bytes:
    p = seed.model_dump(mode="json")
    if not hmac.compare_digest(digest(_unsigned(p)), seed.metadata.integrity_hash):
        raise SeedError("Seed integrity mismatch")
    salt, nonce = os.urandom(16), os.urandom(12)
    plain = canonical(p)
    if len(plain)>MAX_BYTES:raise SeedError("Seed exceeds expanded size limit")
    if compression=="none":header=MAGIC+salt+nonce
    else:
        header=MAGIC_COMPRESSED+salt+nonce
        if compression=="zlib":plain=b"Z"+zlib.compress(plain,9)
        elif compression=="lzma":plain=b"L"+lzma.compress(plain,preset=3)
        elif compression=="zstd":
            try:import zstandard
            except ImportError:plain=b"Z"+zlib.compress(plain,9)
            else:plain=b"S"+zstandard.ZstdCompressor(level=7).compress(plain)
        else:raise SeedError("Unknown compression")
    if len(plain)+HEADER_LEN+16>MAX_BYTES:raise SeedError("Seed exceeds size limit")
    return header + AESGCM(_key(passphrase, salt)).encrypt(nonce, plain, header)


def decrypt_seed(data: bytes, passphrase: str) -> NeuralSeed:
    if not HEADER_LEN + 16 <= len(data) <= MAX_BYTES or not data.startswith((MAGIC,MAGIC_COMPRESSED)):
        raise SeedError("Invalid or unsupported seed envelope")
    header = data[:HEADER_LEN]
    salt, nonce = header[len(MAGIC):len(MAGIC)+16], header[-12:]
    try:
        plain = AESGCM(_key(passphrase, salt)).decrypt(nonce, data[HEADER_LEN:], header)
        if header.startswith(MAGIC_COMPRESSED):plain=_decompress(plain)
        p = json.loads(plain)
        if not hmac.compare_digest(digest(_unsigned(p)), p["metadata"]["integrity_hash"]):
            raise SeedError("Seed integrity mismatch")
        seed = NeuralSeed.model_validate(p)
        if canonical(seed.model_dump(mode="json")) != canonical(p):
            raise SeedError("Noncanonical seed payload")
        return seed
    except (InvalidTag, UnicodeError, json.JSONDecodeError, ValidationError, KeyError, TypeError, OverflowError, RecursionError,zlib.error,lzma.LZMAError) as exc:
        raise SeedError("Seed authentication or schema validation failed") from exc


def _decompress(data:bytes)->bytes:
    if not data:raise SeedError('Missing compression marker')
    kind,body=data[:1],data[1:]
    if kind==b'Z':
        d=zlib.decompressobj();out=d.decompress(body,MAX_BYTES+1)
        if not d.eof or d.unused_data or d.unconsumed_tail:raise SeedError('Invalid or oversized compressed seed')
    elif kind==b'L':
        d=lzma.LZMADecompressor(memlimit=64*1024*1024);out=d.decompress(body,max_length=MAX_BYTES+1)
        if not d.eof or d.unused_data:raise SeedError('Invalid or oversized compressed seed')
    elif kind==b'S':
        try:import zstandard
        except ImportError as exc:raise SeedError('Install zstandard to read this seed') from exc
        try:
            size=zstandard.frame_content_size(body)
            if not 0<=size<=MAX_BYTES:raise SeedError('Invalid expanded size')
            out=zstandard.ZstdDecompressor().decompress(body,max_output_size=MAX_BYTES,allow_extra_data=False)
        except zstandard.ZstdError as exc:raise SeedError('Invalid compressed seed') from exc
    else:raise SeedError('Unknown compression marker')
    if len(out)>MAX_BYTES:raise SeedError('Expanded seed exceeds size limit')
    return out

def _read_file(path: Path) -> bytes:
    if path.suffix != ".cseed" or path.is_symlink():
        raise SeedError("Expected a regular .cseed file")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise SeedError("Expected a regular file")
        return f.read(MAX_BYTES + 1)


def import_seed(path: str | Path, passphrase: str) -> NeuralSeed:
    return decrypt_seed(_read_file(Path(path)), passphrase)


class SeedPacker:
    def __init__(self, store: MemoryStore):
        self.store = store

    def export_seed(self, path: str | Path, passphrase: str, *, overwrite: bool = False, profile:Literal["compact","full"]="full",compression:Literal["none","zlib","lzma","zstd"]="zlib") -> NeuralSeed:
        path = Path(path)
        if path.suffix != ".cseed" or path.is_symlink():
            raise SeedError("Expected a .cseed destination, not a symlink")
        seed = build_seed(self.store,profile=profile)
        data = encrypt_seed(seed, passphrase,compression=compression)
        atomic_write(path,data,overwrite=overwrite)
        return seed

    @staticmethod
    def import_seed(path: str | Path, passphrase: str) -> NeuralSeed:
        return import_seed(path, passphrase)

def atomic_write(path:Path,data:bytes,*,overwrite:bool=True):
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, temp = tempfile.mkstemp(prefix=".cseed-", dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data); f.flush(); os.fsync(f.fileno())
            if overwrite:
                os.replace(temp, path)
            else:
                os.link(temp, path)
        finally:
            Path(temp).unlink(missing_ok=True)
        if os.name=="posix":
            fd=os.open(path.parent,os.O_RDONLY|getattr(os,"O_DIRECTORY",0))
            try:os.fsync(fd)
            finally:os.close(fd)
