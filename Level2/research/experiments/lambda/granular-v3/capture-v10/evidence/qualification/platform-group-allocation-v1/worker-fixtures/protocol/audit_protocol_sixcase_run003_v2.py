#!/usr/bin/env python3
"""Independent bounded audit for the current six-case protocol archive."""
import argparse,hashlib,json,os,tarfile
from pathlib import Path,PurePosixPath

ROOT=Path(__file__).resolve().parents[5]
BASE=ROOT/'evidence/qualification/platform-group-allocation-v1/worker-fixtures/protocol'
OLD_CANDIDATE=ROOT/'evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/protocol-sixcase-v1/candidate-run001'


OUT=BASE/'run003-independent-audit-work-v2'
REPORT=BASE/'audit-report-run003-v2.json'
EXPECTED_CASES=('normal-single-round','warm-two-rounds','tiny-q6-query','collector-sink-failure','trace-cap-failure')
EXPECTED_CANDIDATE_MANIFEST_SHA256='b6d571d6e935fedc9bbb4b9158dcb408c5e27f3f57e0efd4885bb1779d277217'
EXPECTED_FREEZE_SHA256='8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3'
EXPECTED_BUILD_MANIFEST_SHA256='058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976'
EXPECTED_PROBE_IDENTITY_SHA256='ab97987e00869336d43a043108d061652ed1cda46869136bf219e90464b8f857'
EXPECTED_CANONICAL_BUILD_ACTION_ID='03ebeba75d084672aa2d8708528c9261'
EXPECTED_PROBE_BUILD_ACTION_ID='99b56859b0b6426ba838a334f8f9097b'
EXPECTED_REUSE_PROOF_SHA256='c58100b2ae636c64c18c75251853800710c0a94ed9414f575153f6fcf63ed67b'
EXPECTED_PROBE_ACTION_SHA256='d7e7291757b079be8a957e1cd25d31b22d0c79b45f5e4cf6aaa23b90c8a2b7fa'
EXPECTED_CURRENT_BUILD_ACTION_SHA256='dc5d2cb513f0f8e02c9580448f0c43582032e1a28f5f121e8c3e52e1d03f87ea'
EXPECTED_OLD_PROBE_FREEZE_SHA256='4b8ed54372a49ae885e5f874b388a488590bc465dba52b5cf0f8b6abb6b1c6f0'
EXPECTED_OLD_PROBE_BUILD_SHA256='7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a'
EXPECTED_PROBE_TOOLCHAIN_SHA256='f220ef2cc2482f98621dc9f1fe2987ffef5cd075a1b8340ea38db6e424d4f258'
EXPECTED_PROBE_BUILD_SCRIPT_SHA256='16bea4cb2256e5b75dd09a8ebdd35d3172b2164b75156da0b6b297398370ba51'
EXPECTED_OLD_CANONICAL_ACTION_SHA256='f074354c63bfa0a43c8a653a29c27b48ef9eb9357a3dbd0bf7621b67c3331856'
MAX_ARCHIVE_BYTES=128*1024*1024
MAX_MEMBER_COUNT=20000
MAX_MEMBER_BYTES=80*1024*1024
MAX_TOTAL_MEMBER_BYTES=256*1024*1024

def probe_compile_input(row):
 path=row.get('path') if isinstance(row,dict) else None
 return (isinstance(path,str) and (
  path in {'Cargo.toml','Cargo.lock','build.rs'} or path.startswith('.cargo/')
  or (path.startswith('src/') and path.endswith('.rs') and path!='src/bin/telemetry_extension.rs')
  or (path.startswith('crates/') and path.endswith(('.rs','.c','Cargo.toml','Cargo.lock')))
  or path.startswith('vendor/')))

def prove_probe_reuse(current_freeze,binary_id,proof):
 old_freeze=OLD_CANDIDATE/'identities/source-freeze.json'
 current=json.loads(current_freeze.read_text()); old=json.loads(old_freeze.read_text())
 old_rows=old.get('artifacts'); current_rows=current.get('artifacts')
 require(isinstance(old_rows,list) and isinstance(current_rows,list),'probe reuse freeze rows missing')
 def projection(rows):
  return {r['path']:{'bytes':r.get('bytes'),'sha256':r.get('sha256')} for r in rows if probe_compile_input(r)}
 a,b=projection(old_rows),projection(current_rows)
 require(len(a)==24380 and a.keys()==b.keys(),'probe reuse source path set differs')
 require(all(a[p]==b[p] for p in a),'probe reuse source hash mismatch')
 require(sha(old_freeze)==EXPECTED_OLD_PROBE_FREEZE_SHA256,'historical probe freeze identity mismatch')
 require(binary_id.get('source_freeze_sha256')==EXPECTED_OLD_PROBE_FREEZE_SHA256
         and binary_id.get('canonical_build_manifest_sha256')==EXPECTED_OLD_PROBE_BUILD_SHA256,
         'probe identity has wrong historical build binding')
 require(proof.get('status')=='INPUT_EQUIVALENCE_PROVED_FOR_REUSE_ONLY'
         and proof.get('historical_probe_freeze_sha256')==EXPECTED_OLD_PROBE_FREEZE_SHA256
         and proof.get('historical_probe_build_manifest_sha256')==EXPECTED_OLD_PROBE_BUILD_SHA256
         and proof.get('current_source_freeze_sha256')==EXPECTED_FREEZE_SHA256
         and proof.get('current_canonical_build_manifest_sha256')==EXPECTED_BUILD_MANIFEST_SHA256
         and proof.get('rust_compile_input_count')==len(a)
         and proof.get('rust_compile_inputs_old_and_current_sha256_equal') is True
         and proof.get('probe_execution')=='NOT_RUN','candidate probe reuse proof claims mismatch')
 require(proof.get('toolchain_manifest_sha256_equal')==EXPECTED_PROBE_TOOLCHAIN_SHA256
         and binary_id.get('pinned_toolchain_manifest_sha256')==EXPECTED_PROBE_TOOLCHAIN_SHA256,
         'probe toolchain identity mismatch')
 return len(a)

def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def ident(p):
 require(not p.is_symlink() and p.is_file(),'expected regular non-symlink file: '+str(p))
 return {'bytes':p.stat().st_size,'sha256':sha(p)}
def read(p):return json.loads(p.read_text())
def require(condition,message):
 if not condition:raise SystemExit(message)
def main():
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--archive',type=Path,required=True)
 parser.add_argument('--archive-sha256',required=True)
 parser.add_argument('--archive-bytes',type=int,required=True)
 parser.add_argument('--receipt',type=Path,required=True)
 parser.add_argument('--receipt-sha256',required=True)
 args=parser.parse_args()
 global ARCH,RECEIPT
 require(not args.archive.is_symlink() and not args.receipt.is_symlink(),'archive or receipt path is a symlink')
 ARCH=args.archive.resolve(strict=True); RECEIPT=args.receipt.resolve(strict=True)
 require(ARCH.parent== (BASE/'run003-output').resolve(strict=True),'archive is outside the reviewed run output directory')
 require(ARCH.name.startswith('remote-platform-group-protocol-v1-') and ARCH.name.endswith('.tar.gz'),
         'archive filename is outside current protocol run namespace')
 require(ARCH.stat().st_size<=MAX_ARCHIVE_BYTES,'archive exceeds compressed size bound')
 require(RECEIPT==ARCH.with_name(ARCH.name.removesuffix('.tar.gz')+'.receipt.json'),'receipt is not the archive sibling receipt')
 archive_expected=args.archive_sha256
 require(ident(ARCH)=={'bytes':args.archive_bytes,'sha256':archive_expected},'archive hash/size mismatch')
 require(sha(RECEIPT)==args.receipt_sha256,'archive receipt hash mismatch')
 receipt=read(RECEIPT)
 require(receipt.get('archive_sha256')==archive_expected and receipt.get('archive_bytes')==ARCH.stat().st_size,'receipt archive identity mismatch')
 require(receipt.get('archive')==ARCH.name and receipt.get('run_id')==ARCH.name.removesuffix('.tar.gz'),'receipt filename/run identity mismatch')
 require(not REPORT.exists(),'report already exists; preserve history')
 if (receipt.get('status')!='RESULTS_ARCHIVED' or receipt.get('guest_exit_code')!=0
     or receipt.get('admission_eligible') is not False
     or receipt.get('classification')!='LOCAL_PROTOCOL_INTEGRATION_ONLY_NOT_ADMISSION'):
  raise SystemExit('archive receipt is not successful scoped component-only evidence')
 if OUT.exists():
  raise SystemExit('extraction directory exists; preserve history')
 else:
  OUT.mkdir(mode=0o700);raw=OUT/'raw';raw.mkdir(mode=0o700)
  with tarfile.open(ARCH,'r:gz') as tf:
   members=tf.getmembers()
   if len(members)>MAX_MEMBER_COUNT or any(m.size>MAX_MEMBER_BYTES for m in members if m.isfile()) or sum(m.size for m in members if m.isfile())>MAX_TOTAL_MEMBER_BYTES:raise SystemExit('archive exceeds safety bounds')
   require(len({m.name for m in members})==len(members),'duplicate archive member')
   canonical_names=set()
   for m in members:
    p=PurePosixPath(m.name)
    canonical=p.as_posix()
    if ('\\' in m.name or p.is_absolute() or '..' in p.parts
        or not (m.isfile() or m.isdir()) or canonical in canonical_names):raise SystemExit('unsafe/duplicate archive member '+m.name)
    canonical_names.add(canonical)
   tf.extractall(raw,members=members,filter='data')
 with tarfile.open(ARCH,'r:gz') as tf: archive_members=tf.getmembers()
 require(sum(m.size for m in archive_members if m.isfile())==receipt.get('raw_results_bytes'),
         'archive regular-file byte total differs from guest result-byte receipt')
 raw_files=sorted(p for p in raw.rglob('*') if p.is_file())
 inventory=[{'path':p.relative_to(raw).as_posix(),**ident(p)} for p in raw_files]
 require((raw/'guest-exit-code.txt').read_text().strip()=='0','archived guest exit code is not zero')
 checksum_manifest=raw/'artifact-hashes.tsv'; expected_artifacts={}
 for line in checksum_manifest.read_text().splitlines():
  parts=line.split('  ',1);require(len(parts)==2,'malformed guest artifact hash inventory')
  digest,relative=parts
  relative=relative.removeprefix('/var/lib/edinburgh-platform-group-protocol-v1/results/').removeprefix('./')
  p=PurePosixPath(relative)
  require(not p.is_absolute() and '..' not in p.parts and '\\' not in relative,'unsafe guest inventory path')
  require(relative not in expected_artifacts,'duplicate guest inventory path')
  expected_artifacts[relative]=digest
 actual_artifacts={p.relative_to(raw).as_posix() for p in raw_files if p.name!='artifact-hashes.tsv'}
 require(set(expected_artifacts)==actual_artifacts,'archive file inventory differs from guest exit inventory')
 for relative,digest in expected_artifacts.items():require(sha(raw/relative)==digest,'guest artifact hash mismatch '+relative)
 summary=read(raw/'protocol-suite-summary.json'); candidate=BASE/'candidate-run003'
 manifest=read(candidate/'candidate-manifest.json'); frozen=read(candidate/'identities/fixture-source-freeze-manifest.json')
 require(sha(candidate/'candidate-manifest.json')==EXPECTED_CANDIDATE_MANIFEST_SHA256,'candidate manifest is not the reviewed current candidate')
 require(manifest.get('source_freeze_sha256')==EXPECTED_FREEZE_SHA256 and manifest.get('canonical_build_manifest_sha256')==EXPECTED_BUILD_MANIFEST_SHA256,'candidate freeze/build binding differs from reviewed identities')
 require(sha(candidate/'identities/x86-buffer-repair-probe-binary-identity.json')==EXPECTED_PROBE_IDENTITY_SHA256,'probe identity file hash differs from reviewed current identity')
 selected=read(candidate/'identities/selected-files.sha256.json'); binary_id=read(candidate/'identities/x86-buffer-repair-probe-binary-identity.json')
 canonical_action=candidate/'identities/canonical-build-action.json'; probe_action=candidate/'identities/probe-build-action.json'
 source_freeze=ROOT/'evidence/source/freeze.json'; build_manifest=ROOT/'evidence/build/manifest.json'
 require(sha(source_freeze)==manifest['source_freeze_sha256'],'current source freeze differs from fixture identity')
 require(sha(build_manifest)==manifest['canonical_build_manifest_sha256'],'current canonical build manifest differs from fixture identity')
 require(sha(canonical_action)==manifest['canonical_build_action_sha256']==EXPECTED_CURRENT_BUILD_ACTION_SHA256,'embedded canonical build action hash mismatch')
 ca=read(canonical_action); require(ca.get('action_id')==EXPECTED_CANONICAL_BUILD_ACTION_ID,'canonical action id differs from reviewed current build')
 require(ca.get('status')=='SUCCEEDED' and ca.get('result',{}).get('status')=='BUILT_NOT_DEPLOYED','canonical build receipt is not successful local build')
 build_terminal=ROOT/'evidence/actions'/ca['action_id']/'terminal.json'
 require(build_terminal.is_file() and sha(build_terminal)==sha(canonical_action),'canonical action copy differs from durable action record')
 pa=read(probe_action); require(pa.get('action_id')==EXPECTED_PROBE_BUILD_ACTION_ID,'probe build action id differs from reviewed current build')
 probe_terminal=ROOT/'evidence/actions'/pa['action_id']/'terminal.json'
 require(probe_terminal.is_file() and sha(probe_terminal)==sha(probe_action)==EXPECTED_PROBE_ACTION_SHA256 and pa.get('status')=='SUCCEEDED','probe build action identity/status mismatch')
 require(pa.get('operation')=='build-current-x86-protocol-probes' and pa.get('exit_code')==0
         and pa.get('result',{}).get('status')=='BUILT_NOT_RUN_NOT_RUNTIME_QUALIFIED',
         'historical probe build was not successful identity-only evidence')
 def require_action_hash(rows, suffix, checksum, label):
  matches=[r for r in rows if isinstance(r,dict) and isinstance(r.get('path'),str)
           and (r['path']==suffix or r['path'].endswith('/'+suffix))]
  require(len(matches)==1 and matches[0].get('sha256')==checksum,label+' action input identity mismatch')
 require_action_hash(pa.get('inputs',[]),'build_current_protocol_probes.py',EXPECTED_PROBE_BUILD_SCRIPT_SHA256,'probe script')
 require_action_hash(pa.get('inputs',[]),'evidence/source/freeze.json',EXPECTED_OLD_PROBE_FREEZE_SHA256,'historical freeze')
 require_action_hash(pa.get('inputs',[]),'evidence/build/manifest.json',EXPECTED_OLD_PROBE_BUILD_SHA256,'historical canonical manifest')
 require_action_hash(pa.get('inputs',[]),'config/build-toolchain.json',EXPECTED_PROBE_TOOLCHAIN_SHA256,'toolchain')
 require_action_hash(pa.get('inputs',[]),'evidence/actions/ad4680ad1d6d4178a51b59045710f3d0/terminal.json',EXPECTED_OLD_CANONICAL_ACTION_SHA256,'historical canonical action')
 require(pa.get('result',{}).get('source_freeze_sha256')==EXPECTED_OLD_PROBE_FREEZE_SHA256
         and pa.get('result',{}).get('canonical_build_manifest_sha256')==EXPECTED_OLD_PROBE_BUILD_SHA256,
         'probe build action result source/build binding mismatch')
 require(manifest.get('probe_identity_sha256')==EXPECTED_PROBE_IDENTITY_SHA256,'candidate manifest probe identity pin mismatch')
 proof_path=candidate/'identities/probe-reuse-input-equivalence-v1.json'; proof=read(proof_path)
 require(sha(proof_path)==EXPECTED_REUSE_PROOF_SHA256 and manifest.get('probe_reuse_proof_sha256')==EXPECTED_REUSE_PROOF_SHA256,
         'probe reuse proof identity mismatch')
 source_freeze=ROOT/'evidence/source/freeze.json'
 compared_probe_inputs=prove_probe_reuse(source_freeze,binary_id,proof)
 commands=binary_id.get('probe_build_commands',[])
 expected_probe_targets={'remote-trace-probe','remote-query-probe','runtime-response-probe'}
 targets={Path(row.get('log_path','')).name.removesuffix('.build.log') for row in commands if isinstance(row,dict)}
 require(targets==expected_probe_targets,'historical probe build command target set mismatch')
 for row in commands:
  argv=row.get('argv',[])
  require(row.get('exit_code')==0 and all(flag in argv for flag in ('--release','--locked','--offline','--x86-64')),
          'historical probe build was not locked offline x86 release')
 require(binary_id.get('status')=='BUILT_NOT_RUN_NOT_RUNTIME_QUALIFIED'
         and binary_id.get('execution_and_runtime_status')=='NOT_RUN',
         'probe identity receipt claims execution/runtime qualification')
 require(frozen.get('source_freeze_sha256')==manifest['source_freeze_sha256'],'candidate source manifest freeze mismatch')
 # Verify the complete candidate manifest and the source snapshot against their listed hashes.
 listed={x['path']:x for x in manifest['files']}; actual={p.relative_to(candidate).as_posix():p for p in candidate.rglob('*') if p.is_file() and p.name!='candidate-manifest.json'}
 require(set(listed)==set(actual),'candidate file set differs from manifest')
 for rel,row in listed.items(): require(ident(actual[rel])=={'bytes':row['bytes'],'sha256':row['sha256']},'candidate file hash mismatch '+rel)
 frozen_files={x['path']:x for x in frozen['files']}; source_root=candidate/'source'
 for rel,row in frozen_files.items():
  p=source_root/rel; require(p.is_file() and ident(p)=={'bytes':row['bytes'],'sha256':row['sha256']},'frozen source byte mismatch '+rel)
 require(selected['source_freeze_manifest_sha256']==manifest['source_freeze_sha256'] and selected['canonical_build_manifest_sha256']==manifest['canonical_build_manifest_sha256'],'selected package identity manifest mismatch')
 # Match all six runtime copies to candidate binaries and canonical build artifacts.
 binary_hashes=manifest['binaries']; binary_paths={
  'bootstrap':candidate/'binaries/bootstrap','remote_query_probe':candidate/'binaries/remote_query_probe',
  'remote_trace_probe':candidate/'binaries/remote_trace_probe','runtime_response_probe':candidate/'binaries/runtime_response_probe',
  'telemetry-extension':candidate/'binaries/telemetry-extension','telemetry-limit-launcher':candidate/'binaries/telemetry-limit-launcher'}
 for name,p in binary_paths.items():require(sha(p)==binary_hashes[name],'candidate binary hash mismatch '+name)
 canonical=read(build_manifest)
 canonical_hashes={'bootstrap':canonical['bootstrap_sha256'],'telemetry-extension':canonical['extension_sha256'],'telemetry-limit-launcher':canonical['launcher_sha256']}
 for name,expected_hash in canonical_hashes.items():require(binary_hashes[name]==expected_hash,'canonical binary mismatch '+name)
 for name,row in binary_id['probe_binaries'].items():require(ident(ROOT/row['path'])=={'bytes':row['bytes'],'sha256':row['sha256']},'probe binary changed '+name)
 # Each scenario report is checked against the frozen source snapshot and exact binaries.
 cases={}; all_puts=0; all_objects=0
 source_hashes={k:v['sha256'] for k,v in frozen_files.items()}
 for case in EXPECTED_CASES:
  folder=raw/'cases'/case; d=read(folder/'report.json'); idx=d['trace_index_before_runtime_done']; late=d['late_receipt']
  require(d.get('complete') is True and d.get('error') is None and d.get('probe_exit_code')==0 and d.get('extension_exit_code')==0,'scenario harness/process failed '+case)
  require(d.get('used_real_aws_credentials') is False and 'mock TLS S3' in d.get('s3_endpoint_scope',''),'scenario used unexpected S3 scope '+case)
  require(d.get('fixture_sha256')==source_hashes.get('python/remote_trace_protocol_fixture.py'),'scenario fixture source identity mismatch '+case)
  for sf in d.get('source_snapshots',[]):require(source_hashes.get(sf['path'])==sf['sha256'],'scenario source snapshot differs from frozen source '+case+':'+sf['path'])
  expected_probe='remote_query_probe' if case=='tiny-q6-query' else 'remote_trace_probe'
  require(d.get('probe_sha256')==binary_hashes[expected_probe],'scenario probe identity mismatch '+case)
  require(d.get('extension_sha256')==binary_hashes['telemetry-limit-launcher'],'scenario launcher identity mismatch '+case)
  for nm,snap in d.get('binary_snapshots',{}).items():
   expected=binary_hashes['telemetry-limit-launcher'] if nm=='telemetry_extension' else binary_hashes[expected_probe]
   require(snap.get('sha256')==expected,'runtime binary snapshot mismatch '+case+':'+nm)
  if case in ('normal-single-round','warm-two-rounds','tiny-q6-query'):
   require(late.get('status')=='COMPLETE' and late.get('final_workspace_cleanup') is True,'late helper receipt incomplete '+case)
  else:
   require(late.get('status')=='INCOMPLETE' and late.get('final_workspace_cleanup') is False,'injected failure did not remain explicitly incomplete '+case)
  # Verify each raw local mock-S3 body against the event SHA/length and late artifact manifest.
  events=d.get('s3_events',[]); seen_paths=set(); puts={}
  for e in events:
   require(e.get('method')=='PUT' and e.get('status')==200,'unexpected or failed S3 event '+case)
   rel=e.get('body_path','').removeprefix('/output/')
   require(rel.startswith(case+'/uploaded-objects/') and '..' not in PurePosixPath(rel).parts,'unsafe object path '+case)
   p=raw/'cases'/rel; require(p.is_file() and ident(p)=={'bytes':e.get('bytes'),'sha256':e.get('sha256')},'S3 body SHA/length mismatch '+case)
   seen_paths.add(rel); puts[e['key']]=e
  actual_paths={p.relative_to(raw/'cases').as_posix() for p in (folder/'uploaded-objects').glob('*.body')}
  require(actual_paths==seen_paths,'uploaded body inventory differs from event receipt '+case)
  verified=d.get('verified_uploaded_artifacts',{})
  for key,item in verified.items():
   ev=puts.get(key); require(ev and ev['bytes']==item['bytes'] and ev['sha256']==item['sha256'],'verified artifact not backed by matching PUT '+case)
  for artifact in late.get('artifacts',[]):
   ev=puts.get(artifact['key']); require(ev and ev['bytes']==artifact['bytes'] and ev['sha256']==artifact['sha256'],'late receipt artifact differs from PUT '+case)
  require(late.get('trace_complete')==idx.get('complete'),'late helper trace completion differs from recorded index '+case)
  # Verify the worker's fixed heap report independently for every scenario. These
  # fixtures exercise trace paths; only tiny-q6-query runs a query.
  w=d.get('worker_before_runtime_done',{})
  heap=w.get('heap',{})
  require(heap.get('capacity_bytes')==16*1024*1024 and heap.get('denied_allocations')==0,
          'worker fixed-heap/zero-denial assertion failed '+case)
  # Evaluate positive and intentionally injected negative scenarios separately.
  if case in ('normal-single-round','warm-two-rounds'):
   require(idx.get('complete') is True and d.get('fault_case') is None and d.get('workspace_removed_after_receipt') is True,'normal trace scenario not clean '+case)
  if case=='normal-single-round':require(d.get('requested_rounds')==1,'normal round count mismatch')
  if case=='warm-two-rounds':
   rounds=d.get('sequential_rounds',[])
   require(d.get('requested_rounds')==2 and len(rounds)==2 and d.get('worker_identity_same_across_rounds') is True and d.get('helper_pid_same_across_rounds') is True and d.get('sampler_clock_domains_distinct') is True,'warm reuse assertions failed')
   require(rounds[0].get('worker_pid')==rounds[1].get('worker_pid') and rounds[0].get('worker_start_ticks')==rounds[1].get('worker_start_ticks'),'worker identity differs across warm rounds')
  if case=='tiny-q6-query':
   require(idx.get('complete') is True and w.get('query_success') is True and w.get('correctness_success') is True and w.get('input_verification_success') is True and w.get('failure') is None,'tiny Q6 positive assertion failure')
  if case=='collector-sink-failure':
   uploads=idx.get('sink_uploads',[])
   require(d.get('fault_case')=='collector_sink_failure' and idx.get('complete') is False and 'TRACE_SINK_FAILED' in idx.get('failure_reasons',[]) and any(u.get('outcome')=='SINK_FAILED' and u.get('error')=='FAULT_INJECTED_COLLECTOR_SINK_FAILURE' for u in uploads),'expected collector sink failure was not observed')
   require(d.get('worker_before_runtime_done',{}).get('expected_incomplete_observed') is True,'worker did not observe injected incomplete collector state')
  if case=='trace-cap-failure':
   require(d.get('fault_case')=='trace_cap' and idx.get('complete') is False and 'TRACE_STORAGE_CAP_EXCEEDED' in idx.get('failure_reasons',[]) and idx.get('attempted_events',0)>idx.get('written_events',0),'expected trace cap failure was not observed')
  cases[case]={'complete':d['complete'],'fault_case':d.get('fault_case'),'requested_rounds':d.get('requested_rounds'),
   'trace_complete':idx.get('complete'),'failure_reasons':idx.get('failure_reasons'),'attempted_events':idx.get('attempted_events'),
   'written_events':idx.get('written_events'),'worker_identity_same_across_rounds':d.get('worker_identity_same_across_rounds'),
   'helper_pid_same_across_rounds':d.get('helper_pid_same_across_rounds'),'sampler_clock_domains_distinct':d.get('sampler_clock_domains_distinct'),
   'query_assertions':{k:d.get('worker_before_runtime_done',{}).get(k) for k in ('query_success','correctness_success','input_verification_success','input_rows','expected_revenue')},
   'worker_heap':{k:d.get('worker_before_runtime_done',{}).get('heap',{}).get(k) for k in ('capacity_bytes','denied_allocations')},
   'late_helper':{'status':late.get('status'),'trace_complete':late.get('trace_complete'),'final_workspace_cleanup':late.get('final_workspace_cleanup'),'retained_chunk_count':late.get('retained_chunk_count'),'errors':late.get('errors')},
   'put_count':len(events),'verified_artifact_count':len(verified)}
  all_puts+=len(events);all_objects+=len(actual_paths)
 # Runtime serialization owns two response writes and polls again; it is not process-memory qualification.
 rr=read(raw/'cases/runtime-response/receipt.json')
 require(rr.get('status')=='SUCCEEDED' and rr.get('errors')==[] and rr.get('poll_count')==3,'runtime response serialization fixture failed')
 reqs=rr.get('runtime_requests',[])
 require(len(reqs)==5 and [x.get('method') for x in reqs]==['GET','POST','GET','POST','GET'],'runtime protocol request order mismatch')
 require(reqs[1].get('bytes')==65567 and reqs[1].get('error_type') is None and reqs[3].get('bytes')==262262 and reqs[3].get('error_type')=='unhandled','runtime response bytes/error semantics mismatch')
 require(rr.get('binary',{}).get('sha256')==binary_hashes['runtime_response_probe'],'runtime response probe identity mismatch')
 runtime_case={'status':rr['status'],'poll_count':rr['poll_count'],'request_sequence':[{'method':x['method'],'path':x['path'],'bytes':x.get('bytes'),'error_type':x.get('error_type'),'sha256':x.get('sha256')} for x in reqs],
  'response_ownership':rr['probe'],'scope':rr['scope']}
 summary_names={x['case'] for x in summary.get('cases',[])}
 require(summary_names==set(EXPECTED_CASES)|{'runtime-response-serialization'},'protocol summary case set mismatch')
 require(summary.get('status')=='RAW_CASE_SUMMARY_NOT_QUALIFICATION' and summary.get('admission_eligible') is False and summary.get('combined_64_mib_qualified') is False,'suite summary overstates qualification')
 prep_path=BASE/'run003-work/preparation-receipt.json'
 guard_path=BASE/'run003-work/host-guard-platform-group-protocol-v1.json'
 prep=read(prep_path);guard=read(guard_path)
 require((raw/'preparation-receipt.json').read_bytes()==prep_path.read_bytes(),'archived preparation differs from durable receipt')
 require(sha(raw/'candidate-manifest.json')==EXPECTED_CANDIDATE_MANIFEST_SHA256,'archived candidate manifest differs from reviewed candidate')
 wrapper=prep['qemu_wrapper'];guard_script=prep['host_guard'];qmp=prep['qmp_path_file']
 for ref in (wrapper,guard_script,qmp):
  require(ident(Path(ref['path']))=={'bytes':ref['bytes'],'sha256':ref['sha256']},'durable preparation dependency changed')
 launch=prep['launch_command']
 require(ident(Path(launch['path']))=={'bytes':launch['bytes'],'sha256':launch['sha256']},'durable launch command changed')
 require(prep.get('status')=='PREPARED_NOT_LAUNCHED' and prep.get('vm_launched') is False and prep.get('docker_started') is False,
         'prepared receipt misstates its prelaunch state')
 require(Path(prep.get('output_share','')).resolve()==(BASE/'run003-output').resolve()
         and Path(prep['candidate']['path']).resolve()==candidate.resolve()
         and prep['candidate'].get('manifest_sha256')==EXPECTED_CANDIDATE_MANIFEST_SHA256,
         'preparation receipt does not bind run003 output and candidate')
 require(prep.get('guest_limits',{}).get('network')=='none','guest preparation is not explicitly no-network')
 wrapper_text=Path(wrapper['path']).read_text()
 launch_text=Path(launch['path']).read_text()
 guest_script=candidate/'guest_remote_protocol_suite.sh'; guest_text=guest_script.read_text()
 require('-nic none' in wrapper_text,'QEMU wrapper does not disable networking')
 require('--phase platform-group-protocol-v1' in launch_text and wrapper['path'] in launch_text,
         'guarded launch command differs from prepared identities')
 require('--network=none' in guest_text and '--pull=never' in guest_text,
         'guest Docker command is not network-isolated and image-pull-disabled')
 require('trap finish EXIT' in guest_text and 'touch "$STATE/test-done"' in guest_text
         and 'systemctl poweroff' in guest_text,'guest shutdown/cleanup trap is missing')
 require(guard.get('status')=='PROCESS_EXITED' and guard.get('process_exit_code')==0
         and guard.get('process_reaped') is True and guard.get('termination_actions')==[],
         'guard did not exit/reap cleanly without forced termination')
 require(guard.get('phase')=='platform-group-protocol-v1' and guard.get('command_argv')==[wrapper['path']],
         'guard invocation differs from prepared wrapper')
 require(Path(guard.get('qmp_path_file','')).resolve()==Path(qmp['path']).resolve(),'guard QMP pointer differs from preparation')
 require(prep['candidate']['manifest_sha256']==EXPECTED_CANDIDATE_MANIFEST_SHA256,'preparation candidate hash mismatch')
 receipt['sha256']=sha(RECEIPT)
 report={'schema_version':1,'audit_tool':{'path':str(Path(__file__).resolve()),'sha256':sha(Path(__file__).resolve())},'scope':'INDEPENDENT_LOCAL_PROTOCOL_COMPONENT_AUDIT_ONLY_NOT_COMBINED_64_MIB_QUALIFICATION_AWS_OR_CAMPAIGN_OUTCOMES',
  'archive':{'identity':ident(ARCH),'receipt':receipt,'member_count':len(archive_members),'regular_member_bytes':sum(m.size for m in archive_members if m.isfile()),'extracted_file_count':len(inventory),'inventory_sha256':hashlib.sha256(json.dumps(inventory,separators=(',',':'),sort_keys=True).encode()).hexdigest()},
  'identities':{'source_freeze_sha256':manifest['source_freeze_sha256'],'canonical_build_manifest_sha256':manifest['canonical_build_manifest_sha256'],
   'canonical_build_action_id':ca['action_id'],'canonical_build_action_sha256':sha(canonical_action),'probe_build_action_id':pa['action_id'],'probe_build_action_sha256':sha(probe_action),
   'historical_probe_source_freeze_sha256':binary_id.get('source_freeze_sha256'),'historical_probe_build_manifest_sha256':binary_id.get('canonical_build_manifest_sha256'),
   'probe_reuse_proof_sha256':sha(proof_path),'probe_compile_inputs_identical_across_freezes':compared_probe_inputs,
   'candidate_manifest_sha256':sha(candidate/'candidate-manifest.json'),'candidate_manifest_file_count':len(listed),'frozen_source_file_count':len(frozen_files),
   'binary_sha256':binary_hashes,'canonical_artifact_sha256':canonical_hashes,'probe_artifact_sha256':{k:v['sha256'] for k,v in binary_id['probe_binaries'].items()}},
  'durable_run':{'preparation_receipt_sha256':sha(prep_path),'host_guard_receipt_sha256':sha(guard_path),'guard_status':guard['status'],'guard_exit_code':guard['process_exit_code'],'process_reaped':guard['process_reaped'],'termination_actions':guard.get('termination_actions'),'guest_exit_code':0,'guest_shutdown_trap_observed':True,'qemu_network_disabled':True,'container_network_disabled':True,'probe_execution_scope':'local no-NIC QEMU and isolated containers only'},'scenario_results':cases,'runtime_response_serialization':runtime_case,'s3_mock_body_audit':{'put_events':all_puts,'body_files_verified':all_objects},
  'suite_summary':summary,'result':'PASS_COMPONENTS_ONLY','interpretation':'Only tiny Q6 executes and checks query input/correctness; the normal, warm-reuse, sink-failure, and trace-cap cases exercise trace behavior and assert zero denied worker-heap allocations. All six protocol scenarios were independently checked against raw reports, preserved mock S3 bodies, frozen source/build identities, and candidate binaries. The package/runtime remains unqualified for combined 64 MiB admission.'}
 fd=os.open(REPORT,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,'w',encoding='utf-8') as f:
  f.write(json.dumps(report,indent=2,sort_keys=True)+'\n');f.flush();os.fsync(f.fileno())
 print(json.dumps({'result':report['result'],'report':str(REPORT),'archive_sha256':archive_expected,'member_count':len(archive_members),'extracted_files':len(inventory),'scenario_names':sorted(cases),'put_events':all_puts,'verified_s3_bodies':all_objects,'runtime_poll_count':rr['poll_count'],'combined_64_mib_qualified':False},sort_keys=True))
if __name__=='__main__':main()
