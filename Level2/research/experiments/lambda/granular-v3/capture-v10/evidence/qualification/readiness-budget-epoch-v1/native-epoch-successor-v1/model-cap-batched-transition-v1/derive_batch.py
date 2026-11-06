"""Inactive exact controller batch derivation; never installs, issues or contacts AWS."""
import argparse,copy,hashlib,importlib.util,json,re
from pathlib import Path
MODEL_PATHS={'config/model-protocol.json','python/models.py','python/model_production_adapter/analysis/model-protocol.json','python/model_production_adapter/runtime/core.py','python/model_production_adapter/runtime/schema4.py','python/model_production_adapter/runtime/adapter-pins.json'}
GATE='python/current_native_qualification_transition.py'
OLD_AUTH='evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/native-transition-authority-v1.json'
NEW_BASE='evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/model-cap-batched-transition-v1'
def need(ok,msg):
 if not ok:raise ValueError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
def encode(d):return(json.dumps(d,indent=2,sort_keys=True)+'\n').encode()
def safe(root,rel):
 p=Path(rel);need(not p.is_absolute()and '..'not in p.parts and p.parts,'PATH_SCOPE');need(not any('reserve'in x.casefold()or 'sealed'in x.casefold()for x in p.parts),'PROTECTED_PATH');q=root/p;need(not any(x.is_symlink()for x in (q,*q.parents)),'SYMLINK');return q
def row(raw):return {'bytes':len(raw),'sha256':sha(raw)}
def normalize(raw):
 result,count=re.subn(rb'(?m)^AUTHORITY_SHA256=(?:None|"[0-9a-f]{64}")$',b'AUTHORITY_SHA256=None',raw);need(count==1,'ONE_AUTHORITY_PIN');return result
def tables(parent,active,current,changes):
 after=copy.deepcopy(current)
 for p,b in changes.items():after[p]=({'bytes':len(normalize(b))+62,'normalized_sha256':sha(normalize(b))}if p==GATE else row(b))
 def delta(before):return {p:{'before':before.get(p),'after':after[p]}for p in sorted(set(before)|set(after))if before.get(p)!=after.get(p)}
 return delta(active),delta(parent),after
def prepare(root,model_stage,cap_proposal=None):
 root=root.resolve();oldraw=safe(root,OLD_AUTH).read_bytes();need(sha(oldraw)=='2b368caa28c9845f283e77c4222f54b1ffc72c2846ffc436c02418d63ef870ca','OLD_AUTHORITY_PIN');authority=json.loads(oldraw)
 sp=importlib.util.spec_from_file_location('read_only_native_gate',root/GATE);gate=importlib.util.module_from_spec(sp);sp.loader.exec_module(gate)
 active=gate.source_rows(json.loads(safe(root,authority['active_freeze']['path']).read_bytes()));parentauth=json.loads(safe(root,authority['parent_native_authority']['path']).read_bytes());parent=gate.source_rows(json.loads(safe(root,parentauth['parent_freeze']['path']).read_bytes()));currentraw=safe(root,'evidence/source/freeze.json').read_bytes();current=gate.source_rows(json.loads(currentraw))
 changes={p:(model_stage/p).read_bytes()for p in MODEL_PATHS}
 original_gate=(root/GATE).read_bytes();newgate=normalize(original_gate)
 replacements={OLD_AUTH:NEW_BASE+'/native-transition-authority-v2.json',gate.CANDIDATE_PATH:NEW_BASE+'/source-transition-candidate-v2.json',gate.REVIEW_PATH:NEW_BASE+'/source-transition-root-review-v2.json'}
 for before,after in replacements.items():need(newgate.count(before.encode())==1,'EXACT_GATE_PATH_LITERAL');newgate=newgate.replace(before.encode(),after.encode())
 changes[GATE]=newgate;pending=['ACTUAL_USER_CAP_CONSENT','FINAL_CAP_CANDIDATE_AND_TESTS','FINAL_BATCH_TESTS_AND_ROOT_REVIEW'];caprefs=None
 if cap_proposal:
  cap=json.loads(safe(root,cap_proposal).read_bytes());need(cap.get('status')=='INACTIVE_CAP_AMENDMENT_PROPOSAL_NOT_APPROVAL','CAP_PROPOSAL_STATUS');need(isinstance(cap.get('files'),list)and cap['files'],'CAP_FILES');caprefs={'path':str(cap_proposal),'sha256':sha(safe(root,cap_proposal).read_bytes())}
  for entry in cap['files']:
   p=entry['path'];need(p in {'python/readiness_budget_epoch_admission.py','python/readiness_cell_cap_extension.py','python/readiness_budget_epoch_policy.py','python/local_native_qualification_compatibility.py','tests/test_readiness_budget_epoch_admission.py','tests/test_readiness_budget_epoch_policy.py'},'CAP_EXACT_SOURCE_SCOPE');raw=safe(root,entry['candidate_path']).read_bytes();need(row(raw)==entry['after'],'CAP_SOURCE_HASH');
   if entry['before'] is None:need(not safe(root,p).exists(),'CAP_NEW_TARGET_EXISTS')
   else:need(row(safe(root,p).read_bytes())==entry['before'],'CAP_BEFORE_HASH')
   changes[p]=raw
 # Rebind all existing source pins against the final batch, including cap/controller changes.
 pinsrel='python/model_production_adapter/runtime/adapter-pins.json';pins=json.loads(changes[pinsrel])
 for p in pins:pins[p]=sha(changes[p]if p in changes else safe(root,p).read_bytes())
 changes[pinsrel]=encode(pins)
 delta,cumulative,after=tables(parent,active,current,changes);authority.update(status='DRAFT_NOT_APPROVED',normalized_gate_sha256=sha(normalize(newgate)),readiness_epoch_controller_patches=delta,cumulative_controller_patches=cumulative)
 # The authority body has no successor freeze/build/final-gate SHA: pin insertion occurs after issuance.
 return {'status':'INACTIVE_BATCH_DERIVATION_NOT_CONSENT_OR_ADMISSION','authority_draft':authority,'preserved_old_authority':{'path':OLD_AUTH,**row(oldraw)},'starting_current_freeze':row(currentraw),'cap_proposal':caprefs,'pending':pending,'exact_current_to_staged':{p:{'before':current.get(p),'after':({'bytes':len(raw)+62,'normalized_sha256':sha(raw)}if p==GATE else row(raw))}for p,raw in sorted(changes.items())},'native_rebuild_required':False},changes
def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--model-stage',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--cap-proposal');a=p.parse_args();root=a.root.resolve();output=a.output if a.output.is_absolute()else root/a.output;need(not output.exists(),'OUTPUT_EXISTS');result,changes=prepare(root,a.model_stage,a.cap_proposal);output.mkdir(parents=True)
 for rel,b in changes.items():q=output/'staged'/rel;q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(b)
 (output/'derivation.json').write_bytes(encode(result));print(json.dumps({'status':result['status'],'changed_files':len(changes),'pending':result['pending']}))
if __name__=='__main__':main()
