"""Recoverable seed commit. SQLite coordinates writers; seed replacement is atomic.
The same seed path must use the same staging root; independent external writers are unsupported.
"""
from __future__ import annotations
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib,json,sqlite3,os
import numpy as np
from .ingestion import MemoryStore,MemoryEvent,Claim,canonical,digest,parse_stamp,stamp,utc_now
from .consolidation import run_sleep_cycle,SleepConfig,decay
from .seed_packer import Anchor,NeuralSeed,build_seed,pack_anchors,encrypt_seed,decrypt_seed,atomic_write,_read_file


def sha(data:bytes)->str:return hashlib.sha256(data).hexdigest()

class LiveCommit:
    def __init__(self,seed_path:Path,passphrase:str,store:MemoryStore):
        if seed_path.is_symlink():raise ValueError("Seed symlinks unsupported")
        self.path=seed_path.resolve();self.passphrase=passphrase;self.store=store
        self._cached=None;self._file_id=None
        # One writer lock per seed path, even across cooperating processes.
        self.lock_path=self.path.with_name('.'+self.path.name+'.commit.sqlite')
        with self.locked():
            with store.transaction() as c:
                row=c.execute("SELECT value FROM meta WHERE key='bound_seed'").fetchone()
                binding=store.cipher.index(str(self.path))
                if row and row[0]!=binding:raise ValueError('Staging store is bound to a different seed')
                c.execute("INSERT OR IGNORE INTO meta VALUES('bound_seed',?)",(binding,))
            self.recover()
    @contextmanager
    def locked(self):
        if self.lock_path.is_symlink():raise ValueError("Lock symlinks unsupported")
        c=sqlite3.connect(self.lock_path,timeout=30,isolation_level=None)
        if os.name=="posix":os.chmod(self.lock_path,0o600)
        try:
            c.execute('BEGIN IMMEDIATE')
            c.execute('CREATE TABLE IF NOT EXISTS binding (id INTEGER PRIMARY KEY CHECK(id=1), root TEXT NOT NULL)')
            key=sha(str(self.store.path.resolve()).encode())
            row=c.execute('SELECT root FROM binding WHERE id=1').fetchone()
            if row and row[0]!=key:raise ValueError('Seed already bound to another staging root')
            c.execute('INSERT OR IGNORE INTO binding VALUES(1,?)',(key,));yield;c.commit()
        except BaseException:c.rollback();raise
        finally:c.close()
    def recover(self):
        """Under writer lock: reconcile crash after replace, or retain pending before replace."""
        with self.store.transaction() as c:
            row=c.execute("SELECT value FROM meta WHERE key='commit_journal'").fetchone()
            if not row:return
            j=json.loads(self.store.cipher.open(row[0],'commit-journal'))
            actual=sha(_read_file(self.path))
            if actual==j['new']:
                c.executemany('DELETE FROM raw WHERE id=?',[(x,) for x in j['ids']])
                c.executemany('DELETE FROM observations WHERE id=?',[(x,) for x in j['ids']])
            elif actual!=j['old']:raise ValueError('Seed changed outside pending commit; manual recovery required')
            c.execute("DELETE FROM meta WHERE key='commit_journal'")
    def _identity(self):
        s=self.path.stat();return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
    def current(self)->NeuralSeed:
        with self.locked():
            self.recover();ident=self._identity()
            if self._cached is None or ident!=self._file_id:
                self._cached=decrypt_seed(_read_file(self.path),self.passphrase);self._file_id=ident
            return self._cached
    def commit(self)->tuple[NeuralSeed,int]:
        with self.locked():
            self.recover()
            old=_read_file(self.path);base=decrypt_seed(old,self.passphrase)
            if base.metadata.owner_id!=self.store.owner_id:raise ValueError('Seed owner mismatch')
            with self.store.transaction() as c:
                events=[MemoryEvent.model_validate_json(self.store.cipher.open(r['body'],'raw:'+r['id'])) for r in c.execute('SELECT * FROM raw ORDER BY ts,id')]
            if not events:return base,0
            if any(stamp(e.timestamp)<base.metadata.as_of for e in events):raise ValueError('Pending event predates mounted snapshot; explicit chronological rebase required')
            when=max(utc_now(),parse_stamp(base.metadata.as_of),max(e.timestamp for e in events))
            # Bootstrap current state into an isolated encrypted workspace for NLI
            # and normal sleep consolidation. Historical intervals remain unchanged.
            historical=[a for a in base.anchors if a.status=='superseded']
            prior={};cfg=SleepConfig()
            with TemporaryDirectory(prefix='chronoseed-work-') as tmp:
                work=MemoryStore(Path(tmp)/'work.sqlite',base.metadata.owner_id,passphrase=self.passphrase,embedding_provider=self.store.embedding_provider,nli_provider=self.store.nli_provider)
                with work.transaction() as c:
                    for a in base.anchors:
                        if a.status=='superseded':continue
                        claim=Claim(subject=a.subject,predicate=a.predicate,value=a.value);eid='seed-'+a.anchor_id;slot=work.cipher.index(claim.slot)
                        # Recover a compatible initial salience from consolidated weight.
                        # Saturated scores cannot recover original salience; use 1 in that case.
                        age=(parse_stamp(base.metadata.as_of)-parse_stamp(a.last_seen)).total_seconds()/86400
                        import math
                        residual=max(0,a.weight-cfg.reinforcement_factor*math.log1p(a.reinforcement))
                        salience=1.0 if a.weight>=1 else min(1,residual*math.exp(min(700,cfg.decay_per_day*age)))
                        c.execute('INSERT INTO observations VALUES(?,?,?,?,?,?,?,?,?)',(eid,a.last_seen,slot,'','',work.cipher.seal(canonical(claim.model_dump()).decode(),'obs:'+eid),salience,a.authority,a.reinforcement))
                        prior[digest([slot,eid])[:32]]=a
                for e in events:work.ingest(e)
                run_sleep_cycle(work,when)
                fresh=build_seed(work)
            result=list(historical)
            for a in fresh.anchors:
                prev=prior.get(a.anchor_id)
                if prev:
                    a=Anchor.model_validate({**a.model_dump(),'anchor_id':prev.anchor_id,'valid_from':prev.valid_from,'observations':prev.observations+a.observations-1,'authority':max(prev.authority,a.authority)})
                result.append(a)
            updated=pack_anchors(result,base.metadata.owner_id,stamp(when))
            data=encrypt_seed(updated,self.passphrase)
            # Validate before durable journal and replacement.
            verified=decrypt_seed(data,self.passphrase)
            with self.store.transaction() as c:
                c.execute("INSERT OR REPLACE INTO meta VALUES('commit_journal',?)",(self.store.cipher.seal(json.dumps({'old':sha(old),'new':sha(data),'ids':[e.id for e in events]}),'commit-journal'),))
            if sha(_read_file(self.path))!=sha(old):raise ValueError('Concurrent external seed modification')
            atomic_write(self.path,data)
            self.recover()
            self._cached=verified;self._file_id=self._identity()
            return verified,len(events)
