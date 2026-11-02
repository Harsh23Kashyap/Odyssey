#!/usr/bin/env python3
"""Prepare, but never execute, a content-bound offline build of probe source v2."""
from __future__ import annotations
import argparse,hashlib,json,os,shutil,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
V1=HERE.parent/'repaired-instrument-warm-protocol-v1'
sys.path.insert(0,str(V1))
import prepare_guest as binding
ROOT=binding.ROOT
PACKAGE='supplemental-current-warm-protocol-probe'
CARGO_LAMBDA=ROOT/'tools/cargo-lambda-v1.9.2/cargo-lambda'
ZIG=ROOT/'tools/zig/0.14.1/ziglang'
def sha(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def prepare(output):
 output=Path(output)
 if output.exists() or output.is_symlink():raise FileExistsError('V2_BUILD_INPUT_MUST_BE_NEW')
 plan=binding.build_plan()
 probe=HERE/'source/warm_protocol_probe.rs'
 if not CARGO_LAMBDA.is_file() or not ZIG.is_dir():raise FileNotFoundError('PINNED_CARGO_LAMBDA_OR_ZIG_MISSING')
 freeze={r['path']:r for r in json.loads((ROOT/'evidence/source/freeze.json').read_text())['artifacts']}
 main=probe.read_text()
 for rel in ('src/worker_chunk_ipc.rs','src/bin/worker_remote_trace.rs'):
  row=freeze.get(rel);src=ROOT/rel
  if row is None or sha(src)!=row['sha256']:raise ValueError('CURRENT_FROZEN_MODULE_MISMATCH:'+rel)
  old=('../../../source/src/worker_chunk_ipc.rs' if rel.endswith('worker_chunk_ipc.rs')
       else '../../../source/src/bin/worker_remote_trace.rs')
  if old not in main:raise ValueError('PROBE_MODULE_BINDING_MISSING:'+old)
  main=main.replace(old,str(src))
 output.mkdir(parents=True)
 proj=output/'probe';(proj/'src').mkdir(parents=True)
 (proj/'src/main.rs').write_text(main)
 crates={n:ROOT/'crates'/n for n in ('granular-trace','telemetry-fixed-heap','telemetry-shared-ring')}
 manifest='''[package]
name = "supplemental-current-warm-protocol-probe"
version = "0.1.0"
edition = "2021"
publish = false

[[bin]]
name = "supplemental-current-warm-protocol-probe"
path = "src/main.rs"

[dependencies]
anyhow = "1"
granular-trace = { path = %s }
libc = "=0.2.189"
serde = { version = "1", features = ["derive"] }
serde_json = { version = "1", features = ["arbitrary_precision", "raw_value"] }
sha2 = "0.10"
telemetry-fixed-heap = { path = %s }
telemetry-shared-ring = { path = %s }
'''%tuple(json.dumps(str(crates[n])) for n in ('granular-trace','telemetry-fixed-heap','telemetry-shared-ring'))
 (proj/'Cargo.toml').write_text(manifest)
 shutil.copyfile(HERE/'source/Cargo.lock',proj/'Cargo.lock')
 lambda_dir=output/'lambda';target=output/'target'
 cmd=['env','CARGO_BUILD_JOBS=1',f'CARGO_TARGET_DIR={target}',
  f'PATH={CARGO_LAMBDA.parent}:{ZIG}:/Users/harshkashyap/.cargo/bin:/opt/homebrew/bin:/usr/bin:/bin',
  str(CARGO_LAMBDA),'lambda','build','--release','--locked','--offline','--manifest-path',
  str(proj/'Cargo.toml'),'--bin',PACKAGE,'--x86-64','--output-format','Binary',
  '--lambda-dir',str(lambda_dir),'--compiler','zig','--jobs','1']
 inputs=[proj/'Cargo.toml',proj/'Cargo.lock',proj/'src/main.rs']
 receipt={'status':'PROBE_V2_BUILD_INPUT_PREPARED_NOT_BUILT','source_freeze_sha256':binding.EXPECTED['freeze'],
  'build_manifest_sha256':binding.EXPECTED['build'],'probe_source_v2_sha256':sha(probe),
  'prepared_main_sha256':sha(proj/'src/main.rs'),'cargo_lock_sha256':sha(proj/'Cargo.lock'),
  'command':cmd,'output_binary':str(lambda_dir/PACKAGE/'bootstrap'),'build_executed':False,
  'vm_started':False,'cloud_access':False,
  'prepared_inputs':[{'path':str(p.relative_to(output)),'bytes':p.stat().st_size,'sha256':sha(p)} for p in inputs]}
 with (output/'prepared-build.json').open('x') as f:json.dump(receipt,f,indent=2,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
 return receipt
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,default=HERE/'build-input-v2');a=ap.parse_args()
 print(json.dumps(prepare(a.output),sort_keys=True))
if __name__=='__main__':main()
