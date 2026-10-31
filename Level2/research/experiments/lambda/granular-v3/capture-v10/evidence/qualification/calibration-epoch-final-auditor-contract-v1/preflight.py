"""Read-only proposed finite source delta and actual native-input comparison."""
import hashlib,importlib.util,json,sys
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[3];HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'python'))
import controller,campaign

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def preflight():
 base=ROOT/'evidence/qualification/calibration-epoch-runtime-bridge-v1/candidate/python'
 contract=json.loads((HERE/'source-contract.candidate.json').read_bytes())
 actual,refs=controller._source_map_from_freeze(ROOT,ROOT/'evidence/source/freeze.json',previous=False)
 proposed=dict(actual);subjects={}
 for path in contract['managed_source_hashes']:
  rel=Path(path).relative_to('python') if path.startswith('python/') else None
  overlay=HERE/'candidate'/path
  candidate=overlay if overlay.is_file() else base/rel if rel is not None and (base/rel).is_file() else ROOT/path
  value=sha(candidate)
  if value!=contract['managed_source_hashes'][path]:raise ValueError('PROPOSED_MANAGED_BYTES_CHANGED:'+path)
  proposed[path]=value;subjects[path]={'candidate_path':str(candidate.relative_to(ROOT)),'sha256':value}
 for ref in contract['preserved_original_contract_refs']:
  if sha(ROOT/ref['path'])!=ref['sha256']:raise ValueError('PRESERVED_BYTES_CHANGED')
  proposed[ref['path']]=ref['sha256']
 proposed['python/calibration_epoch_auditor_contract.json']=sha(HERE/'source-contract.candidate.json')
 spec=importlib.util.spec_from_file_location('proposed_epoch_admission',HERE/'candidate/python/calibration_epoch_admission.py');admission=importlib.util.module_from_spec(spec)
 sys.path.insert(0,str(base));spec.loader.exec_module(admission)
 with patch.dict(sys.modules,{'calibration_epoch_admission':admission}):
  original=controller._worker_input_map_from_source_map(ROOT,actual)
  candidate=controller._worker_input_map_from_source_map(ROOT,proposed)
 if len(original)!=24413 or original!=candidate:raise ValueError('PROPOSED_NATIVE_INPUTS_CHANGED')
 delta=sorted(p for p in set(actual)|set(proposed) if actual.get(p)!=proposed.get(p))
 return {'schema_version':1,'scope':'READ_ONLY_PROPOSED_SOURCE_CONTRACT_NOT_ADMISSION','cloud_admission':False,'actual_current_source_freeze_sha256':sha(ROOT/'evidence/source/freeze.json'),'managed_files':len(subjects),'proposed_delta':delta,'subject_map':subjects,'native_input_files':len(original),'identical_native_input_map':True,'native_input_map_sha256':hashlib.sha256((json.dumps(original,sort_keys=True,separators=(',',':'))+'\n').encode()).hexdigest(),'review_pointer_replacement_pending':True,'runtime_binding_not_issued':True,'limitation':'Projected native map covers present candidate bytes and preserved dependencies; later runtime binding/review bytes require final proof again.'}
if __name__=='__main__':print(json.dumps(preflight(),sort_keys=True,indent=2))
