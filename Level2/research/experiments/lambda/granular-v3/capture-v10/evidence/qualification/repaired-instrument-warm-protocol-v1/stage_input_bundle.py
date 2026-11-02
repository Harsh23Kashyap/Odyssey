#!/usr/bin/env python3
"""Stage the small current-source Linux guest inputs; never stage VM image or boot."""
from __future__ import annotations
import argparse,hashlib,json,os,shutil
from pathlib import Path
import prepare_guest as binding
ROOT=binding.ROOT
def digest(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as f:
  for chunk in iter(lambda:f.read(1048576),b''):h.update(chunk)
 return h.hexdigest()
def manifest_text(value):
 text=json.dumps(value,indent=2,sort_keys=True)+'\n'
 json.loads(text)
 return text
def write_manifest(path,value):
 text=manifest_text(value)
 Path(path).write_text(text)
 return json.loads(Path(path).read_text())
def frozen_source_bundle(root=ROOT):
 freeze=json.loads((Path(root)/'evidence/source/freeze.json').read_text())
 out={}
 for row in freeze['artifacts']:
  rel=row.get('path','')
  if rel.startswith(('python/','src/','crates/')) or rel in ('Cargo.toml','Cargo.lock'):
   out['source-root/'+rel]=(Path(root)/row['archived_path'],row['sha256'])
 return out
def stage(destination):
 destination=Path(destination)
 if destination.exists() or destination.is_symlink():raise ValueError('destination already exists')
 plan=binding.build_plan()
 free=shutil.disk_usage(ROOT).free
 required=51539607552+3*1024**3
 if free<required:raise ValueError('disk preflight below 48 GiB plus 3 GiB')
 paths={
  'probe/bootstrap':ROOT/json.loads(binding.BUILD.read_text())['path'],
  'candidate/telemetry-extension/bootstrap':ROOT/plan['bindings']['helper']['path'],
  'candidate/telemetry-limit-launcher':ROOT/plan['bindings']['launcher']['path'],
  'pressure_fixture.py':ROOT/'evidence/qualification/repaired-instrument-warm-protocol-v1/source/pressure_fixture.py',
  'run_matrix.py':ROOT/'evidence/qualification/repaired-instrument-warm-protocol-v1/run_matrix.py',
  'source/warm_protocol_probe.rs':ROOT/'evidence/qualification/repaired-instrument-warm-protocol-v1/source/warm_protocol_probe.rs',
  'Cargo.toml':ROOT/'evidence/qualification/repaired-instrument-warm-protocol-v1/source/Cargo.toml',
  'Cargo.lock':ROOT/'evidence/qualification/repaired-instrument-warm-protocol-v1/source/Cargo.lock',
  'current-binding-plan-v6.json':ROOT/'evidence/qualification/repaired-instrument-warm-protocol-v1/current-binding-plan-v6.json',
  'verify_input_bundle.py':Path(__file__).with_name('verify_input_bundle.py'),
 }
 expected={
  'probe/bootstrap':binding.EXPECTED['probe'],
  'candidate/telemetry-extension/bootstrap':binding.EXPECTED['helper'],
  'candidate/telemetry-limit-launcher':binding.EXPECTED['launcher'],
  'pressure_fixture.py':None,'run_matrix.py':None,'source/warm_protocol_probe.rs':None,
  'current-binding-plan-v6.json':'27fe9c65843893e945762c65ce7eb40c1f9509525c1d4fb872b0f37507fb0e32',
  'verify_input_bundle.py':'c0fcff9925fce64ee6efeb9b1e55b20d43135673532e0e69bdf6275cca56295c',
 }
 frozen_sources=frozen_source_bundle()
 for target,(source,digest_value) in frozen_sources.items():
  paths[target]=source
  expected[target]=digest_value
 source_files={target.removeprefix('source-root/') for target in frozen_sources}
 python_files={Path(rel).name for rel in source_files if rel.startswith('python/')}
 required_fixture_sources={'Cargo.toml','Cargo.lock','python/exporter_memory_fixture.py',
  'python/telemetry_memory_fixture.py','python/remote_trace_protocol_fixture.py',
  'python/helper_capture.py','python/actions.py','src/bin/telemetry_extension.rs',
  'src/bin/worker_remote_trace.rs','src/worker_chunk_ipc.rs','src/bin/remote_trace_session.rs',
  'src/collector_s3.rs','src/resources.rs','src/s3.rs','src/lib.rs',
  'src/bin/telemetry_extension_main.rs','src/bin/telemetry_process_limit.rs',
  'src/bin/telemetry_limit_launcher.c','src/bin/telemetry_extension_allocator.rs',
  'src/resources/target_process.rs','src/telemetry_allocations.rs',
  'crates/granular-trace/Cargo.toml','crates/granular-trace/src/lib.rs',
  'crates/telemetry-fixed-heap/Cargo.toml','crates/telemetry-fixed-heap/src/lib.rs',
  'crates/telemetry-shared-ring/Cargo.toml','crates/telemetry-shared-ring/src/lib.rs'}
 if not required_fixture_sources.issubset(source_files):raise ValueError('FROZEN_FIXTURE_SOURCE_CLOSURE_INCOMPLETE')
 required_python={'exporter_memory_fixture.py','helper_capture.py','actions.py','telemetry_memory_fixture.py'}
 if not required_python.issubset(python_files):raise ValueError('FROZEN_PYTHON_FIXTURE_CLOSURE_INCOMPLETE')
 fixture_pins=json.loads(binding.PLAN.read_text())['fixture_sources']
 for rel,source in paths.items():
  if source.is_symlink() or not source.is_file():raise ValueError('unsafe or absent input:'+rel)
  actual=digest(source)
  if expected[rel] and actual!=expected[rel]:raise ValueError('pinned source mismatch:'+rel)
  fixture_rel=str(source.relative_to(ROOT))
  if fixture_rel in fixture_pins and actual!=fixture_pins[fixture_rel]:raise ValueError('fixture source changed:'+fixture_rel)
 destination.mkdir(parents=True,mode=0o700)
 rows=[]
 try:
  for rel,source in paths.items():
   target=destination/rel;target.parent.mkdir(parents=True,exist_ok=True)
   if shutil.disk_usage(ROOT).free < required+source.stat().st_size:raise ValueError('staging would consume reserved VM headroom')
   shutil.copyfile(source,target)
   if digest(target)!=digest(source):raise ValueError('copy verification failed:'+rel)
   if rel.endswith('/bootstrap') or rel.endswith('telemetry-limit-launcher'):target.chmod(0o755)
   rows.append({'path':rel,'bytes':target.stat().st_size,'sha256':digest(target)})
  manifest={'status':'INPUT_BUNDLE_STAGED_NOT_RUN','classification':'CURRENT_PROTOCOL_SOURCE_ONLY','files':rows,'source_freeze_sha256':binding.EXPECTED['freeze'],'build_manifest_sha256':binding.EXPECTED['build'],'probe_sha256':binding.EXPECTED['probe'],'helper_sha256':binding.EXPECTED['helper'],'launcher_sha256':binding.EXPECTED['launcher'],'disk_free_before_bytes':free,'disk_preflight_required_bytes':required}
  write_manifest(destination/'input-manifest.json',manifest)
 except BaseException:
  # Keep any partial bytes as evidence; never auto-delete staged input.
  raise
 return manifest
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--destination',type=Path,required=True);a=ap.parse_args()
 print(json.dumps(stage(a.destination),sort_keys=True))
if __name__=='__main__':main()
