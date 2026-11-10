"""Exercise installed strict receipt loader on exact bytes in a disposable root."""
from pathlib import Path
import sys,json,datetime,hashlib,tempfile,shutil
BASE=Path(__file__).resolve().parent;CAP=BASE.parents[1]
sys.path.insert(0,str(CAP/'python'));import controller
now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
if sys.flags.optimize:raise RuntimeError('OPTIMIZED_ASSERTIONS_FORBIDDEN')
candidate=BASE/'candidate-final.json';doc=json.loads(candidate.read_bytes());aid=doc['attempt_id']
assert aid=='371dc6b5-19c4-4c92-8faa-67af30e9380f'
live=CAP/f'evidence/reviews/recorder-capacity-loss/{aid}.json';assert not live.exists()
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
before=sha(CAP/'evidence/raw/overhead.jsonl')
with (BASE/'loader-preflight-started.json').open('x')as f:json.dump({'status':'STARTED','started_utc':now(),'candidate_sha256':sha(candidate),'operation':'Installed strict loader in disposable exact-byte root; no live receipt','query_invoked':False},f,indent=2)
with tempfile.TemporaryDirectory(prefix='edinburgh-recorder-review-371dc6b5-')as folder:
 root=Path(folder)
 def copy(relative):
  rel=Path(relative);assert not rel.is_absolute()and '..'not in rel.parts
  source=CAP/rel;target=root/rel;assert source.resolve().is_relative_to(CAP)and source.is_file()and not source.is_symlink()
  target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target);assert sha(source)==sha(target)
 for rel in ['config/campaign.json','evidence/source/freeze.json',*[r['path']for r in doc['evidence_refs'].values()]]:copy(rel)
 target=root/f'evidence/reviews/recorder-capacity-loss/{aid}.json';target.parent.mkdir(parents=True);target.write_bytes(candidate.read_bytes())
 ledger=root/'evidence/raw/overhead.jsonl';ledger.parent.mkdir(parents=True);ledger.write_bytes((BASE/'dispatch.raw.json').read_bytes().rstrip(b'\n')+b'\n'+(BASE/'outcome.raw.json').read_bytes().rstrip(b'\n')+b'\n')
 outcome=json.loads((BASE/'outcome.raw.json').read_bytes());config=json.loads((CAP/'config/campaign.json').read_bytes())
 assert controller.reviewed_recorder_capacity_loss(root,config,'overhead',outcome,[])is True
assert not live.exists()and sha(CAP/'evidence/raw/overhead.jsonl')==before
with (BASE/'loader-preflight-result.json').open('x')as f:json.dump({'status':'POSTREVIEW_CANDIDATE_ACCEPTED_BY_INSTALLED_LOADER_IN_ISOLATION','finished_utc':now(),'candidate_sha256':sha(candidate),'live_review_written':False,'live_ledger_unchanged':True,'temporary_root_removed':True,'query_invoked':False,'reserve_access':False},f,indent=2)
print('Installed loader accepted exact candidate in isolation; live receipt remains absent.')
