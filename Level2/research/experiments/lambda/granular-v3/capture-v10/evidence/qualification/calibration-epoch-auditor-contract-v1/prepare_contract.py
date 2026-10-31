"""Prepare exact source contract and reviewed pointer candidates; never install or approve."""
import argparse,hashlib,json,os
from pathlib import Path
H=Path(__file__).resolve().parent
REQUIRED={'python/archive.py','python/campaign.py','python/controller.py','python/platform_logs.py',
 'python/archive_auditor_session.py','python/calibration_epoch_admission.py','python/calibration_epoch_platform.py'}
def need(ok,code):
 if not ok:raise ValueError(code)
def raw_json(value):return (json.dumps(value,sort_keys=True,indent=2)+'\n').encode()
def digest(raw):return hashlib.sha256(raw).hexdigest()
def contained(root,name):
 p=Path(name);need(not p.is_absolute() and '..' not in p.parts,'RELATIVE_PATH');current=root
 for part in p.parts:current/=part;need(not current.is_symlink(),'SYMLINK')
 need(not any('reserve' in p.lower() or 'confirmation' in p.lower() for p in current.relative_to(root).parts),'PROTECTED_PATH');return current
def ref(root,name):
 raw=contained(root,name).read_bytes();return {'path':name,'bytes':len(raw),'sha256':digest(raw)}
def candidate(root):
 policy_path='python/archive_auditor_binding.json';policy=json.loads(contained(root,policy_path).read_bytes())
 compat=policy['compatibility'];receipt_path=compat['receipt_path'];receipt_raw=contained(root,receipt_path).read_bytes();need(digest(receipt_raw)==compat['receipt_sha256'],'ORIGINAL_COMPATIBILITY_RECEIPT_CHANGED')
 receipt=json.loads(receipt_raw);legacy=set(receipt['controller_only_changed_paths'])-{'python/archive_auditor_binding.json'}
 hashes={}
 overrides={'python/controller.py':H/'controller.py','python/archive_auditor_session.py':H/'archive_auditor_session.py','python/calibration_epoch_admission.py':H/'calibration_epoch_admission.py'}
 for name in sorted(REQUIRED|legacy):hashes[name]=digest((overrides.get(name) or contained(root,name)).read_bytes())
 return {'schema_version':1,'kind':'CALIBRATION_EPOCH_FINITE_AUDITOR_SOURCE_CONTRACT',
  'original_receipt_canonical_sha256':digest(json.dumps(receipt,sort_keys=True,separators=(',',':'),allow_nan=False).encode()),
  'original_declared_delta':receipt['controller_only_changed_paths'],'static_epoch_policy_ref':ref(root,'python/calibration_epoch_binding.json'),
  'managed_source_hashes':hashes}
def write(root,relative,value):
 need(not relative.startswith('python/'),'NO_ACTIVE_METADATA_INSTALL');target=contained(root,relative);target.parent.mkdir(parents=True,exist_ok=True)
 with target.open('xb') as stream:stream.write(raw_json(value));stream.flush();os.fsync(stream.fileno())
 fd=os.open(target.parent,os.O_RDONLY)
 try:os.fsync(fd)
 finally:os.close(fd)
 return ref(root,relative)
def main(argv=None):
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--root',type=Path,required=True);parser.add_argument('--output');parser.add_argument('--write',action='store_true');parser.add_argument('--review');parser.add_argument('--compatibility-plan',action='store_true')
 args=parser.parse_args(argv);root=args.root.resolve(strict=True);value=candidate(root);raw=raw_json(value)
 canonical_ref={'path':'python/calibration_epoch_auditor_contract.json','bytes':len(raw),'sha256':digest(raw)}
 if args.review:
  reviewed=json.loads(contained(root,args.review).read_bytes());need(reviewed.get('status')=='BOUNDED_GO_FOR_CALIBRATION_EPOCH_AUDITOR_SOURCE_COMPATIBILITY_NOT_CLOUD_ADMISSION' and reviewed.get('source_contract_ref')==canonical_ref,'ACTUAL_SEPARATE_REVIEW_REQUIRED');value={'review_ref':ref(root,args.review)}
 if args.compatibility_plan:
  need(bool(args.review),'REAL_REVIEW_REQUIRED_FOR_COMPATIBILITY_PLAN')
  import sys
  sys.path.insert(0,str(root/'python'))
  from archive import source_paths
  from controller import _source_map_from_freeze
  policy=json.loads(contained(root,'python/archive_auditor_binding.json').read_bytes());compat=policy['compatibility'];receipt=json.loads(contained(root,compat['receipt_path']).read_bytes())
  prior=receipt['previous_deployment_generation'];before,_=_source_map_from_freeze(root,root/prior['source_freeze_path'],previous=True)
  after={str(p.relative_to(root)):digest(p.read_bytes()) for p in source_paths(root) if str(p.relative_to(root))!='python/archive_auditor_binding.json'}
  overrides={'python/controller.py':H/'controller.py','python/archive_auditor_session.py':H/'archive_auditor_session.py','python/calibration_epoch_admission.py':H/'calibration_epoch_admission.py'}
  for name,p in overrides.items():after[name]=digest(p.read_bytes())
  pointer_raw=raw_json(value);pointer_ref={'path':'python/calibration_epoch_auditor_review.json','bytes':len(pointer_raw),'sha256':digest(pointer_raw)}
  after[canonical_ref['path']]=canonical_ref['sha256'];after[pointer_ref['path']]=pointer_ref['sha256'];after[args.review]=ref(root,args.review)['sha256']
  delta=sorted(p for p in set(before)|set(after) if before.get(p)!=after.get(p));delta.append('python/archive_auditor_binding.json');delta=sorted(delta)
  value={'schema_version':1,'status':'PLANNED_EXACT_SOURCE_COMPATIBILITY_NOT_FROZEN_OR_ADMITTED','effective_controller_only_changed_paths':delta,
    'effective_delta_sha256':digest((json.dumps(delta,sort_keys=True,separators=(',',':'))+'\n').encode()),
    'calibration_epoch_source_contract':{'contract_ref':canonical_ref,'review_pointer_ref':pointer_ref,'review_ref':ref(root,args.review),'cloud_admission':False},
    'original_receipt_sha256':compat['receipt_sha256'],'source_subjects':{name:ref(root,str(p.relative_to(root))) for name,p in overrides.items()},'cloud_admission':False}

 if args.write:
  need(bool(args.output),'OUTPUT_REQUIRED');result={'status':'CANDIDATE_WRITTEN_NOT_INSTALLED','output':write(root,args.output,value),'invoke_allowed':False}
 else:result={'status':'READ_ONLY_CANDIDATE_PREFLIGHT','canonical_contract_ref':canonical_ref,'managed_source_paths':sorted(candidate(root)['managed_source_hashes']),'review_pointer_available':bool(args.review),'invoke_allowed':False}
 print(json.dumps(result,sort_keys=True));return result
if __name__=='__main__':main()
