"""Pure source-authority seam: no proof executed, files/SDK/install untouched."""
import sys,json,copy
from pathlib import Path
from unittest.mock import patch
R=Path.cwd();H=R/'evidence/qualification/worker-role-projection-pipeline-candidate-v1';sys.path.insert(0,str(H))
import install_context,projection
composition=json.loads((H/'composition.json').read_bytes());rows=[{'expected_active_path':x['active_path'],'candidate_ref':x['candidate_ref']}for x in composition['source_files']];changed=[{'target':x['active_path'],'before_ref':x['before_ref'],'after_ref':x['candidate_ref']}for x in composition['source_files']if x['before_ref']['sha256']!=x['candidate_ref']['sha256']]
plan={'candidate_source_rows':rows,'changed_source_rows':changed,'baseline_pointer_ref':composition['baseline_pointer_ref'],'genuine_pointer_ref':{'path':'synthetic-pointer','bytes':0,'sha256':'0'*64}}
worker=next(x for x in changed if x['target']=='python/worker_roles.py');proven=next(x['candidate_ref']for x in rows if x['expected_active_path']==worker['target']);worker['after_ref']={'path':'unreviewed-worker.py','bytes':1,'sha256':'f'*64}
# Descriptor verification is deliberately a seam: demonstrates missing independent
# crossjoin in actual authority(), NOT a forged real ActionReceipt/equality claim.
with patch.object(install_context,'configure_bound'),patch.object(install_context,'load_bound',return_value=plan),patch.object(install_context,'checked',return_value=b'{"action_terminal_ref":{}}'),patch.object(install_context.run_proof,'descriptor',return_value={'action_terminal_ref':{}}):
 _,operations=install_context.authority(R,'synthetic','0'*64,{})
chosen=next(x['after_candidate_ref']for x in operations if x['target']=='python/worker_roles.py');assert chosen!=proven
print(json.dumps({'reviewed_projection_candidate_ref':proven,'installer_operation_after_ref':chosen,'authority_accepted_unjoined_ref':True,'descriptor_validation_mocked':True,'actual_proof_or_install':False},indent=2))
