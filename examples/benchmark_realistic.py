"""Fixed fictional multi-topic evaluation; no repeated event templates or private data."""
from __future__ import annotations
import argparse,json,statistics,time,platform
from datetime import datetime,timedelta,timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from chronoseed.core.ingestion import Claim,MemoryEvent,MemoryStore
from chronoseed.core.consolidation import run_sleep_cycle
from chronoseed.core.seed_packer import SeedPacker
from chronoseed.core.adapter import MockAdapter

# Distinct natural-language observations, annotated slots only where no narrow parser exists.
EVENTS=[
('programming_language','Python','I prefer Python'),
('workplace','Orion Studio','My first job was with the design team at Orion Studio.'),
('exercise','walking','I started taking an evening walk to clear my head.'),
('residence','Alexandria','I live in Alexandria'),
('reading_genre','science fiction','The space opera I finished made me choose science fiction for my reading list.'),
('editor','VS Code','My preferred editor is VS Code'),
('travel_destination','Italy','For the next holiday I am planning a trip to Italy.'),
('drink','coffee','My favorite drink is coffee'),
('music','jazz','I listen to jazz while doing design work.'),
('meeting_time','morning','Morning meetings fit my schedule best.'),
('learning_style','projects','I learn best by building projects.'),
('database','PostgreSQL','My preferred database is PostgreSQL'),
('snack','chips','My favorite snack is chips'),
('transport','train','I take the train for my commute.'),
('language_study','Spanish','I enrolled in a Spanish evening course.'),
('travel_budget','moderate','I set aside a moderate travel budget this year.'),
('book_format','paperback','Paperback books are easiest for me to carry.'),
('pet','cat','I adopted a cat from a shelter.'),
('work_schedule','hybrid','I arranged a hybrid work schedule with my team.'),
('project','weather dashboard','My current side project is a weather dashboard.'),
('programming_language','Rust','I dropped Python for Rust because of speed'),
('workplace','Cedar Labs','I left Orion Studio and joined Cedar Labs.'),
('exercise','cycling','I replaced evening walks with cycling.'),
('residence','Cairo','I live in Cairo'),
('reading_genre','history','I have moved away from space fiction toward history books.'),
('editor','Neovim','My preferred editor is Neovim'),
('travel_destination','Japan','The Italy plans fell through; Japan is now my chosen holiday.'),
('drink','tea','My favorite drink is tea'),
('meeting_time','afternoon','Afternoon meetings now fit better after a schedule change.'),
('database','DuckDB','My preferred database is DuckDB'),
('transport','bus','The new commute means I take the bus instead of the train.'),
('work_schedule','remote','My team has switched to fully remote work.'),
('project','energy forecast','I finished the dashboard and started an energy forecast.'),
('book_format','ebook','I now read ebooks on the train instead of carrying paperbacks.'),
('hobby','woodworking','I enrolled in a weekend woodworking workshop.'),
('meal_preference','vegetarian','I have been choosing vegetarian lunches.'),
('learning_style','projects','Building a small prototype remains my best way to understand a topic.'),
('music','jazz','I still put on a jazz playlist when sketching.'),
('language_study','Spanish','I signed up for a second Spanish class.'),
('pet','cat','My cat has settled into the new apartment.'),
]
PARSED={'programming_language','residence','editor','drink','database','snack'}
QUERIES={'programming_language':'Which programming language do I prefer?','workplace':'Where is my workplace?','exercise':'What exercise do I do?','residence':'What is my residence?','reading_genre':'What reading genre do I prefer?','editor':'Which editor do I use?','travel_destination':'What is my travel destination?','drink':'What drink do I prefer?','meeting_time':'What meeting time works for me?','database':'Which database do I use?','transport':'What transport do I use?','work_schedule':'What work schedule do I have?','project':'What project am I working on?','book_format':'What book format do I use?'}

PARAPHRASES={'programming_language':'What should I write my next application in?','workplace':'Who employs me these days?','exercise':'How do I keep fit after work?','residence':'Which city is home now?','reading_genre':'What kinds of stories are on my bookshelf?','editor':'What do I open to edit source files?','travel_destination':'Where am I planning to vacation?','drink':'What beverage would I order?','meeting_time':'When should we schedule a call?','database':'What engine do I use to store and analyze tables?','transport':'How do I get to the office?','work_schedule':'Do I go into the office every day?','project':'What am I building on the side?','book_format':'Do I read physical or digital books?'}

def run()->dict:
    start=datetime(2024,1,1,tzinfo=timezone.utc);end=datetime(2026,1,1,tzinfo=timezone.utc)
    with TemporaryDirectory() as root:
        store=MemoryStore(Path(root)/'db.sqlite','fictional-diverse');raw=0;expected={};changed=set();t=time.perf_counter()
        for i,(slot,value,text) in enumerate(EVENTS):
            if slot in expected and expected[slot]!=value:changed.add(slot)
            expected[slot]=value
            e=MemoryEvent(id=f'fiction-{i}',timestamp=start+timedelta(days=17*i),modality='preference',content=text,salience_score=.02 if slot=='snack' else .95,claim=None if slot in PARSED else Claim(predicate=slot,value=value))
            raw+=len(e.model_dump_json().encode());store.ingest(e)
        ingest=time.perf_counter()-t;t=time.perf_counter();report=run_sleep_cycle(store,end);sleep=time.perf_counter()-t
        path=Path(root)/'identity.cseed';password='fictional-benchmark-only';t=time.perf_counter();SeedPacker(store).export_seed(path,password);export=time.perf_counter()-t
        a=MockAdapter();t=time.perf_counter();a.load(path,password);load=time.perf_counter()-t
        anchors={x.predicate:x.value for x in a.seed.anchors if x.status=='active'};correct=sum(anchors.get(s)==expected[s] and any(x.predicate==s and x.status=='superseded' for x in a.seed.anchors) for s in changed)
        hits=0;lat=[];rank_details=[]
        for slot,q in QUERIES.items():
            t=time.perf_counter();rank=a.injector.rank(a.seed,q)[:3];a.query(q);lat.append((time.perf_counter()-t)*1000)
            hit=any(x.predicate==slot and x.value==expected[slot] for x in rank);hits+=hit;rank_details.append({'slot':slot,'hit':hit})
        paraphrase_hits=sum(any(a0.predicate==slot and a0.value==expected[slot] for a0 in a.injector.rank(a.seed,q)[:3]) for slot,q in PARAPHRASES.items())
        n=path.stat().st_size
        return dict(events=len(EVENTS),explicit_claim_events=sum(s not in PARSED for s,_,_ in EVENTS),raw_event_json_bytes=raw,encrypted_seed_bytes=n,compression_ratio=raw/n,content_utf8_bytes=sum(len(text.encode()) for _,_,text in EVENTS),paraphrase_recall_at_3_pct=100*paraphrase_hits/len(PARAPHRASES),paraphrase_queries=len(PARAPHRASES),paraphrase_hits=paraphrase_hits,contradictions=len(changed),contradictions_correct=correct,contradiction_resolution_accuracy_pct=100*correct/len(changed),recall_at_3_pct=100*hits/len(QUERIES),recall_queries=len(QUERIES),recall_hits=hits,ingest_ms=ingest*1000,consolidation_ms=sleep*1000,export_ms=export*1000,load_ms=load*1000,mean_rank_and_query_ms=statistics.mean(lat),max_rank_and_query_ms=max(lat),lifecycle_ms=(sleep+export+load)*1000,active=report['active'],superseded=report['superseded'],pruned=report['pruned'],embedding=store.embedding_provider.name,nli=store.nli_provider.name if store.nli_provider else None,python=platform.python_version(),rank_details=rank_details,scope='Hand-authored fictional non-repetitive events; annotated claims plus narrow parser. Not a learned NLI benchmark, not real user data, not LLM inference.')

def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=Path('benchmarks/realistic-eval.json'));a=p.parse_args();r=run();a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2))
if __name__=='__main__':main()
