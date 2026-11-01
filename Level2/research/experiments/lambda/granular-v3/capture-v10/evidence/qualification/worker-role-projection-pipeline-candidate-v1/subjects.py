"""Shared exact thin-subject resolver; no native source scan, lock, SDK or writes."""
import hashlib,json
from pathlib import Path
BOUND=None
BOUND_SHA=None
LOGICAL=('python/calibration_epoch_auditor_contract.json','python/output_fixture_contract.py','python/campaign.py','python/calibration_epoch_admission.py','python/presend_resolution.py')
def need(ok,code):
 if not ok:raise ValueError(code)
def checked(root,reference):
 name=Path(reference['path']);need(not name.is_absolute()and '..'not in name.parts,'SUBJECT_REF_CONTAINMENT');path=root/name
 for p in(path,*path.parents):need(not p.is_symlink(),'SUBJECT_REF_SYMLINK')
 need(type(reference['bytes'])is int and 0<=reference['bytes']<=32*1024*1024,'SUBJECT_METADATA_CAP')
 with path.open('rb')as stream:raw=stream.read(reference['bytes']+1)
 need(len(raw)==reference['bytes']and hashlib.sha256(raw).hexdigest()==reference['sha256'],'SUBJECT_BYTES_CHANGED');return raw

def configure_bound(name,expected):
 global BOUND,BOUND_SHA
 need(isinstance(expected,str)and len(expected)==64,'EXACT_BOUND_SHA_REQUIRED');p=Path(name);need(not p.is_absolute()and '..'not in p.parts and p.is_relative_to('evidence/qualification/worker-role-projection-bound-contexts'),'EXACT_BOUND_NAMESPACE');BOUND=name;BOUND_SHA=expected

def load_bound(root):
 need(BOUND is not None,'EXACT_BOUND_REQUIRED')
 root=Path(root).resolve();path=root/BOUND
 for p in(path,*path.parents):need(not p.is_symlink(),'SUBJECT_REF_SYMLINK')
 with path.open('rb')as stream:raw=stream.read(1024*1024+1)
 need(len(raw)<=1024*1024 and hashlib.sha256(raw).hexdigest()==BOUND_SHA,'BOUND_PLAN_CHANGED');value=json.loads(raw)
 need(value['output_directory']==str(Path(BOUND).parent/'proof'),'EXACT_PROOF_OUTPUT_DIRECTORY')
 for reference in value['tool_refs'].values():checked(root,reference)
 value['bound_plan_sha256']=BOUND_SHA;return value
def resolve_candidate_subject(root,plan):
 root=Path(root).resolve();inventory_ref=plan['bundle_inventory_ref'];inventory=json.loads(checked(root,inventory_ref));composition_name=str(Path(inventory_ref['path']).parent/'composition.json');matches=[r for r in inventory['files']if r['path']==composition_name];need(len(matches)==1,'FROZEN_COMPOSITION_REF_REQUIRED');composition=json.loads(checked(root,matches[0]));result={}
 for logical in LOGICAL:
  declared=[row['candidate_ref']for row in composition['source_files']if row['active_path']==logical];bound=[row['candidate_ref']for row in plan['candidate_source_rows']if row['expected_active_path']==logical];need(len(declared)==len(bound)==1 and declared[0]==bound[0],'THIN_SOURCE_COMPOSITION_JOIN');checked(root,bound[0]);result[logical]=root/bound[0]['path']
 return result
