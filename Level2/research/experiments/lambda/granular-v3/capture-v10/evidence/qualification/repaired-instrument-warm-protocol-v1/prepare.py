"""Bind a warm20 protocol-pressure preparation plan to current frozen sources; no build or VM launch."""
from __future__ import annotations
import hashlib,json,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'evidence/qualification/repaired-instrument-warm-protocol-v1'
FREEZE=ROOT/'evidence/source/freeze.json'; BUILD=ROOT/'evidence/build/manifest.json'
ARTIFACTS=ROOT/'evidence/build/artifacts/0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039'
EXPECTED_FREEZE='0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039'
EXPECTED_BUILD='0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715'
EXPECTED_HELPER='8fbd1ad2b3e62b2ce728d6b416e423027529eacc7b89f10786154b59305bd1e9'
EXPECTED_LAUNCHER='171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b'
WARM20=ROOT/'evidence/qualification/platform-group-allocation-v1/al2023-analysis'
PROBE_DRIVER=WARM20/'warm20-run011-candidate/supplemental/warm20-probe-source/src/main.rs'
FIXTURE=WARM20/'warm20-durable-round-fixture-v5.py'
EXPORTER=WARM20/'warm20-exporter-fixture-v2.py'

def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def make_plan(root=ROOT):
 root=Path(root).resolve();freeze=root/'evidence/source/freeze.json';build=root/'evidence/build/manifest.json'
 if sha(freeze)!=EXPECTED_FREEZE or sha(build)!=EXPECTED_BUILD:raise ValueError('CURRENT_FREEZE_OR_BUILD_MANIFEST_CHANGED')
 fm=json.loads(freeze.read_text());bm=json.loads(build.read_text())
 if bm.get('source_freeze_sha256')!=EXPECTED_FREEZE or bm.get('extension_sha256')!=EXPECTED_HELPER or bm.get('launcher_sha256')!=EXPECTED_LAUNCHER:raise ValueError('BUILD_MANIFEST_BINDING_MISMATCH')
 artifact_dir=root/'evidence/build/artifacts'/EXPECTED_FREEZE
 helper=artifact_dir/'lambda/telemetry-extension/bootstrap';launcher=artifact_dir/'telemetry-limit-launcher'
 if sha(helper)!=EXPECTED_HELPER or sha(launcher)!=EXPECTED_LAUNCHER:raise ValueError('CURRENT_HELPER_OR_LAUNCHER_HASH_MISMATCH')
 files={r['path']:r for r in fm['artifacts']}
 inputs=[]
 for rel in ('src/bin/remote_trace_session.rs','src/bin/worker_remote_trace.rs','src/worker_chunk_ipc.rs'):
  row=files.get(rel);p=root/rel
  if row is None or not p.is_file() or p.is_symlink() or p.stat().st_size!=row['bytes'] or sha(p)!=row['sha256']:raise ValueError('CURRENT_PROBE_SOURCE_BINDING_MISMATCH:'+rel)
  inputs.append({'path':rel,'bytes':row['bytes'],'sha256':row['sha256'],'freeze_object':row['archived_path']})
 for p in (PROBE_DRIVER,FIXTURE,EXPORTER):
  if not p.is_file() or p.is_symlink():raise ValueError('WARM20_FIXTURE_SOURCE_MISSING:'+str(p))
 # Fixed experimental envelope from the prior warm20 protocol harness.
 fixture_text=FIXTURE.read_text();driver_text=PROBE_DRIVER.read_text();ipc=(root/'src/worker_chunk_ipc.rs').read_text()
 checks={'warm20_driver_max_rounds': 'const MAX_ROUNDS: u32 = 20;' in driver_text,
         'worker_heap_16_mib':'const HEAP_CAP: usize = 16 * 1024 * 1024;' in driver_text,
         'launcher_40_mib':'40ULL * 1024ULL * 1024ULL' in (root/'src/bin/telemetry_limit_launcher.c').read_text(),
         'ipc_chunk_cap_8_mib':'CHUNK_CAP: u64 = 8 * 1024 * 1024' in ipc,
         'fixture_100ms_sampling_interval':'time.sleep(0.1)' in fixture_text,
         'producer_wait_max_100ms':'const PRODUCER_WAIT_MS: u64 = 100;' in (root/'src/bin/worker_remote_trace.rs').read_text(),
         'session_producer_wait_max_100ms':'const MAX_PRODUCER_WAIT_MS: u64 = 100;' in (root/'src/bin/remote_trace_session.rs').read_text()}
 if not all(checks.values()):raise ValueError('WARM20_FIXED_ENVELOPE_CHECK_FAILED:'+repr(checks))
 return {'schema_version':1,'status':'PREPARED_CURRENT_SOURCE_BINDING_ONLY_NOT_BUILT_NOT_LAUNCHED',
  'source_freeze':{'path':'evidence/source/freeze.json','sha256':EXPECTED_FREEZE},
  'build_manifest':{'path':'evidence/build/manifest.json','sha256':EXPECTED_BUILD,'artifact_dir':str(artifact_dir.relative_to(root))},
  'current_binaries':{'helper':{'path':str(helper.relative_to(root)),'sha256':EXPECTED_HELPER,'bytes':helper.stat().st_size},'launcher':{'path':str(launcher.relative_to(root)),'sha256':EXPECTED_LAUNCHER,'bytes':launcher.stat().st_size}},
  'current_probe_sources':inputs,
  'prior_warm20_driver':{'path':str(PROBE_DRIVER.relative_to(root)),'sha256':sha(PROBE_DRIVER),'status':'SOURCE_FIXTURE_ONLY_REQUIRES_REBUILD_AGAINST_CURRENT_FREEZE'},
  'fixture_sources':{str(p.relative_to(root)):sha(p) for p in (FIXTURE,EXPORTER,OUT/'source/pressure_fixture.py',OUT/'source/warm_protocol_probe.rs',OUT/'source/Cargo.toml',OUT/'source/Cargo.lock',OUT/'build_probe.py',OUT/'run_matrix.py')},
  'fixed_envelope':{'worker_heap_bytes':16*1024*1024,'helper_address_space_bytes':40*1024*1024,'remaining_headroom_bytes':8*1024*1024,'total_budget_bytes':64*1024*1024,'worker_ipc_chunk_cap_bytes':8*1024*1024,'fixture_sampling_interval_ms':100,'producer_wait_max_ms':100,'session_producer_wait_max_ms':100,'checks':checks},
  'execution_matrix':[{'trace_mode':'on','warm_rounds':20,'fresh_process_jobs':2},{'trace_mode':'off','warm_rounds':20,'fresh_process_jobs':2}],
  'scenario_jobs':[{'scenario_id':s['id'],'max_runtime_seconds':180+13*s['rounds'],'one_guarded_job_per_scenario':True} for s in __import__('run_matrix').scenarios()],
  'separate_failure_teardown':[{'case':'trace_cap','fresh_process':True,'expected_teardown':'bounded child/helper shutdown and preserved partial evidence'},{'case':'collector_sink_failure','fresh_process':True,'expected_teardown':'bounded child/helper shutdown and preserved partial evidence'}],
  'scope':{'build':False,'vm_boot':False,'cloud':False,'restore_touched':False,'canonical_sources_modified':False,'qualification_claimed':False}}
def main():
 plan=make_plan()
 out=OUT/'current-binding-plan-v6.json'
 with out.open('x') as f:json.dump(plan,f,indent=2,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
 print(json.dumps({'status':plan['status'],'freeze':EXPECTED_FREEZE,'build_manifest':EXPECTED_BUILD,'matrix':plan['execution_matrix'],'output':str(out.relative_to(ROOT))},sort_keys=True))
if __name__=='__main__':main()
