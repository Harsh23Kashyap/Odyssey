"""Finite root-reviewed source17 metadata issuer. Default is read-only; no AWS."""
import argparse,hashlib,importlib.util,json,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
SOURCE='99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084'
BUILD='2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b'
PREFIX='harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75'
E='evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/'
PATHS={E+n for n in ('candidate.json','root-review-v1.json','activation-v1.json','readiness-restart-review-v1.json')}
PINS={'prepare_metadata_source17.py':'d0a24a7f43600a2d1adb2673d6bf9cf98675a1bdd1ffcb1124697008b6536c65','validate_issued_graph_source17.py':'ce50940e7a74740b044540d2c42925af21cc71a514d50dd10e00ea2f6075e680'}
def need(v,c):
 if not v:raise ValueError(c)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def enc(d):return(json.dumps(d,indent=2,sort_keys=True)+'\n').encode()
def safe(root,rel,exists=True):
 p=Path(rel);need(not p.is_absolute()and '..'not in p.parts and not {'reserve','sealed-reserve'}.intersection(x.casefold()for x in p.parts),'ROOT_NONSEALED_PATH_REQUIRED');q=root/p;need(not any(x.is_symlink()for x in(q,*q.parents)),'SYMLINK_REFUSED');need(not exists or q.is_file(),'REGULAR_INPUT_REQUIRED');return q
def bound(root,ref):
 p=safe(root,ref['path']);raw=p.read_bytes();need(len(raw)==ref['bytes']and sha(raw)==ref['sha256'],'REFERENCE_DRIFT:'+ref['path']);return raw
def mod(name):
 p=HERE/name;need(sha(p.read_bytes())==PINS[name],'PINNED_HELPER_DRIFT');s=importlib.util.spec_from_file_location(name.replace('.','_'),p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def plan(root,proposal,proposal_sha,index):
 raw=safe(root,proposal).read_bytes();need(sha(raw)==proposal_sha,'PROPOSAL_DRIFT');d=json.loads(raw);pins=d['active_generation_pins'];need(pins=={'source_freeze_sha256':SOURCE,'build_manifest_sha256':BUILD,'deployment_index_sha256':index,'function_prefix':PREFIX},'EXACT_GENERATION_PINS_REQUIRED');docs=d['proposed_documents'];need(set(docs)==PATHS,'EXACT_FOUR_DOCUMENTS_REQUIRED');n=docs[E+'readiness-restart-review-v1.json'];need(n['reviewed_by']!='ROOT_REVIEW_REQUIRED_BEFORE_ISSUANCE'and n['reviewed_utc']!='ROOT_REVIEW_REQUIRED_BEFORE_ISSUANCE','ACTUAL_ROOT_REVIEW_FIELDS_REQUIRED');fresh=mod('prepare_metadata_source17.py').derive(root,SOURCE,BUILD,index,PREFIX,n['reviewed_by'],n['reviewed_utc']);need(fresh==d,'REVIEWED_PROPOSAL_NOT_EXACT_FRESH_DERIVATION');need(d['cap_before']==7 and d['proposed_cap_after']==9 and d['shared_ceiling']==231 and d['global_ceiling']==15584,'UNCHANGED_CAP_SCOPE_REQUIRED');return d

def execute(root,args):
 import campaign
 from actions import run_action,campaign_lock,atomic_create,atomic_create_json
 initial=plan(root,args.proposal,args.proposal_sha256,args.deployment_index_sha256);reviewraw=safe(root,args.review).read_bytes();need(sha(reviewraw)==args.review_sha256,'ROOT_REVIEW_DRIFT');review=json.loads(reviewraw);need(review.get('status')=='ROOT_APPROVED_EXACT_SOURCE17_METADATA_ISSUANCE'and review.get('script_sha256')==sha(Path(__file__).read_bytes())and review.get('proposal_sha256')==args.proposal_sha256 and review.get('deployment_index_sha256')==args.deployment_index_sha256 and review.get('lambda_invocation_authorized')is False and review.get('budget_limits_changed')is False,'EXACT_ROOT_REVIEW_REQUIRED')
 def body(ad):
  current=plan(root,args.proposal,args.proposal_sha256,args.deployment_index_sha256);need(current==initial,'INPUTS_CHANGED')
  with campaign_lock(root):
   snapshots={}
   for row in current['preserve_before_supersede']:
    ref=row['original_ref'];raw=bound(root,ref);history=safe(root,row['required_history_path'],False);need(history.name==sha(raw)+'.json','CONTENT_ADDRESSED_HISTORY_REQUIRED');snapshots[ref['path']]=raw
    if history.exists():need(history.read_bytes()==raw,'HISTORY_CONFLICT')
   ledger=safe(root,'evidence/raw/readiness.jsonl').read_bytes();need(len(ledger.splitlines())==current['readiness_ledger_rows']and current['charged_dispatches']==current['settled_dispatches'],'SETTLED_LEDGER_REQUIRED');restart=current['proposed_documents'][E+'readiness-restart-review-v1.json'];need(len(ledger)==restart['baseline_ledger_prefix_bytes']and sha(ledger)==restart['baseline_ledger_prefix_sha256'],'LOCKED_LEDGER_PREFIX_DRIFT');need(sha(safe(root,'evidence/source/freeze.json').read_bytes())==SOURCE and sha(safe(root,'evidence/build/manifest.json').read_bytes())==BUILD,'LOCKED_GENERATION_DRIFT');indexref=current['proposed_documents'][E+'candidate.json']['successor_index_ref'];bound(root,indexref)
   for row in current['preserve_before_supersede']:atomic_create(safe(root,row['required_history_path'],False),snapshots[row['original_ref']['path']])
   for rel in sorted(PATHS):
    target=safe(root,rel,False);campaign.supersede_json(target,current['proposed_documents'][rel],target.parent/'history')
   for rel,raw in snapshots.items():
    if rel not in PATHS:need(safe(root,rel).read_bytes()==raw,'PROTECTED_METADATA_CHANGED:'+rel)
   need(safe(root,'evidence/raw/readiness.jsonl').read_bytes()==ledger,'LEDGER_CHANGED')
  # Existing validator takes its own campaign lock; never replace or bypass it.
  result=mod('validate_issued_graph_source17.py').check(root,SOURCE,BUILD,args.deployment_index_sha256,PREFIX)
  with campaign_lock(root):
   for rel in PATHS:need(safe(root,rel).read_bytes()==enc(current['proposed_documents'][rel]),'ISSUED_METADATA_DRIFT')
   for rel,raw in snapshots.items():
    if rel not in PATHS:need(safe(root,rel).read_bytes()==raw,'PROTECTED_METADATA_CHANGED:'+rel)
   need(safe(root,'evidence/raw/readiness.jsonl').read_bytes()==ledger,'LEDGER_CHANGED_DURING_VALIDATION')
   out=ad/'issued-graph.json';atomic_create_json(out,{'status':'EXACT_SOURCE17_FOUR_DOCUMENTS_ISSUED_GRAPH_VERIFIED','validation':result,'proposal_sha256':args.proposal_sha256,'lambda_invoked':False,'budget_limits_changed':False});return {'artifact_paths':[out,*[root/x for x in sorted(PATHS)]],'status':'EXACT_SOURCE17_METADATA_ISSUED_NOT_QUERY_ADMISSION'}
 inputs=[Path(__file__),safe(root,args.proposal),safe(root,args.review),*[HERE/n for n in PINS]]
 receipt=run_action(root,'source17-root-reviewed-four-metadata-issuance',[sys.executable,__file__,*sys.argv[1:]],body,inputs=inputs,why='Issue only four root-reviewed current-generation metadata documents after exact history preservation, then strict real graph validation; no AWS/query.');return {'action_id':receipt['action_id'],'status':receipt['status']}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--proposal',required=True);p.add_argument('--proposal-sha256',required=True);p.add_argument('--deployment-index-sha256',required=True);p.add_argument('--execute',action='store_true');p.add_argument('--review');p.add_argument('--review-sha256');a=p.parse_args();root=a.root.resolve();sys.path.insert(0,str(root/'python'))
 if a.execute:need(a.review and a.review_sha256,'ROOT_REVIEW_REQUIRED');result=execute(root,a)
 else:d=plan(root,a.proposal,a.proposal_sha256,a.deployment_index_sha256);result={'status':'EXACT_FOUR_METADATA_PLAN_ONLY','proposed_refs':d['proposed_refs'],'preservation_count':len(d['preserve_before_supersede']),'aws_called':False,'metadata_written':False}
 print(json.dumps(result,indent=2,sort_keys=True))
