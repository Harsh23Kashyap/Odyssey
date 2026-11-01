"""Actual finite candidate parser checks; produces no review/approval or gate."""
import argparse,importlib.util,json,sys,tempfile
from pathlib import Path
from bind import ROOT,HERE,checked,ref,need,REVIEW_STATUS

def check(root,review_ref,pointer_ref):
 root=Path(root).resolve()
 from subjects import COMPOSITION_SHA
 import hashlib
 raw=(HERE/'composition.json').read_bytes();need(hashlib.sha256(raw).hexdigest()==COMPOSITION_SHA,'EXACT_FROZEN_COMPOSITION_REQUIRED');comp=json.loads(raw);rows={x['active_path']:x for x in comp['source_files']};contract_raw=checked(root,rows['python/calibration_epoch_auditor_contract.json']['candidate_ref']);contract=json.loads(contract_raw);review=json.loads(checked(root,review_ref));pointer=json.loads(checked(root,pointer_ref));inventory_ref=ref(root,str((HERE/'inventory.json').relative_to(root)))
 need(review.get('status')==REVIEW_STATUS and review.get('source_contract_ref')==dict(rows['python/calibration_epoch_auditor_contract.json']['candidate_ref'],path='python/calibration_epoch_auditor_contract.json'),'ACTUAL_REVIEW_CONTRACT_JOIN')
 need(pointer=={'review_ref':review_ref}and review.get('source_inventory_ref')==inventory_ref,'ACTUAL_POINTER_INVENTORY_JOIN')
 need(len(contract['managed_source_hashes'])==64 and review.get('managed_source_hashes')==contract['managed_source_hashes']and review.get('controller_only_dependency_refs')==comp['controller_only_dependency_refs'],'ACTUAL_FULL_REVIEW_SUBJECTS')
 for name,h in contract['managed_source_hashes'].items():need(ref(root,rows[name]['candidate_ref']['path'])==rows[name]['candidate_ref']and rows[name]['candidate_ref']['sha256']==h,'ACTUAL_CANDIDATE_64_BYTES')
 sys.path.insert(0,str(root/'python'))
 def load(name,path):
  s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
 admission=load('finite_candidate_admission_parser',root/rows['python/calibration_epoch_admission.py']['candidate_ref']['path']);presend=load('finite_candidate_presend_parser',root/rows['python/presend_resolution.py']['candidate_ref']['path'])
 with tempfile.TemporaryDirectory()as temporary:
  temp=Path(temporary).resolve();(temp/'python').mkdir();cp=temp/'python/calibration_epoch_auditor_contract.json';pp=temp/'python/calibration_epoch_auditor_review.json';rp=temp/review_ref['path'];rp.parent.mkdir(parents=True);cp.write_bytes(contract_raw);pp.write_bytes(checked(root,pointer_ref));rp.write_bytes(checked(root,review_ref))
  need(admission.review_dependency_paths(temp,refresh=True)==frozenset({review_ref['path']}),'ACTUAL_FINITE_REVIEW_PARSER')
  for target in (cp,pp,rp):
   original=target.read_bytes();target.write_bytes(original+b' 'if target!=pp else b'{"review_ref":{}}')
   try:admission.review_dependency_paths(temp,refresh=True)
   except (ValueError,KeyError):pass
   else:raise ValueError('ACTUAL_METADATA_TAMPER_ACCEPTED')
   target.write_bytes(original)
  for reference in comp['controller_only_dependency_refs']:
   f=temp/reference['path'];f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(checked(root,reference))
  need(presend.dependency_paths(temp)==frozenset(r['path']for r in comp['controller_only_dependency_refs'])and len(presend.source_paths(temp))==11,'ACTUAL_ELEVEN_PROOF_DEPENDENCIES')
 return {'status':'PARSER_CHECKS_PASSED_NOT_REVIEW','candidate_inventory_ref':inventory_ref,'contract_sha256':rows['python/calibration_epoch_auditor_contract.json']['candidate_ref']['sha256'],'review_ref':review_ref,'pointer_ref':pointer_ref,'native_proof_or_admission':False}
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',required=True,type=Path);p.add_argument('--review-ref',required=True,type=Path);p.add_argument('--pointer-ref',required=True,type=Path);a=p.parse_args();root=a.root.resolve();print(json.dumps(check(root,json.loads((root/a.review_ref).read_bytes()),json.loads((root/a.pointer_ref).read_bytes())),sort_keys=True,indent=2))
