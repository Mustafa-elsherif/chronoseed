"""Temporal episode consolidation with deterministic salience decay."""
from __future__ import annotations

import math
from datetime import datetime
from itertools import groupby
from pydantic import BaseModel, ConfigDict, Field
import networkx as nx
from .ingestion import MemoryStore, canonical, digest, embedding_for, graph_json, parse_stamp, stamp, utc_now


class SleepConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)
    decay_per_day: float = Field(0.0015, ge=0, le=1)
    reinforcement_factor: float = Field(0.18, ge=0, le=1)
    prune_threshold: float = Field(0.12, ge=0, le=1)
    authority_boost: float = Field(0.10, ge=0, le=1)


def decay(s0: float, elapsed_days: float, reinforcement: int, config: SleepConfig) -> float:
    return min(1.0, max(0.0, s0 * math.exp(-config.decay_per_day * max(0, elapsed_days)) + config.reinforcement_factor * math.log1p(reinforcement)))


def run_sleep_cycle(store: MemoryStore, as_of: datetime | None = None, config: SleepConfig | None = None, *, wipe_raw_after_consolidation: bool = True) -> dict:
    config = config or SleepConfig()
    when = as_of or utc_now()
    now = stamp(when)
    when = parse_stamp(now)
    graph = nx.MultiDiGraph(owner_id=store.owner_id, as_of=now)
    pruned = merged = superseded = active = 0
    with store.transaction() as c:
        previous = c.execute("SELECT value FROM meta WHERE key='as_of'").fetchone()
        if previous and now < previous[0]:
            raise ValueError("Sleep time cannot move backward")
        rows = [store.decode_observation(r) for r in c.execute("SELECT * FROM observations WHERE ts<=? ORDER BY slot,ts,confidence,id", (now,)).fetchall()]
        for slot, observations in groupby(rows, key=lambda r: r["slot"]):
            episodes = [list(group) for _, group in groupby(observations, key=lambda r: r["value"].casefold())]
            for index, episode in enumerate(episodes):
                first, last = episode[0], episode[-1]
                historical = index + 1 < len(episodes)
                end = episodes[index + 1][0]["ts"] if historical else None
                repeats = len(episode) - 1 + sum(r["reinforcement"] for r in episode)
                days = (when - parse_stamp(last["ts"])).total_seconds() / 86400
                weight = decay(max(r["salience"] for r in episode), days, repeats, config)
                merged += len(episode) - 1
                # Preserve contradicted history, but forget an isolated, low-salience,
                # unreinforced slot entirely. Tombstones block stale resurrection.
                if not historical and weight < config.prune_threshold and repeats == 0 and len(episodes) == 1:
                    c.execute("DELETE FROM observations WHERE slot=? AND ts<=?", (slot, now))
                    c.execute("INSERT INTO forgotten VALUES(?,?) ON CONFLICT(slot) DO UPDATE SET cutoff=MAX(cutoff,excluded.cutoff)", (slot, now))
                    pruned += len(episode)
                    continue
                authority = min(1.0, max(r["confidence"] for r in episode) + (config.authority_boost if index else 0))
                state = "superseded" if historical else "active" if weight >= config.prune_threshold or repeats else "dormant"
                subject = first["subject"]
                predicate = first["predicate"]
                value = last["value"]
                aid = digest([slot, first["id"]])[:32]
                sid = "subject:" + subject
                vid = "value:" + digest([subject, predicate, value.casefold()])[:32]
                graph.add_node(sid, kind="subject", label=subject)
                graph.add_node(vid, kind="value", label=value)
                # Centroids are reconstructed from structured observations, never raw
                # event embeddings, so raw transcripts are not packed into the seed.
                vectors = [embedding_for(f"{r['subject']} {r['predicate']} {r['value']}") for r in episode]
                centroid = sum(vectors) / len(vectors)
                graph.add_edge(sid, vid, key=aid, anchor_id=aid, subject=subject, predicate=predicate, value=value,
                    valid_from=first["ts"], valid_to=end, last_seen=last["ts"], weight=weight, authority=authority,
                    status=state, reinforcement=repeats, observations=len(episode), centroid=centroid.tolist())
                superseded += int(historical)
                active += int(state == "active")
        # Non-structured events have no safe semantic extraction. They expire at
        # consolidation, even if salient; report this explicitly rather than invent facts.
        unstructured = c.execute("SELECT COUNT(*) FROM raw r WHERE r.ts<=? AND NOT EXISTS(SELECT 1 FROM observations o WHERE o.id=r.id)", (now,)).fetchone()[0]
        raw_deleted = c.execute("DELETE FROM raw WHERE ts<=?", (now,)).rowcount if wipe_raw_after_consolidation else 0
        c.execute("INSERT OR REPLACE INTO meta VALUES('graph',?)", (store.cipher.seal(canonical(graph_json(graph)).decode(),"graph"),))
        c.execute("INSERT OR REPLACE INTO meta VALUES('as_of',?)", (now,))
        c.execute("DELETE FROM meta WHERE key='dirty'")
    return dict(as_of=now, active=active, superseded=superseded, merged=merged, pruned=pruned,
                raw_deleted=raw_deleted, no_retained_observation=max(0, unstructured), graph_edges=graph.number_of_edges(), config=config.model_dump())
