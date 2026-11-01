"""Prepare finite review SUBJECT only; never issues GO, pointer, proof or gate."""
import argparse,json,os
from pathlib import Path
from bind import ROOT,HERE,need,ref,checked,path,canonical,sha

def prepare(root,inventory_sha,independent_refs,output):
 root=Path(root).resolve();inventory_ref=ref(root,str((HERE/'inventory.json').relative_to(root)));need(inventory_ref['sha256']==inventory_sha,'EXACT_REVIEWED_TOOL_INVENTORY_REQUIRED')
 inventory=json.loads(checked(root,inventory_ref))
 for reference in inventory['files']:checked(root,reference)
 composition=json.loads((HERE/'composition.json').read_bytes());contract_ref=next(x['candidate_ref']for x in composition['source_files']if x['active_path']=='python/calibration_epoch_auditor_contract.json');contract=json.loads(checked(root,contract_ref));need(len(contract['managed_source_hashes'])==64,'EXACT_64_SUBJECTS')
 for row in composition['source_files']:checked(root,row['before_ref']);checked(root,row['candidate_ref'])
 need(isinstance(independent_refs,list)and bool(independent_refs),'ACTUAL_SOURCE_REVIEW_REFS_REQUIRED')
 for reference in independent_refs:checked(root,reference)
 value={'status':'PROPOSED_FINITE64_SOURCE_REVIEW_SUBJECT_NOT_APPROVED','source_contract_ref':dict(contract_ref,path='python/calibration_epoch_auditor_contract.json'),'source_inventory_ref':inventory_ref,'candidate_contract_ref':contract_ref,'managed_source_hashes':contract['managed_source_hashes'],'controller_only_dependency_refs':composition['controller_only_dependency_refs'],'prior_review_pointer_ref':composition['baseline_pointer_ref'],'prior_review_ref':composition['historical_review_ref'],'independent_review_refs':independent_refs,'source_payload_changes':composition['changed_paths'],'source_payload_operations':6,'operations_with_future_pointer':7,'baseline_source_freeze_ref':composition['baseline_source_freeze_ref'],'baseline_build_ref':composition['baseline_build_ref'],'native_equality_proven':False,'cloud_admission':False}
 target=path(root,output);need(Path(output).is_relative_to('evidence/qualification/worker-role-timing-platform-review-subjects')and not target.exists(),'EXCLUSIVE_REVIEW_SUBJECT_NAMESPACE');target.parent.mkdir(parents=True,exist_ok=True)
 with target.open('xb')as f:f.write(canonical(value));f.flush();os.fsync(f.fileno())
 return ref(root,output)
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',required=True,type=Path);p.add_argument('--inventory-sha256',required=True);p.add_argument('--independent-ref',action='append',required=True,type=Path);p.add_argument('--output',required=True);a=p.parse_args();root=a.root.resolve();refs=[json.loads(path(root,str(name)).read_bytes())for name in a.independent_ref];print(json.dumps(prepare(root,a.inventory_sha256,refs,a.output),sort_keys=True,indent=2))
