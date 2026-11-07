"""Reconcile an already published build without repeating its mutation."""
import hashlib, importlib.util, json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'python'))
import campaign
from actions import run_action
INNER='b48f8369834746a08aa336a32c3a4223'
OUTER='7632b261478b4992bc27245468bcf3b5'
OLD='ad368d561a38fcb5b78212fb6c65758ce329f2f37dd880b74705fe189d1b9504'
NEW='38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a'
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
with campaign.campaign_lock(ROOT):
 terminal=ROOT/f'evidence/actions/{INNER}/terminal.json'
 old=json.loads(terminal.read_bytes())
 assert old['status']=='SUCCEEDED' and old['operation']=='runtime99-native-build-rekey-v4'
 result_path=ROOT/f'evidence/actions/{INNER}/runtime99-native-build-rekey-v4-publication.json'
 assert sha(result_path)=='62f4f1615ab87e47da3304d2525b57888c4c39743cf25948870fe90f8cc0a63d'
 pub=json.loads(result_path.read_bytes())
 assert pub['status']=='RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_PUBLISHED_NOT_DEPLOYED'
 current=ROOT/'evidence/build/manifest.json'
 history=ROOT/f'evidence/build/history/manifest.json.{OLD}.json'
 assert sha(current)==NEW and sha(history)==OLD
 for row in old['outputs']:
  p=ROOT/row['path']; assert p.stat().st_size==row['bytes'] and sha(p)==row['sha256']
 inputs=[]; replacements=[]
 for row in old['inputs']:
  p=Path(row['path'])
  if p==current:
   assert row['sha256']==OLD
   replacements.append({'original_path':str(p),'original_sha256':OLD,'retained_history_path':str(history.relative_to(ROOT))})
   p=history
  assert p.is_file() and sha(p)==row['sha256']
  inputs.append(p)
 assert len(replacements)==1
 outer=ROOT/f'evidence/actions/{OUTER}/terminal.json'
 assert json.loads(outer.read_bytes())['status']=='FAILED'
 assert 'BUILD_GATE_NOT_CURRENT' in (ROOT/f'evidence/actions/{OUTER}/command.stderr.log').read_text()
 gate_path=ROOT/'python/current_native_qualification_transition.py'
 assert sha(gate_path)=='6af83a575fc38bb47f53abc6a83ac253fd58304de969a2f50abf23265140bff6'
 spec=importlib.util.spec_from_file_location('reconcile_v23_source_gate',gate_path)
 gate=importlib.util.module_from_spec(spec);sys.modules[spec.name]=gate;spec.loader.exec_module(gate)
 allocation=json.loads((ROOT/'config/telemetry-allocation-contract-v2.json').read_bytes())
 def validate():
  assert sha(current)==NEW and sha(history)==OLD
  strict=gate.verify(ROOT,allocation)
  assert strict==pub['strict_source_result']
  assert strict['campaign_admission'] is False and strict['deployment_authorized'] is False
  return strict
 def action_body(directory):
  strict=validate()
  out=directory/'published-build-gate-reconciliation.json'
  campaign.atomic_create_json(out,{'schema':'runtime99-published-build-gate-reconciliation-v1',
   'status':'PUBLISHED_BUILD_REVERIFIED_WITH_IMMUTABLE_PREDECESSOR_NOT_REPUBLISHED',
   'successful_publication_action':INNER,'failed_wrapper_action':OUTER,
   'mutable_input_rebindings':replacements,'strict_source_result':strict,
   'canonical_build_sha256':NEW,'historical_build_sha256':OLD,
   'build_republished':False,'campaign_admission':False,'deployment_authorized':False,'query_invoked':False,'reserve_opened':False})
  return {'status':'PUBLISHED_BUILD_REVERIFIED_WITH_IMMUTABLE_PREDECESSOR_NOT_REPUBLISHED','artifact_paths':[current,out]}
 inputs.extend([terminal,result_path,current,history,outer,ROOT/f'evidence/actions/{OUTER}/command.stderr.log',Path(__file__)])
 receipt=run_action(ROOT,'runtime99-build-gate-reconciliation-v1',[sys.executable,str(Path(__file__).resolve())],action_body,
  inputs=sorted(set(inputs)),why='Verify the successful published V23 build and all original inputs, rebinding only the superseded mutable predecessor to its hash-identical retained history; preserve failed wrapper, do not republish.')
 campaign.mark_gate(ROOT,'build',receipt)
 assert campaign.gate_is_current(ROOT,'build')
 print(json.dumps({'status':'BUILD_GATE_CURRENT_AFTER_READ_ONLY_RECONCILIATION','action_id':receipt['action_id'],'build_republished':False,'query_invoked':False}))
