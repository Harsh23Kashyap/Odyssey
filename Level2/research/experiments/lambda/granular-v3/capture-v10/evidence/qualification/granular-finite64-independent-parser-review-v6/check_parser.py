import ast,hashlib,importlib.util,json,sys,tempfile
from pathlib import Path
R=Path(__file__).resolve().parents[3];Q=R/'evidence/qualification';C=Q/'granular-complete-controller-model-successor-v6'
h=lambda b:hashlib.sha256(b).hexdigest()
def checked(ref):
 b=(R/ref['path']).read_bytes();assert len(b)==ref['bytes']and h(b)==ref['sha256'];return b
review=Q/'granular-finite64-source-review-v6/source-compatibility-review.json';pointer=review.with_name('review-pointer.staged.json');doc=json.loads(review.read_bytes());point=json.loads(pointer.read_bytes());assert h(review.read_bytes())=='2aad8c5dc27f73226761c19c0ae929d2f572c96f424df18f89dfead8fc83458f';assert h(pointer.read_bytes())=='fecb4c0787b131e741f4c288bc700cc01e5407419843d6abfe365c2c9484f5f7';checked(point['review_ref'])
comp=json.loads((C/'composition.json').read_bytes());rows={x['active_path']:x for x in comp['source_files']};contract=checked(rows['python/calibration_epoch_auditor_contract.json']['candidate_ref']);assert len(doc['managed_source_hashes'])==64 and doc['managed_source_hashes']==json.loads(contract)['managed_source_hashes'];assert len(doc['controller_only_dependency_refs'])==11 and doc['controller_only_dependency_refs']==comp['controller_only_dependency_refs']
for n,digest in doc['managed_source_hashes'].items():assert h(checked(rows[n]['candidate_ref']))==digest
for ref in [doc['source_inventory_ref'],doc['candidate_contract_ref'],doc['prior_review_pointer_ref'],*doc['independent_review_refs'],*doc['controller_only_dependency_refs']]:checked(ref)
protected=[R/'python/calibration_epoch_auditor_contract.json',R/'python/calibration_epoch_auditor_review.json'];before=[h(x.read_bytes())for x in protected];sys.path.insert(0,str(R/'python'))
def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
ad=load('candidate64admission',R/rows['python/calibration_epoch_admission.py']['candidate_ref']['path']);helper=load('candidate64presend',R/rows['python/presend_resolution.py']['candidate_ref']['path'])
with tempfile.TemporaryDirectory()as name:
 root=Path(name).resolve();(root/'python').mkdir();cp=root/'python/calibration_epoch_auditor_contract.json';pp=root/'python/calibration_epoch_auditor_review.json';rp=root/point['review_ref']['path'];rp.parent.mkdir(parents=True);rp.write_bytes(review.read_bytes());cp.write_bytes(contract);pp.write_bytes(pointer.read_bytes());assert ad.review_dependency_paths(root,refresh=True)==frozenset({point['review_ref']['path']})
 for target,original in [(rp,review.read_bytes()),(cp,contract),(pp,pointer.read_bytes())]:
  target.write_bytes(original+b' ' if target!=pp else json.dumps({'review_ref':dict(point['review_ref'],sha256='0'*64)}).encode())
  try:ad.review_dependency_paths(root,refresh=True)
  except ValueError:pass
  else:raise AssertionError('metadata tamper accepted')
  target.write_bytes(original)
 for ref in doc['controller_only_dependency_refs']:
  f=root/ref['path'];f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(checked(ref))
 assert set(helper.dependency_paths(root))=={x['path']for x in doc['controller_only_dependency_refs']};assert len(helper.source_paths(root))==11
 for ref in [doc['controller_only_dependency_refs'][0],next(x for x in doc['controller_only_dependency_refs']if 'archived-historical-source' in x['path'])]:
  f=root/ref['path'];original=f.read_bytes();f.write_bytes(original+b' ')
  try:helper.source_paths(root)
  except ValueError:pass
  else:raise AssertionError('historical/source tamper accepted')
  f.write_bytes(original)
 helper.DEPENDENCY_REFS=[*helper.DEPENDENCY_REFS,{'path':'evidence/qualification/extra','bytes':1,'sha256':'0'*64}]
 try:helper.source_paths(root)
 except (ValueError,FileNotFoundError):pass
 else:raise AssertionError('extra dependency accepted')
assert before==[h(x.read_bytes())for x in protected]
print('PASS_ACTUAL_DEPENDENCY_PARSER_64HASHES_11REFS_METADATA_AND_HISTORICAL_TAMPER_REFUSAL')
