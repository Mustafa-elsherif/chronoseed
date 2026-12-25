"""Validated event ingestion and a transactional local temporal graph store."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Iterator, Literal
from .storage_crypto import StorageCipher
from .semantic import EmbeddingProvider, NLIProvider, load_embedding, load_nli, project96, similarity, LexicalEmbedding, NLIGate

import networkx as nx
import numpy as np
from pydantic import BaseModel, ConfigDict, Field, WithJsonSchema, field_serializer, field_validator, model_validator

DIM = 96
UTC = timezone.utc


def utc_now() -> datetime:
    return datetime.now(UTC)


def stamp(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Timezone-aware timestamp required")
    return value.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def parse_stamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def digest(value: object) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def tokens(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.casefold(), re.UNICODE)


def embedding_for(text: str) -> np.ndarray:
    """Stable signed feature hashing; lexical, not a learned semantic model."""
    terms = tokens(text)
    features = terms + [a + " " + b for a, b in zip(terms, terms[1:])]
    vector = np.zeros(DIM, dtype=np.float32)
    for term in features or ["<empty>"]:
        h = hashlib.blake2b(term.encode(), digest_size=16, person=b"chronoseed-v1").digest()
        vector[int.from_bytes(h[:8], "little") % DIM] += 1 if h[8] & 1 else -1
    norm = np.linalg.norm(vector)
    if norm == 0:
        vector[0] = 1
        norm = 1
    return vector / norm


class Claim(BaseModel):
    """Explicit single-valued slot. Use distinct predicates for independent facts."""
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)
    subject: str = Field(default="user", min_length=1, max_length=64, pattern=r"^[\w.-]+$")
    predicate: str = Field(min_length=1, max_length=80, pattern=r"^[\w.-]+$")
    value: str = Field(min_length=1, max_length=160)

    @field_validator("subject", "predicate")
    @classmethod
    def normalize(cls, value: str) -> str:
        return value.casefold()

    @field_validator("value")
    @classmethod
    def single_line(cls, value: str) -> str:
        if any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError("Claim values must be single-line data")
        return value

    @property
    def slot(self) -> str:
        return self.subject + ":" + self.predicate


class MemoryEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True, allow_inf_nan=False)
    id: str = Field(default_factory=lambda: str(uuid.uuid4()), min_length=1, max_length=128, pattern=r"^[\w.-]+$")
    timestamp: datetime
    modality: Literal["text", "note", "preference", "decision", "fact"]
    content: str = Field(min_length=1, max_length=8192)
    salience_score: float = Field(default=0.5, ge=0, le=1)
    entities: list[str] = Field(default_factory=list, max_length=32)
    embedding: Annotated[np.ndarray, WithJsonSchema({"type": "array", "items": {"type": "number"}, "minItems": DIM, "maxItems": DIM})] | None = Field(default=None, validate_default=True)
    confidence: float = Field(default=0.85, ge=0, le=1)
    claim: Claim | None = None

    @field_validator("timestamp", mode="before")
    @classmethod
    def timestamp_format(cls, value: object) -> object:
        if not isinstance(value, (str, datetime)) or (isinstance(value, str) and not re.match(r"^\d{4}-\d{2}-\d{2}T", value)):
            raise ValueError("ISO-8601 timestamp required")
        return value

    @field_validator("timestamp")
    @classmethod
    def utc_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Timestamp must include a UTC offset")
        return value.astimezone(UTC)

    @field_validator("entities")
    @classmethod
    def bounded_entities(cls, value: list[str]) -> list[str]:
        if any(not x.strip() or len(x) > 80 or any(ord(c) < 32 for c in x) for x in value):
            raise ValueError("Invalid entity label")
        return list(dict.fromkeys(x.strip() for x in value))

    @field_validator("embedding", mode="before")
    @classmethod
    def vector(cls, value: object) -> np.ndarray | None:
        if value is None:
            return None
        a = np.asarray(value, dtype=np.float32)
        if a.shape != (DIM,) or not np.isfinite(a).all():
            raise ValueError(f"Embedding must contain {DIM} finite values")
        norm = float(np.linalg.norm(a.astype(np.float64)))
        if norm <= 0:
            raise ValueError("Embedding must have nonzero norm")
        return (a / norm).astype(np.float32)

    @model_validator(mode="after")
    def fill_embedding(self) -> MemoryEvent:
        if self.embedding is None:
            self.embedding = embedding_for(self.content)
        return self

    @field_serializer("embedding")
    def serialize_embedding(self, value: np.ndarray | None) -> list[float] | None:
        return None if value is None else value.tolist()

    @field_serializer("timestamp")
    def serialize_timestamp(self, value: datetime) -> str:
        return stamp(value)


# Deliberately narrow extraction. Quoted speech, negation and hypothetical prose
# should be provided as explicit structured claims by the caller, not guessed.
_LANGS = {"python", "rust", "java", "javascript", "typescript", "c", "c++", "c#", "go", "kotlin", "swift", "ruby", "julia", "scala", "r"}


def extract_claim(event: MemoryEvent) -> Claim | None:
    if event.claim is not None:
        return event.claim
    text = event.content.strip().rstrip(".! ")
    match = re.fullmatch(r"I (?:dropped|ditched|abandoned) ([\w+#.-]+) for ([\w+#.-]+)(?: because .+)?", text, re.I)
    if match and match[1].casefold() in _LANGS and match[2].casefold() in _LANGS:
        return Claim(predicate="programming_language", value=match[2])
    match = re.fullmatch(r"I (?:now prefer|prefer|switched to|now use) ([\w+#.-]{1,40})", text, re.I)
    if match and match[1].casefold() in _LANGS:
        return Claim(predicate="programming_language", value=match[1])
    match = re.fullmatch(r"My (?:preferred|favorite) ([\w -]{1,35}) is ([\w +#.-]{1,80})", text, re.I)
    if match:
        pred = re.sub(r"[ -]+", "_", match[1].casefold())
        return Claim(predicate=pred, value=match[2])
    match = re.fullmatch(r"My name is ([\w -]{1,80})", text, re.I)
    if match:
        return Claim(predicate="name", value=match[1])
    match = re.fullmatch(r"I live in ([\w ,.-]{1,80})", text, re.I)
    if match:
        return Claim(predicate="residence", value=match[1])
    return None


def graph_json(graph: nx.MultiDiGraph) -> dict:
    return nx.node_link_data(graph, edges="edges")


def graph_from_json(data: dict) -> nx.MultiDiGraph:
    return nx.node_link_graph(data, directed=True, multigraph=True, edges="edges")


class MemoryStore:
    """SQLite is the authority; NetworkX node-link state lives in the same transaction.

    Raw events are transient; structured observations retain temporal evidence.
    No database or graph pickle is loaded. A single owner is bound to each store.
    """
    def __init__(self, path: str | Path, owner_id: str = "local-user", *, passphrase: str | None = None, embedding_provider: EmbeddingProvider | None = None, nli_provider: NLIProvider | None = None) -> None:
        if not re.fullmatch(r"[\w.-]{1,80}", owner_id):
            raise ValueError("Invalid owner identifier")
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.path.is_symlink():
            raise ValueError("Database symlinks are not supported")
        self.lock = threading.RLock()
        self.owner_id = owner_id
        self.embedding_provider = embedding_provider or load_embedding(os.getenv("CHRONOSEED_EMBED_MODEL"),os.getenv("CHRONOSEED_EMBED_BACKEND","torch"))
        self.nli_provider = nli_provider or load_nli(os.getenv("CHRONOSEED_NLI_MODEL"))
        self.cipher = StorageCipher(self.path,passphrase or os.getenv("CHRONOSEED_STORAGE_PASSPHRASE"))
        with self.transaction() as c:
            c.executescript("""
                CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS seen(id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS raw(id TEXT PRIMARY KEY, ts TEXT NOT NULL, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS observations(id TEXT PRIMARY KEY, ts TEXT NOT NULL, slot TEXT NOT NULL, subject TEXT NOT NULL, predicate TEXT NOT NULL, value TEXT NOT NULL, salience REAL NOT NULL, confidence REAL NOT NULL, reinforcement INTEGER NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS obs_slot_time ON observations(slot,ts,confidence,id);
                CREATE INDEX IF NOT EXISTS raw_time ON raw(ts);
                CREATE TABLE IF NOT EXISTS forgotten(slot TEXT PRIMARY KEY, cutoff TEXT NOT NULL);
            """)
            current = c.execute("SELECT value FROM meta WHERE key='owner'").fetchone()
            if current and current[0] != owner_id:
                raise ValueError("Database owner does not match")
            c.execute("INSERT OR IGNORE INTO meta VALUES('owner',?)", (owner_id,))
            check=c.execute("SELECT value FROM meta WHERE key='crypto_check'").fetchone()
            if check:
                if self.cipher.open(check[0],'store:'+owner_id)!='chronoseed-v2':raise ValueError('Storage authentication failed')
            else:
                if any(c.execute(f'SELECT 1 FROM {t} LIMIT 1').fetchone() for t in ('raw','observations','seen','forgotten')) or c.execute("SELECT 1 FROM meta WHERE key='graph'").fetchone():
                    raise ValueError('Legacy plaintext database: export v1 seed with v1 and start an encrypted v2 store')
                c.execute("INSERT INTO meta VALUES('crypto_check',?)",(self.cipher.seal('chronoseed-v2','store:'+owner_id),))
        if os.name == "posix":
            os.chmod(self.path, 0o600)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self.lock:
            c = sqlite3.connect(self.path, timeout=15, isolation_level=None)
            c.row_factory = sqlite3.Row
            try:
                c.execute("PRAGMA secure_delete=ON")
                c.execute("PRAGMA temp_store=MEMORY")
                c.execute("PRAGMA foreign_keys=ON")
                c.execute("BEGIN IMMEDIATE")
                yield c
                c.commit()
            except BaseException:
                c.rollback()
                raise
            finally:
                c.close()

    def decode_observation(self,row) -> dict:
        result=dict(row)
        result.update(json.loads(self.cipher.open(row['value'],'obs:'+row['id'])))
        return result

    def semantic_claim(self,c,event:MemoryEvent,claim:Claim|None)->tuple[Claim|None,list[dict]]:
        # Structured slot assignment is authoritative. NLI is advisory for explicit
        # slots and routes only bounded first-person declarative statements otherwise.
        if self.nli_provider is None:return claim,[]
        text=event.content.strip()
        if claim is None and (event.modality not in {'preference','fact','decision'} or len(text)>160 or not re.match(r'^(I |My )',text,re.I) or any(x in text for x in ('\n','?','"',';'))):return None,[]
        rows=c.execute('SELECT * FROM observations ORDER BY ts DESC,confidence DESC,id DESC LIMIT 128').fetchall()
        candidates=[];seen=set()
        for row in rows:
            d=self.decode_observation(row)
            if claim and d['slot']!=self.cipher.index(claim.slot):continue
            if d['slot'] in seen:continue
            seen.add(d['slot'])
            prior=d['value'] if d['predicate'].startswith('semantic_') else f"My {d['predicate'].replace('_',' ')} is {d['value']}"
            gate=NLIGate()
            sim=similarity(self.embedding_provider,prior,text)
            if sim<gate.similarity_threshold:continue
            scores=self.nli_provider.score(prior,text)
            verdict=gate.classify(sim,scores)
            if verdict=='neutral':continue
            if verdict:candidates.append((max(scores.contradiction,scores.entailment),verdict,d,scores))
        candidates.sort(key=lambda x:x[0],reverse=True)
        if claim is None:
            if candidates and (len(candidates)==1 or candidates[0][0]-candidates[1][0]>=.05):
                _,verdict,d,_=candidates[0]
                claim=Claim(subject=d['subject'],predicate=d['predicate'],value=d['value'] if verdict=='entailment' else text)
            else:return None,[]  # ambiguous/unrecognized content is not promoted to identity
        details=[{'event_id':d['id'],'timestamp':d['ts'],'value':d['value'],'direction':'earlier' if d['ts']<=stamp(event.timestamp) else 'later','method':'nli','scores':vars(scores)} for _,v,d,scores in candidates if v=='contradiction' and d['slot']==self.cipher.index(claim.slot)]
        return claim,details

    def ingest(self, event: MemoryEvent) -> dict:
        body = event.model_dump(mode="json")
        fingerprint = self.cipher.index(digest(body))
        if not isinstance(self.embedding_provider,LexicalEmbedding):
            body["embedding"] = project96(self.embedding_provider.encode(event.content)).tolist()
        ts = stamp(event.timestamp)
        claim = extract_claim(event)
        with self.transaction() as c:
            seen = c.execute("SELECT fingerprint FROM seen WHERE id=?", (event.id,)).fetchone()
            if seen:
                if seen[0] != fingerprint:
                    raise ValueError("Event ID already exists with different content")
                return {"id": event.id, "duplicate": True, "conflicts": [], "claim": None}
            c.execute("INSERT INTO seen VALUES(?,?)", (event.id, fingerprint))
            c.execute("INSERT INTO raw VALUES(?,?,?)", (event.id, ts, self.cipher.seal(canonical(body).decode(),'raw:'+event.id)))
            c.execute("INSERT OR REPLACE INTO meta VALUES('dirty','1')")
            claim, conflicts = self.semantic_claim(c,event,claim)
            accepted = False
            if claim:
                forgotten = c.execute("SELECT cutoff FROM forgotten WHERE slot=?", (self.cipher.index(claim.slot),)).fetchone()
                if not forgotten or ts > forgotten[0]:
                    prior = c.execute("SELECT * FROM observations WHERE slot=? AND (ts,confidence,id)<(?,?,?) ORDER BY ts DESC,confidence DESC,id DESC LIMIT 1", (self.cipher.index(claim.slot), ts, event.confidence, event.id)).fetchone()
                    later = c.execute("SELECT * FROM observations WHERE slot=? AND (ts,confidence,id)>(?,?,?) ORDER BY ts,confidence,id LIMIT 1", (self.cipher.index(claim.slot), ts, event.confidence, event.id)).fetchone()
                    for direction, row in (("earlier", prior), ("later", later)):
                        row=self.decode_observation(row) if row else None
                        if row and row["value"].casefold() != claim.value.casefold():
                            conflicts.append({"event_id": row["id"], "timestamp": row["ts"], "value": row["value"], "direction": direction})
                    c.execute("INSERT INTO observations(id,ts,slot,subject,predicate,value,salience,confidence) VALUES(?,?,?,?,?,?,?,?)", (event.id, ts, self.cipher.index(claim.slot), "", "", self.cipher.seal(canonical(claim.model_dump()).decode(),"obs:"+event.id), event.salience_score, event.confidence))
                    accepted = True
            return {"id": event.id, "duplicate": False, "claim": claim.model_dump() if accepted else None, "conflicts": conflicts, "ignored_forgotten_history": bool(claim and not accepted)}

    def reinforce(self, event_id: str) -> bool:
        """Explicit access reinforcement; queries on mounted seeds are read-only."""
        with self.transaction() as c:
            changed = c.execute("UPDATE observations SET reinforcement=MIN(reinforcement+1,1000000) WHERE id=?", (event_id,)).rowcount == 1
            if changed: c.execute("INSERT OR REPLACE INTO meta VALUES('dirty','1')")
            return changed

    def graph(self) -> nx.MultiDiGraph:
        with self.transaction() as c:
            row = c.execute("SELECT value FROM meta WHERE key='graph'").fetchone()
            return graph_from_json(json.loads(self.cipher.open(row[0],"graph"))) if row else nx.MultiDiGraph(owner_id=self.owner_id)

    def snapshot(self) -> tuple[dict, str]:
        with self.transaction() as c:
            rows = dict(c.execute("SELECT key,value FROM meta WHERE key IN ('graph','as_of')").fetchall())
            if "graph" not in rows:
                raise ValueError("Run consolidation before exporting a seed")
            if c.execute("SELECT 1 FROM raw WHERE ts>? LIMIT 1",(rows["as_of"],)).fetchone() or c.execute("SELECT 1 FROM meta WHERE key='dirty'").fetchone():
                raise ValueError("Unconsolidated events remain; run sleep before exporting")
            return json.loads(self.cipher.open(rows["graph"],"graph")), rows["as_of"]

    def counts(self) -> dict[str, int]:
        with self.transaction() as c:
            return {table: c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in ("raw", "observations", "seen", "forgotten")}
