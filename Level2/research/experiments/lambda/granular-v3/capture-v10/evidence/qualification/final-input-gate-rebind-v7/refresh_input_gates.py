"""Offline historical input-proof rebind. Inspect default; --apply is root-owned."""
from pathlib import Path
import argparse,json,sys,hashlib
ROOT=Path(__file__).resolve().parents[3];HERE=Path(__file__).resolve().parent
PINS=HERE/'rebind-pins-v7.json';INDEX=HERE/'preserved-input-proof-index-v7.json'
EXPECTED_PINS='ab4a05ca092bd60c4380413d5fd70c157c5b2e7759f274571454fe3e03decc2c';EXPECTED_INDEX='347758cd5f382ca559134cb1a0b5cdd7493b6c7a02664c49cd62313b41537130'
sys.path.insert(0,str(ROOT/'python'))
from actions import digest,run_action
from campaign import configuration,campaign_lock,mark_gate,require_gate,telemetry_resource_contract,require_telemetry_allocation_qualification
from input_archive import verify_archived_remote_inputs,verify_archived_remote_inputs_full

def checked(path,expected):
 p=Path(path)
 if p.is_symlink() or not p.is_file() or digest(p)!=expected:raise ValueError('REBIND_PIN_CHANGED:'+str(p))
 return p

def validate():
 checked(PINS,EXPECTED_PINS);checked(INDEX,EXPECTED_INDEX)
 pins=json.loads(PINS.read_bytes());candidate=json.loads(INDEX.read_bytes())
 if pins['status']!='PREPARED_READ_ONLY_PINS_NOT_GATE_REBIND':raise ValueError('PIN_STATUS')
 for rel,sha in pins['input_and_gate_files'].items():checked(ROOT/rel,sha)
 previous=candidate['prior_v6_index'];old=json.loads(checked(ROOT/previous['path'],previous['sha256']).read_bytes())
 rows=candidate['preserved_full_get_proofs']
 if rows!=old['preserved_full_get_proofs'] or len(rows)!=32 or sum(r['object_bytes'] for r in rows)!=6932308562:raise ValueError('HISTORICAL_PROOFS_NOT_VERBATIM')
 if candidate['claims']!={'fresh_full_get_performed':False,'fresh_head_performed':False,'full_get_receipt_count':32,'historical_full_get_total_bytes':6932308562,'new_input_bytes_downloaded':False,'preserved_only_from_v6':True}:raise ValueError('FALSE_FRESH_OBSERVATION_CLAIM')
 for row in rows:
  receipt=json.loads(checked(ROOT/row['path'],row['sha256']).read_bytes())
  if receipt.get('verification')!='DOWNLOADED_FULL_OBJECT_SHA256' or receipt.get('bytes')!=row['object_bytes'] or receipt.get('expected_sha256')!=row['object_sha256'] or receipt.get('key')!=row['remote_key'] or receipt.get('scale_factor')!=row['identity']['scale_factor'] or receipt.get('table')!=row['identity']['table']:raise ValueError('HISTORICAL_RECEIPT_CONTENT_CHANGED')
 if candidate['prior_gate_receipts']!=pins['prior_gates']:raise ValueError('PRIOR_GATES_CHANGED')
 for row in pins['prior_gates']:
  gate=json.loads((ROOT/row['gate_path']).read_bytes());terminal=json.loads((ROOT/row['terminal_path']).read_bytes())
  if gate.get('name')!=row['name'] or gate.get('receipt_path')!=row['terminal_path'] or gate.get('receipt_sha256')!=row['terminal_sha256'] or terminal.get('status')!='SUCCEEDED':raise ValueError('PRIOR_GATE_NOT_SUCCESSFUL')
 new=pins['new_identity'];build=json.loads((ROOT/'evidence/build/manifest.json').read_bytes());canonical=json.loads((ROOT/'evidence/qualification/telemetry-allocation-x86.json').read_bytes())
 if (build.get('source_freeze_sha256')!=new['freeze'] or canonical.get('source_freeze_sha256')!=new['freeze'] or canonical.get('build_manifest_sha256')!=new['build'] or canonical.get('outcome')!='PASS' or canonical.get('qualification_stage')!='LOCAL_PINNED_X86_READINESS' or canonical.get('main_campaign_admitted') is not False or canonical.get('worker_package_sha256')!=build.get('package_sha256') or canonical.get('telemetry_layer_sha256')!=build.get('telemetry_layer_sha256')):raise ValueError('CURRENT_FREEZE_BUILD_QUALIFICATION_BINDING_CHANGED')
 if candidate['current_freeze']['sha256']!=new['freeze'] or candidate['current_build']['sha256']!=new['build'] or candidate['current_canonical_qualification']['sha256']!=new['canonical'] or candidate['current_sidecar']['sha256']!=new['sidecar']:raise ValueError('CANDIDATE_IDENTITY_CHANGED')
 cfg=configuration(ROOT);full=verify_archived_remote_inputs_full(ROOT,cfg);heads=verify_archived_remote_inputs(ROOT,cfg)
 if full.get('files')!=32 or full.get('bytes')!=6932308562 or heads.get('files')!=32:raise ValueError('ARCHIVED_INPUT_POPULATION_CHANGED')
 return pins,candidate,cfg,{'full':{key:full[key] for key in ('status','files','bytes','full_read_archive_sha256')},'heads':{key:heads[key] for key in ('status','files','head_archive_sha256')}}

def apply(selected):
 with campaign_lock(ROOT):
  pins,candidate,cfg,details=validate()
  if (ROOT/'evidence/control/stop-resumed.json').exists():raise ValueError('RESUME_ACK_PRESENT')
  telemetry_resource_contract(cfg,ROOT)
  contract=cfg['telemetry_allocation_contract'];checked(ROOT/contract['path'],contract['sha256'])
  require_telemetry_allocation_qualification(ROOT,json.loads((ROOT/contract['path']).read_bytes()))
  inputs=[Path(__file__).resolve(),PINS,INDEX]+[ROOT/p for p in pins['input_and_gate_files'] if not p.startswith('evidence/gates/')]+[ROOT/r['path'] for r in candidate['preserved_full_get_proofs']]
  result={}
  for name in selected:
   fn=verify_archived_remote_inputs_full if name=='inputs' else verify_archived_remote_inputs
   receipt=run_action(ROOT,name,[sys.executable,str(Path(__file__).resolve()),'--apply',name],lambda _directory,fn=fn:fn(ROOT,cfg),inputs=inputs,why='Rebind immutable historical input full-read/HEAD evidence to V13 source/build/qualification. Local validation only; no fresh S3 observation or download.')
   mark_gate(ROOT,name,receipt);require_gate(ROOT,name)
   result[name]={'action_id':receipt['action_id'],'terminal_path':str((ROOT/'evidence/actions'/receipt['action_id']/'terminal.json').relative_to(ROOT))}
  return result

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--apply',choices=('inputs','input-heads','both'));a=ap.parse_args()
 if a.apply:
  gates=apply(('inputs','input-heads') if a.apply=='both' else (a.apply,));result={'status':'INPUT_GATES_REBOUND_TO_CURRENT_FREEZE_BUILD','gates':gates}
 else:
  pins,candidate,cfg,details=validate();result={'status':'READ_ONLY_PREFLIGHT_PASSED','apply_ready':True,'details':details,'candidate_index_sha256':digest(INDEX)}
 result.update(historical_full_get_receipts=32,historical_full_get_bytes=6932308562,fresh_head_performed=False,fresh_full_get_performed=False,new_input_bytes_downloaded=False)
 print(json.dumps(result,sort_keys=True))
if __name__=='__main__':main()
