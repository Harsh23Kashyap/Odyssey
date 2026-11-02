"""Prepare an isolated cargo-lambda probe build input and exact command; never executes the build."""
from __future__ import annotations
import hashlib,json,os,shutil
from pathlib import Path
import prepare
ROOT=prepare.ROOT;HERE=prepare.OUT;PACKAGE='supplemental-current-warm-protocol-probe'
CARGO_LAMBDA=ROOT/'tools/cargo-lambda-v1.9.2/cargo-lambda';ZIG=ROOT/'tools/zig/0.14.1/ziglang';PROBE_LOCK=HERE/'source/Cargo.lock'

def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()

def prepare_build(output):
 output=Path(output)
 if output.exists() or output.is_symlink():raise FileExistsError('BUILD_INPUT_OUTPUT_MUST_BE_NEW')
 plan=prepare.make_plan();source=HERE/'source/warm_protocol_probe.rs';cargo=HERE/'source/Cargo.toml'
 if not CARGO_LAMBDA.is_file() or not ZIG.is_dir():raise FileNotFoundError('PINNED_CARGO_LAMBDA_OR_ZIG_MISSING')
 output.mkdir(parents=True)
 proj=output/'probe';(proj/'src').mkdir(parents=True)
 main=source.read_text()
 for old,real in (('../../../source/src/worker_chunk_ipc.rs',ROOT/'src/worker_chunk_ipc.rs'),('../../../source/src/bin/worker_remote_trace.rs',ROOT/'src/bin/worker_remote_trace.rs')):
  if old not in main:raise ValueError('PROBE_MODULE_BINDING_MISSING:'+old)
  main=main.replace(old,str(real))
 (proj/'src/main.rs').write_text(main)
 crate_paths={name:ROOT/'crates'/name for name in ('granular-trace','telemetry-fixed-heap','telemetry-shared-ring')}
 manifest='''[package]\nname = "supplemental-current-warm-protocol-probe"\nversion = "0.1.0"\nedition = "2021"\npublish = false\n\n[[bin]]\nname = "supplemental-current-warm-protocol-probe"\npath = "src/main.rs"\n\n[dependencies]\nanyhow = "1"\ngranular-trace = { path = %s }\nlibc = "=0.2.189"\nserde = { version = "1", features = ["derive"] }\nserde_json = { version = "1", features = ["arbitrary_precision", "raw_value"] }\nsha2 = "0.10"\ntelemetry-fixed-heap = { path = %s }\ntelemetry-shared-ring = { path = %s }\n''' % tuple(json.dumps(str(crate_paths[n])) for n in ('granular-trace','telemetry-fixed-heap','telemetry-shared-ring'))
 (proj/'Cargo.toml').write_text(manifest)
 shutil.copyfile(PROBE_LOCK,proj/'Cargo.lock')
 lambda_dir=output/'lambda';target=output/'target'
 cmd=['env','CARGO_BUILD_JOBS=1',f'CARGO_TARGET_DIR={target}',f'PATH={CARGO_LAMBDA.parent}:{ZIG}:/Users/harshkashyap/.cargo/bin:/opt/homebrew/bin:/usr/bin:/bin',str(CARGO_LAMBDA),'lambda','build','--release','--locked','--offline','--manifest-path',str(proj/'Cargo.toml'),'--bin',PACKAGE,'--x86-64','--output-format','Binary','--lambda-dir',str(lambda_dir),'--compiler','zig','--jobs','1']
 recipe={'status':'PROBE_BUILD_INPUT_PREPARED_NOT_BUILT','source_freeze_sha256':plan['source_freeze']['sha256'],'build_manifest_sha256':plan['build_manifest']['sha256'],'source_sha256':sha(source),'prepared_main_sha256':sha(proj/'src/main.rs'),'cargo_lock_sha256':sha(proj/'Cargo.lock'),'command':cmd,'output_binary':str(lambda_dir/PACKAGE/'bootstrap'),'build_executed':False,'vm_started':False,'cloud_access':False}
 for p in (proj/'Cargo.toml',proj/'src/main.rs',proj/'Cargo.lock'):
  recipe.setdefault('prepared_inputs',[]).append({'path':str(p.relative_to(output)),'bytes':p.stat().st_size,'sha256':sha(p)})
 with (output/'prepared-build.json').open('x') as f:json.dump(recipe,f,indent=2,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
 return recipe

def main():
 output=HERE/'build-input-current-v1';recipe=prepare_build(output);print(json.dumps({'status':recipe['status'],'command':recipe['command'],'receipt':str((output/'prepared-build.json').relative_to(ROOT))},sort_keys=True))
if __name__=='__main__':main()
