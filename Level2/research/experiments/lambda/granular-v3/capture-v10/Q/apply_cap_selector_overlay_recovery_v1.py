"""Apply only the reviewed three-file selector recovery; no cloud or query operation."""
import argparse,datetime,hashlib,importlib.util,json,os,sys
from pathlib import Path
r=Path(__file__).resolve().parents[1];sys.path.insert(0,str(r/'python'))
from actions import atomic_create_json,campaign_lock
b=r/'Q/runtime99-cohort-observer-transition-v1/cap-selector-overlay-recovery-v1';proposal_path=b/'proposal.json';review_path=b/'root-review.json';installer_path=r/'Q/runtime99-cohort-observer-transition-v1/graph-install-v1/install_graph_pack_v1_candidate.py'
def sha(raw):return hashlib.sha256(raw).hexdigest()
def ref(path):
 raw=path.read_bytes();return {'path':str(path.relative_to(r)),'bytes':len(raw),'sha256':sha(raw)}
def check(row):
 path=r/row['path'];assert not path.is_symlink() and path.is_file() and ref(path)==row,row['path'];return path
p=argparse.ArgumentParser();p.add_argument('--apply',action='store_true');p.add_argument('--root-review-sha256');a=p.parse_args()
proposal=json.loads(proposal_path.read_bytes());assert proposal['schema']=='runtime99-cap-selector-overlay-recovery-proposal-v1'
tri='evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1'
expected={'Q/runtime99-cohort-observer-transition-v1/cap-bootstrap-v1/candidate-v6.json',tri+'/root-review-v6.json',tri+'/activation-v6.json'}
assert {x['target_path'] for x in proposal['targets']}==expected and len(proposal['targets'])==3
assert sha(installer_path.read_bytes())=='f7ef4b12593ff5818a9032d7230bbaa4d1cbf5f2d4e5e1393d74f764590dedfc'
s=importlib.util.spec_from_file_location('reviewed_recovery_production_validation',installer_path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
def validate():
 assert sha((r/'evidence/source/freeze.json').read_bytes())==proposal['source_freeze_sha256']=='7f4e1ae2b2f8b6ebb4f97dbb5b17c6417248f411055da52c6b43cf66363c7dc1'
 assert sha((r/'evidence/build/manifest.json').read_bytes())==proposal['build_manifest_sha256']=='20d07d1449d41ffc8207c448fe28552d67257c7de6603424cbdce6ed96bb1811'
 for x in proposal['protected_bridge_refs']:check(x)
 check(proposal['failed_install_terminal_ref']);check(proposal['unselected_failed_candidate_ref'])
 for x in proposal['targets']:
  assert x['before_ref']['path']==x['after_ref']['path']==x['target_path']
  check(x['before_ref']);before=check(x['preserved_before_ref']).read_bytes();assert sha(before)==x['before_ref']['sha256']
  raw=check(x['proposed_ref']).read_bytes();assert len(raw)==x['after_ref']['bytes'] and sha(raw)==x['after_ref']['sha256']
 closure=m.load_v9_finalizer(r).validate(r);assert closure==json.loads((r/'Q/runtime99-cohort-observer-transition-v1/source-package-v1/remote-closure-v9-candidate.json').read_bytes())
 return closure
with campaign_lock(r):
 validate()
 if not a.apply:
  print(json.dumps({'status':'RECOVERY_PREFLIGHT_VERIFIED_NO_WRITES','proposal_ref':ref(proposal_path),'target_count':3,'campaign_admission':False}));sys.exit(0)
 assert a.root_review_sha256 and sha(review_path.read_bytes())==a.root_review_sha256
 review=json.loads(review_path.read_bytes());assert review['schema']=='runtime99-cap-selector-overlay-recovery-root-review-v1' and review['reviewed_by']=='root' and review['proposal_ref']==ref(proposal_path) and review['executor_ref']==ref(Path(__file__).resolve()) and review['targets']==proposal['targets']
 assert review['authority']=={'local_selector_recovery':True,'source_mutation':False,'native_mutation':False,'attempt_limit_changes':False,'campaign_admission':False,'cloud_calls':False,'query_invoked':False,'reserve_access':False}
 run=b/'apply-v1';run.mkdir();started={'schema':'runtime99-cap-selector-overlay-recovery-apply-v1','campaign_id':'lambda-granular-v3-capture-r10','status':'STARTED','started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'proposal_ref':ref(proposal_path),'root_review_ref':ref(review_path),'targets':proposal['targets'],'query_invoked':False,'cloud_calls':False}
 atomic_create_json(run/'started.json',started);written=[]
 try:
  for i,x in enumerate(proposal['targets'],1):
   assert ref(r/x['target_path'])==x['before_ref'];atomic_create_json(run/f'write-{i}-intent.json',x)
   target=r/x['target_path'];raw=(r/x['proposed_ref']['path']).read_bytes();temp=target.with_name(target.name+'.selector-recovery-tmp');assert not temp.exists()
   with temp.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
   os.replace(temp,target);fd=os.open(target.parent,os.O_RDONLY);os.fsync(fd);os.close(fd)
   actual=ref(target);assert actual==x['after_ref'];written.append(actual);atomic_create_json(run/f'write-{i}-terminal.json',{'status':'WRITE_VERIFIED','ref':actual})
  for x in proposal['protected_bridge_refs']:check(x)
  outcome=m.run_production_validators(r)
  closure=m.load_v9_finalizer(r).validate(r);assert closure==json.loads((r/'Q/runtime99-cohort-observer-transition-v1/source-package-v1/remote-closure-v9-candidate.json').read_bytes())
  terminal={**started,'status':'SELECTOR_RECOVERY_AND_PRODUCTION_VALIDATORS_PASSED_NOT_ADMISSION','written_refs':written,'production_validation':outcome,'source_closure_replay_passed':True,'completed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()}
  atomic_create_json(run/'terminal.json',terminal);print(json.dumps(terminal))
 except BaseException as e:
  atomic_create_json(run/'terminal.json',{**started,'status':'FAILED_RETAINED_REVIEW_REQUIRED','written_refs':written,'error_type':type(e).__name__,'error':str(e)[:1000]});raise
