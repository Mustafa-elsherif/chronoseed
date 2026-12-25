"""Disjoint fictional calibration and evaluation sets; not population-level validation."""
import argparse,json,itertools
from dataclasses import asdict
from pathlib import Path
from chronoseed.core.semantic import load_embedding,load_nli,similarity,NLIGate
LABELS=('entailment','neutral','contradiction')
# Ten per label in each disjoint split. Same-topic neutral examples are intentional.
CAL={
'entailment': [('I live in Rome.','Rome is my home.'),('I work at Cedar Labs.','Cedar Labs employs me.'),('I drink tea every morning.','I drink tea daily.'),('My only pet is a dog.','I have a dog.'),('I travel by train to work.','My commute uses rail.'),('I prefer paper books.','I like printed books better.'),('I code exclusively in Rust.','Rust is the only language I code in.'),('My meeting begins at noon.','My meeting starts at twelve midday.'),('I have two bikes.','I own a pair of bicycles.'),('I am vegetarian.','I do not eat meat.')],
'neutral':[('I prefer Python.','My cat is asleep.'),('I live in Rome.','I visited Paris.'),('I work remotely.','My sister works in an office.'),('I drink tea.','I also like coffee.'),('I use Rust.','I am learning Go.'),('I walk to work.','I own a bicycle.'),('My favorite book is Dune.','I read Foundation yesterday.'),('I have a dog.','My neighbor has a cat.'),('I work on Fridays.','I have a meeting on Monday.'),('I like jazz.','I listened to rock this morning.')],
'contradiction':[('I live in Rome now.','I no longer live in Rome.'),('I prefer Python to Rust.','I prefer Rust to Python.'),('I work only remotely.','I never work remotely.'),('I drink tea daily.','I never drink tea.'),('I have exactly one dog.','I have no dogs.'),('I commute by train every day.','I never commute by train.'),('My meeting is at noon.','My meeting is not at noon.'),('I am vegetarian.','I eat meat every day.'),('I own two bikes.','I own no bicycles.'),('I use only Linux.','I use only Windows.')]
}
TEST={
'entailment':[('My residence is Cairo.','I live in Cairo.'),('I am employed by Nova.','I work for Nova.'),('I always take the bus to work.','I commute by bus every day.'),('My favorite editor is Neovim.','Neovim is my preferred editor.'),('I own a single cat.','I have a cat.'),('I do not drink alcohol.','I abstain from alcohol.'),('I exercise each Saturday.','I exercise weekly on Saturdays.'),('I read e-books exclusively.','I read only digital books.'),('My appointment is at 3 pm.','My appointment starts at fifteen hundred.'),('I have lived here since 2020.','I lived here in 2021.')],
'neutral':[('I prefer Java.','My dinner is ready.'),('I prefer Java.','I use Kotlin for one project.'),('My home is Cairo.','My brother lives in Dubai.'),('I am a runner.','I bought a swimming cap.'),('I dislike coffee.','My friend drinks coffee.'),('I work at Nova.','I applied to another company.'),('I read digital books.','I own a printed dictionary.'),('I have a cat.','I want to adopt a dog.'),('I work on Tuesdays.','I took last Friday off.'),('I prefer Neovim.','I installed VS Code.')],
'contradiction':[('I prefer Java over Kotlin.','I prefer Kotlin over Java.'),('I live in Cairo now.','Cairo is no longer my home.'),('I work only at Nova.','I no longer work at Nova.'),('I run every morning.','I never run in the morning.'),('I have no cats.','I own a cat.'),('I never drink coffee.','I drink coffee every morning.'),('I use only Neovim.','I use only VS Code.'),('My appointment is at 3 pm.','My appointment is at 4 pm, not 3.'),('I read only printed books.','I read exclusively digital books.'),('I commute exclusively by bus.','I never travel to work by bus.')]
}
def measure(rows,predict):
    matrix=[[0]*3 for _ in LABELS]
    for expected,sim,scores in rows:matrix[LABELS.index(expected)][LABELS.index(predict(sim,scores))]+=1
    tp=matrix[2][2];fp=matrix[0][2]+matrix[1][2];fn=sum(matrix[2])-tp;tn=len(rows)-tp-fp-fn
    prec=tp/max(1,tp+fp);rec=tp/max(1,tp+fn)
    return dict(labels=list(LABELS),confusion_matrix=matrix,accuracy=sum(matrix[i][i] for i in range(3))/len(rows),contradiction_precision=prec,contradiction_recall=rec,contradiction_f1=2*prec*rec/max(1e-12,prec+rec),false_positive_rate=fp/max(1,fp+tn),neutral_false_positive_rate=matrix[1][2]/sum(matrix[1]),pairs=len(rows))
def run(emb,nli):
    def rows(split):return [(label,similarity(emb,a,b),nli.score(a,b)) for label,pairs in split.items() for a,b in pairs]
    cal=rows(CAL);test=rows(TEST)
    choices=[]
    for sim,margin,prob in itertools.product((.3,.4,.45,.5,.55,.6),(.2,.35,.5,.65,.8),(.7,.8,.9,.95)):
        gate=NLIGate(sim,margin,prob);m=measure(cal,gate.classify)
        # Prefer fewer false alarms at comparable F1; do not tune on test.
        choices.append((m['contradiction_f1']-.5*m['false_positive_rate'],m['accuracy'],-m['false_positive_rate'],sim,margin,prob,gate))
    gate=max(choices,key=lambda x:x[:-1])[-1]
    return dict(calibration_pairs=len(cal),evaluation_pairs=len(test),model=emb.name,nli=nli.name,selected_gate=asdict(gate),calibration=measure(cal,gate.classify),baseline_argmax=measure(test,lambda _,s:max(vars(s),key=vars(s).get)),v020_threshold=measure(test,lambda sim,s: 'contradiction' if sim>=.30 and s.contradiction>=.90 else 'entailment' if sim>=.30 and s.entailment>=.90 else 'neutral'),rc1_provisional=measure(test,NLIGate(.45,.35,.90).classify),rc1_default=measure(test,NLIGate().classify),calibrated=measure(test,gate.classify),scope='Hand-authored disjoint fictional pairs; rates are not general population estimates. Neutral abstentions include gate rejections.')
def main():
    p=argparse.ArgumentParser();p.add_argument('--embedding',required=True);p.add_argument('--nli',required=True);p.add_argument('--backend',default='onnx');p.add_argument('--output',type=Path,default=Path('benchmarks/nli-calibration.json'));a=p.parse_args();emb=load_embedding(a.embedding,a.backend);nli=load_nli(a.nli)
    if nli is None or emb.name=='feature-hash-96':raise SystemExit('Actual local weights required')
    result=run(emb,nli);a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(result,indent=2)+'\n');print('NLI_CALIBRATION_JSON='+json.dumps(result))
if __name__=='__main__':main()
