#!/usr/bin/env python3
"""Record the completed diagnostic-only x86_64 ELF build; never execute it."""
from __future__ import annotations
import hashlib, json, platform, subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[4]
HERE=Path(__file__).resolve().parent
OUT=HERE/'build-receipt-v1.json'
ACTION='bd07d7369cda4a1b93906117cc6e0a2e'
BINARY=HERE/'build-output/lambda/telemetry-allocator-diagnostic/bootstrap'
INPUTS=[
 'evidence/source/freeze.json','evidence/build/manifest.json','Cargo.toml','Cargo.lock',
 'src/bin/telemetry_extension.rs','src/bin/telemetry_process_limit.rs','src/bin/remote_trace_session.rs',
 'src/worker_chunk_ipc.rs','crates/granular-trace/src/lib.rs','crates/telemetry-shared-ring/src/lib.rs',
 'evidence/qualification/platform-group-allocation-v1/allocator-diagnostic/Cargo.toml',
 'evidence/qualification/platform-group-allocation-v1/allocator-diagnostic/Cargo.lock',
 'evidence/qualification/platform-group-allocation-v1/allocator-diagnostic/src/main.rs',
 'tools/cargo-lambda-v1.9.2/cargo-lambda','tools/zig/0.14.1/ziglang/zig',
]
def sha(p:Path)->str:return hashlib.sha256(p.read_bytes()).hexdigest()
def run(*argv):return subprocess.run(argv,cwd=ROOT,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,check=True).stdout.strip()
def main():
 if OUT.exists() or OUT.is_symlink(): raise SystemExit('BUILD_RECEIPT_ALREADY_EXISTS')
 action=json.loads((ROOT/'evidence/actions'/ACTION/'command-exit.json').read_text())
 if action.get('exit_code')!=0: raise SystemExit('BUILD_ACTION_NOT_SUCCESSFUL')
 if not BINARY.is_file() or BINARY.is_symlink(): raise SystemExit('DIAGNOSTIC_ELF_MISSING')
 items=[]
 for rel in INPUTS:
  p=ROOT/rel
  if not p.is_file() or p.is_symlink(): raise SystemExit('INPUT_MISSING_OR_SYMLINK:'+rel)
  items.append({'path':rel,'bytes':p.stat().st_size,'sha256':sha(p)})
 freeze=ROOT/'evidence/source/freeze.json'; manifest=ROOT/'evidence/build/manifest.json'
 receipt={
  'schema_version':1,'status':'DIAGNOSTIC_X86_64_BUILD_SUCCEEDED_UNEXECUTED',
  'classification':'UNQUALIFIED_LOCAL_ALLOCATOR_STACK_DIAGNOSTIC_ONLY',
  'source_freeze_sha256':sha(freeze),'canonical_build_manifest_sha256':sha(manifest),
  'build_action_id':ACTION,'build_command':action['argv'],'build_exit_code':action['exit_code'],
  'build_stdout_sha256':action['stdout_sha256'],'build_stderr_sha256':action['stderr_sha256'],
  'build_offline':True,'runtime_execution_performed':False,'cloud_invocation_performed':False,
  'canonical_artifact_modified':False,'limits_changed':False,
  'rustc_version':run('rustc','--version','--verbose'), 'cargo_version':run('cargo','--version'),
  'zig_version':run(str(ROOT/'tools/zig/0.14.1/ziglang/zig'),'version'),
  'host_platform':platform.platform(),
  'binary':{'path':str(BINARY.relative_to(ROOT)),'bytes':BINARY.stat().st_size,'sha256':sha(BINARY),'file':run('file',str(BINARY))},
  'inputs':items,
 }
 data=(json.dumps(receipt,indent=2,sort_keys=True)+'\n').encode()
 with OUT.open('xb') as f: f.write(data); f.flush()
 print(json.dumps({'status':receipt['status'],'path':str(OUT.relative_to(ROOT)),'sha256':hashlib.sha256(data).hexdigest(),'binary_sha256':receipt['binary']['sha256']},sort_keys=True))
if __name__=='__main__':main()
