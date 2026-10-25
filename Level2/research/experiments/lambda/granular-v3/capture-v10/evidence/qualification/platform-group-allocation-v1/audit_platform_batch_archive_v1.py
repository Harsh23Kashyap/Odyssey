#!/usr/bin/env python3
"""Read-only independent audit of a guest-archived platform batch fixture run."""
import argparse, hashlib, json, re, shutil, ssl, tarfile, tempfile
from pathlib import Path, PurePosixPath

ROOT=Path(__file__).resolve().parents[3]
HERE=Path(__file__).resolve().parent
EXPECTED={
 'candidate':'',
 'source':'8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3',
 'build':'058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976',
 'helper':'5a6c9f40a8ae6466e74f60515051fe88843dde3ae4acede1b5072a269f6332b2',
 'launcher':'13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb',
 'harness':'4717d5fa6dc8cbf911990947a984a24c4ea7d5e832275bd2a5c938d36df497c0',
 'base':'e3cf68514cc06121c3618376f48635fd0523a0f07adb11b81deb177289628984',
 'image':'python@sha256:2ed6491b93cd49272ee6de2b5a38440c3448360322c089fc23e370722d74179d',
 'allocator':32505856,'rlimit':41943040,
}

def sha(data):return hashlib.sha256(data).hexdigest()
def file_sha(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def read_obj(path,cap=64*1024*1024):
 p=Path(path)
 if p.is_symlink() or not p.is_file() or p.stat().st_size>cap:raise ValueError(f'not a bounded regular file: {p}')
 return json.loads(p.read_bytes())

class Checks:
 def __init__(self):self.rows=[]
 def add(self,name,ok,detail):self.rows.append({'name':name,'status':'PASS' if ok else 'FAIL','detail':detail})
 def missing(self,name,path):self.rows.append({'name':name,'status':'INCOMPLETE','detail':f'missing evidence: {path}'})

def safe_unpack(archive,destination,max_bytes=1024*1024*1024):
 total=0
 with tarfile.open(archive,'r:gz') as tar:
  members=tar.getmembers()
  if not members or len(members)>100000:raise ValueError('archive member count invalid')
  for m in members:
   raw=m.name
   rel=PurePosixPath(raw)
   if rel.is_absolute() or '..' in rel.parts or m.issym() or m.islnk() or not (m.isfile() or m.isdir()):raise ValueError(f'unsafe archive member: {raw}')
   total+=max(m.size,0)
   if total>max_bytes:raise ValueError('archive expanded size exceeds audit bound')
   target=destination.joinpath(*[x for x in rel.parts if x not in ('','.','/')])
   target.resolve().relative_to(destination.resolve())
   if m.isdir():target.mkdir(parents=True,exist_ok=True);continue
   source=tar.extractfile(m)
   if source is None:raise ValueError(f'archive member has no data: {raw}')
   target.parent.mkdir(parents=True,exist_ok=True)
   with target.open('xb') as f:
    while True:
     b=source.read(1024*1024)
     if not b:break
     f.write(b)
   if target.stat().st_size!=m.size:raise ValueError(f'archive size mismatch: {raw}')
 return len(members),total

def main():
 ap=argparse.ArgumentParser(description=__doc__)
 ap.add_argument('--run-label',required=True,choices=('run-006',))
 ap.add_argument('--candidate-root',type=Path,default=HERE/'candidate-run-006')
 ap.add_argument('--candidate-manifest-sha256',required=True)
 ap.add_argument('--work-dir',type=Path,required=True)
 ap.add_argument('--output-share',type=Path,required=True)
 ap.add_argument('--report',type=Path,required=True)
 a=ap.parse_args(); c=Checks(); tempdir=None; cand=a.candidate_root.resolve(strict=True); cm_path=cand/'candidate-manifest.json'
 cm=None
 if cm_path.is_file() and not cm_path.is_symlink():
  cm=read_obj(cm_path)
  c.add('candidate_manifest_sha256',file_sha(cm_path)==a.candidate_manifest_sha256,{'actual':file_sha(cm_path),'expected':a.candidate_manifest_sha256})
  rows=cm.get('files'); inventory=True; errs=[]
  if not isinstance(rows,list) or not rows:inventory=False;errs.append('missing file rows')
  else:
   seen=set()
   for row in rows:
    rel=row.get('path') if isinstance(row,dict) else None
    rp=PurePosixPath(rel) if isinstance(rel,str) else None
    if rp is None or not rel or rp.is_absolute() or '..' in rp.parts or rel in seen:inventory=False;errs.append(f'unsafe/duplicate path {rel!r}');continue
    seen.add(rel);target=cand
    for part in rp.parts:
     target=target/part
     if target.is_symlink():inventory=False;errs.append(f'symlink {rel}');break
    try:
     target=target.resolve(strict=True);target.relative_to(cand)
     if not target.is_file() or target.stat().st_size!=row.get('bytes') or file_sha(target)!=row.get('sha256'):inventory=False;errs.append(f'byte/hash mismatch {rel}')
    except Exception as e:inventory=False;errs.append(f'unreadable {rel}: {e}')
  c.add('candidate_inventory',inventory,errs or f'{len(rows)} rows checked')
  binds={'source_freeze_sha256':EXPECTED['source'],'build_manifest_sha256':EXPECTED['build'],'telemetry_extension_sha256':EXPECTED['helper'],
         'telemetry_limit_launcher_sha256':EXPECTED['launcher'],'derived_harness_sha256':EXPECTED['harness'],'base_harness_sha256':EXPECTED['base']}
  c.add('candidate_scope_and_build_binding',cm.get('candidate_id')=='platform-group-allocation-current-8b178c97-v6' and cm.get('status')=='STAGED_NOT_EXECUTED'
        and cm.get('classification')=='NOT_CANONICAL_NOT_ADMISSION' and cm.get('admission_eligible') is False
        and all(cm.get(k)==v for k,v in binds.items()),{'candidate_id':cm.get('candidate_id'),'admission_eligible':cm.get('admission_eligible'),**{k:cm.get(k) for k in binds}})
 else:c.missing('candidate_manifest',cm_path)

 prep_path=a.work_dir/'preparation-receipt.json'
 try:prep=read_obj(prep_path)
 except Exception as e:prep=None;c.add('preparation_receipt',False,str(e))
 if prep:
  c.add('prepared_run_scope',prep.get('status')=='PREPARED_NOT_LAUNCHED' and prep.get('candidate_manifest_sha256')==a.candidate_manifest_sha256
        and prep.get('vm_launched') is False and prep.get('docker_started') is False and prep.get('guest',{}).get('nic')=='none'
        and prep.get('guest',{}).get('container_image')==EXPECTED['image'] and prep.get('output_share_mode')=='0o777',{'status':prep.get('status'),'candidate':prep.get('candidate_manifest_sha256'),'guest':prep.get('guest'),'output_share_mode':prep.get('output_share_mode')})
  for fld in ('qemu_wrapper','guarded_launch','overlay','seed_iso'):
   row=prep.get(fld,{})
   path=ROOT/row.get('path','')
   if fld=='overlay':
    prepared=prep.get('prepared_files',{}).get(row.get('path'),{})
    ok=bool(row.get('sha256') and prepared.get('sha256')==row.get('sha256') and path.is_file() and not path.is_symlink())
    detail={'path':row.get('path'),'prelaunch_sha256':row.get('sha256'),'prepared_file_sha256':prepared.get('sha256'),
            'postrun_sha256':file_sha(path) if path.is_file() else None,'note':'QEMU writes guest changes into the overlay after launch'}
   else:
    ok=bool(row.get('sha256') and path.is_file() and not path.is_symlink() and file_sha(path)==row.get('sha256'))
    detail={'path':row.get('path'),'sha256':row.get('sha256')}
   c.add(f'{fld}_identity',ok,detail)
  wrapper=ROOT/prep.get('qemu_wrapper',{}).get('path','')
  if wrapper and Path(wrapper).is_file():
   text=Path(wrapper).read_text(errors='replace');c.add('qemu_nic_disabled','-nic none' in text and 'qemu-system-x86_64' in text,{'wrapper':str(wrapper)})
  qmp=a.work_dir/'qmp-path.txt'
  if qmp.is_file():
   q=qmp.read_text();c.add('guard_qmp_path',q.endswith('\n') and q.count('\n')==1 and q.startswith('/tmp/edinburgh-qual-') and q.endswith('.sock\n') and len(q[:-1].encode())<100 and '/../' not in q,{'path':q.strip(),'bytes':len(q[:-1].encode())})
  else:c.missing('guard_qmp_path',qmp)
  seed=a.work_dir/'seed/user-data'
  if seed.is_file():
   s=seed.read_text();c.add('guest_poweroff_recipe','mode: poweroff' in s and 'condition: true' in s and 'timeout: 30' in s,{'path':str(seed)})
  else:c.missing('guest_poweroff_recipe',seed)
  serial=a.work_dir/'serial.log'
  if serial.is_file():
   serial_text=serial.read_text(errors='replace')
   c.add('guest_serial_poweroff_evidence','Power down' in serial_text or 'Power-Off' in serial_text,{'path':str(serial),'tail':serial_text[-2000:]})
  else:c.missing('guest_serial_poweroff_evidence',serial)
 guard_path=a.work_dir/f'host-guard-platform-group-allocation-{a.run_label}.json'
 try:guard=read_obj(guard_path)
 except Exception as e:guard=None;c.add('host_guard_receipt',False,str(e))
 if guard:
  c.add('guard_completed_and_reaped',guard.get('phase')==f'platform-group-allocation-{a.run_label}' and guard.get('status')=='PROCESS_EXITED'
        and guard.get('process_exit_code')==0 and guard.get('process_reaped') is True,{'status':guard.get('status'),'exit':guard.get('process_exit_code'),'reaped':guard.get('process_reaped'),'termination_actions':guard.get('termination_actions')})
  if prep and guard.get('command_argv'):
   actual=Path(guard['command_argv'][0]).resolve();expected=(ROOT/prep.get('qemu_wrapper',{}).get('path','')).resolve()
   c.add('guard_bound_qemu_wrapper',actual==expected,{'actual':str(actual),'expected':str(expected)})
 else:c.missing('host_guard_receipt',guard_path)

 # Exactly one archive/receipt pair is expected for this run label.
 share=a.output_share.resolve(); archives=sorted(share.glob(f'platform-group-allocation-v1-{a.run_label}-*.tar.gz'))
 receipts=sorted(share.glob(f'platform-group-allocation-v1-{a.run_label}-*.receipt.json'))
 archive=None; receipt=None; guest=None
 if len(archives)!=1 or len(receipts)!=1:
  c.add('guest_archive_pair',False,{'archives':[x.name for x in archives],'receipts':[x.name for x in receipts]})
 else:
  archive=archives[0];receipt=read_obj(receipts[0])
  ar_ok=(receipt.get('archive')==archive.name and receipt.get('archive_sha256')==file_sha(archive)
         and receipt.get('archive_bytes')==archive.stat().st_size and receipt.get('candidate_manifest_sha256')==a.candidate_manifest_sha256
         and receipt.get('candidate_id')==(cm or {}).get('candidate_id'))
  c.add('archive_receipt_binding',ar_ok,{'receipt':receipt,'archive_sha256_actual':file_sha(archive)})
  try:
   temp=Path(tempfile.mkdtemp(prefix='platform-group-audit-'));tempdir=temp
   count,size=safe_unpack(archive,temp)
   guest=temp
   c.add('archive_member_safety',True,{'members':count,'expanded_bytes':size})
  except Exception as e:c.add('archive_member_safety',False,f'{type(e).__name__}: {e}')
 if guest is not None:
  ec=guest/'guest-exit-code.txt'
  if ec.is_file():
   guest_rc=int(ec.read_text().strip());c.add('guest_exit_status',guest_rc==0 and receipt.get('guest_exit_code')==guest_rc,{'guest_exit_code':guest_rc,'receipt':receipt.get('guest_exit_code')})
  else:c.missing('guest_exit_status',ec)
  container_ec=guest/'container.exit-code'
  if container_ec.is_file():
   cv=container_ec.read_text().strip();c.add('container_exit_status',cv=='0',{'exit_code_text':cv})
  else:c.missing('container_exit_status',container_ec)
  runlog=guest/'guest-run.log'
  if runlog.is_file():
   line=next((x for x in runlog.read_text(errors='replace').splitlines() if 'candidate_id' in x and 'file_count' in x),None)
   try:stage=json.loads(line) if line else {}
   except Exception:stage={}
   copied_manifest=guest/'candidate-manifest.json'
   copied_ok=copied_manifest.is_file() and file_sha(copied_manifest)==a.candidate_manifest_sha256
   c.add('guest_local_candidate_copy_validation',stage.get('candidate_id')==(cm or {}).get('candidate_id') and stage.get('file_count')==len((cm or {}).get('files',[])) and stage.get('admission_eligible') is False and copied_ok,{'validation_log':stage,'copied_manifest_sha256':file_sha(copied_manifest) if copied_manifest.is_file() else None})
  else:c.missing('guest_local_candidate_copy_validation',runlog)
  hashes=guest/'artifact-hashes.tsv';h_ok=hashes.is_file();bad=[]
  if h_ok:
   for line in hashes.read_text().splitlines():
    try:expected,rel=line.split('  ',1);p=guest/rel
    except ValueError:bad.append('malformed line');continue
    if not p.is_file() or file_sha(p)!=expected:bad.append(rel)
  c.add('guest_artifact_hash_inventory',h_ok and not bad,{'bad_entries':bad,'hash_file_present':h_ok})
  result_path=guest/'fixture/result.json';result=None
  try:result=read_obj(result_path)
  except Exception as e:c.add('fixture_result_json',False,str(e))
  if result:
   c.add('fixture_reports_pass',result.get('status')=='PASS',{'status':result.get('status'),'scope':result.get('scope'),'fixture_error':result.get('fixture_error')})
   identities={'source_freeze_sha256':EXPECTED['source'],'build_manifest_sha256':EXPECTED['build'],'base_harness_sha256':EXPECTED['base'],
       'derived_harness_sha256':EXPECTED['harness'],'launcher_sha256':EXPECTED['launcher'],'extension_sha256':EXPECTED['helper'],
       'container_image':EXPECTED['image'],'used_real_aws_credentials':False}
   c.add('fixture_current_artifact_binding',all(result.get(k)==v for k,v in identities.items()),{k:result.get(k) for k in identities})
   std=guest/'fixture/helper.stdout.log';err=guest/'fixture/helper.stderr.log'
   if std.is_file() and err.is_file():
    sb=std.read_bytes();eb=err.read_bytes()
    c.add('helper_logs_hash_binding',sha(sb)==result.get('stdout_sha256') and sha(eb)==result.get('stderr_sha256'),{'stdout_sha256':sha(sb),'stderr_sha256':sha(eb)})
    c.add('allocator_failure_marker_absent',b'GRANULAR_TELEMETRY_ALLOC_FAILURE' not in eb,{'stderr_bytes':len(eb)})
    alloc=re.findall(rb'GRANULAR_TELEMETRY_RUST_ALLOCATOR boundary=(\S+) cap_bytes=(\d+) live_bytes=(\d+) high_water_bytes=(\d+) denied_allocations=(\d+)',eb)
    actual=[{'boundary':x[0].decode(),'cap_bytes':int(x[1]),'live_bytes':int(x[2]),'high_water_bytes':int(x[3]),'denied_allocations':int(x[4])} for x in alloc]
    rlimit=re.findall(rb'GRANULAR_TELEMETRY_LAUNCHER_RLIMIT_AS requested_bytes=(\d+) effective_bytes=(\d+) hard_bytes=(\d+) vm_size_before_bytes=(\d+)',eb)
    readback=re.findall(rb'GRANULAR_TELEMETRY_RLIMIT_AS scope=external_exporter_only requested_bytes=(\d+) effective_bytes=(\d+) readback_bytes=(\d+) hard_bytes=(\d+) process_vm_size_bytes=(\d+)',eb)
    final_lines=[line[len(b'GRANULAR_TELEMETRY_FINAL_STATUS '):] for line in eb.splitlines() if line.startswith(b'GRANULAR_TELEMETRY_FINAL_STATUS ')]
    final=json.loads(final_lines[-1]) if len(final_lines)==1 else None
    allocator_ok=(len(actual)==2 and {x['boundary'] for x in actual}=={'startup','shutdown'} and all(x['cap_bytes']==EXPECTED['allocator'] and x['live_bytes']<=EXPECTED['allocator'] and x['high_water_bytes']<=EXPECTED['allocator'] and x['denied_allocations']==0 for x in actual)
      and result.get('allocator_snapshots')==actual and result.get('allocator_denials')==[])
    c.add('raw_allocator_records_startup_shutdown_denials',allocator_ok,{'stderr_records':actual,'reported':result.get('allocator_snapshots'),'denials':result.get('allocator_denials')})
    rlimit_ok=(len(rlimit)==1 and len(readback)==1 and int(rlimit[0][0])==EXPECTED['rlimit'] and 0<int(rlimit[0][1])<=EXPECTED['rlimit'] and 0<int(rlimit[0][2])<=EXPECTED['rlimit'] and int(readback[0][0])==EXPECTED['rlimit'] and int(readback[0][1])==int(readback[0][2]) and 0<int(readback[0][2])<=EXPECTED['rlimit'] and 0<int(readback[0][3])<=EXPECTED['rlimit'] and result.get('rlimit_contract_pass') is True)
    c.add('raw_rlimit_records_and_contract',rlimit_ok,{'launcher_records':[[int(y) for y in x] for x in rlimit],'readback_records':[[int(y) for y in x] for x in readback],'reported':result.get('launcher_rlimit'),'readback':result.get('rlimit_readback')})
    final_ok=(final is not None and final.get('shutdown_flush_complete') is True and final.get('pending_files')==0 and final.get('orphan_files')==0 and final.get('export_errors')==0 and final.get('receive_errors')==0 and result.get('shutdown_status_pass') is True and result.get('final_status')==final)
    c.add('raw_final_shutdown_flush',final_ok,final)
   else:
    c.missing('helper_stdout',std);c.missing('helper_stderr',err)
   samples=result.get('helper_samples_during_platform_put');pid=result.get('helper_pid');env_path=guest/'fixture/helper-inherited-environment.json'
   try:env=read_obj(env_path)
   except Exception:env=None
   samp_ok=(isinstance(samples,list) and len(samples)>=3 and isinstance(pid,int) and pid>0 and env is not None
    and env.get('verification')=='PASS' and env.get('helper_pid')==pid and env.get('exe')=='/opt/granular-telemetry/telemetry-extension'
    and env.get('malloc_arena_max')=='1' and all(x.get('pid')==pid and x.get('exe')==env.get('exe') and x.get('start_ticks')==env.get('start_ticks') and isinstance(x.get('nspid_hierarchy'),list) and x['nspid_hierarchy'][-1]==pid and x.get('vmsize_kib',10**9)*1024<=EXPECTED['rlimit'] and x.get('within_40_mib_vmsize') is True for x in samples))
   c.add('sampled_vmsize_and_process_identity',samp_ok,{'helper_pid':pid,'environment':env,'samples':samples})
   c.add('runtime_lifecycle',all(x in result.get('runtime_events',[]) for x in ('register','subscribe','shutdown')) and result.get('shutdown_status_pass') is True,{'events':result.get('runtime_events')})
   fi=guest/'fixture/raw-platform-envelope.json'; corrpath=guest/'fixture/request-correlation.json'
   if fi.is_file():rawin=fi.read_bytes()
   else:rawin=None;c.missing('raw_platform_input',fi)
   try:corr=read_obj(corrpath)
   except Exception:corr=None;c.missing('request_correlation',corrpath)
   batch=[{'type':'platform.runtimeDone','record':{'requestId':result.get('request_id')}},{'type':'platform.report','record':{'requestId':result.get('request_id')}}]
   try:inputok=rawin is not None and json.loads(rawin)==batch and result.get('raw_batch_bytes')==len(rawin) and result.get('raw_batch_sha256')==sha(rawin) and isinstance(corr,dict) and bool(corr.get('artifact_prefix'))
   except Exception:inputok=False
   c.add('raw_input_two_event_identity',inputok,{'request_id':result.get('request_id'),'correlation':corr,'raw_sha256':sha(rawin) if rawin is not None else None})
   s3=result.get('s3_events');s3=s3 if isinstance(s3,list) else []
   rawev=[e for e in s3 if e.get('method')=='PUT' and '/platform-raw/' in e.get('key','')]
   normev=[e for e in s3 if e.get('method')=='PUT' and '/platform/' in '/'+e.get('key','').lstrip('/') and '/platform-raw/' not in e.get('key','')]
   def body(e):
    bp=e.get('body_path','');prefix='/output/fixture/'
    if not isinstance(bp,str) or not bp.startswith(prefix):return None
    rel=PurePosixPath(bp[len(prefix):])
    if rel.is_absolute() or '..' in rel.parts:return None
    fp=guest/'fixture'/Path(*rel.parts)
    return fp.read_bytes() if fp.is_file() and not fp.is_symlink() else None
   rawbody=body(rawev[-1]) if rawev else None;normbody=body(normev[-1]) if normev else None
   rawref=result.get('raw_upload') or {};normref=result.get('normalized_upload') or {}
   rawok=(len(rawev)==1 and rawbody is not None and rawin is not None and rawbody==rawin and rawev[-1].get('bytes')==len(rawbody) and rawev[-1].get('sha256')==sha(rawbody) and rawref.get('key')==rawev[-1].get('key') and rawref.get('bytes')==len(rawbody) and rawref.get('sha256')==sha(rawbody))
   c.add('saved_raw_put_bytes_and_hash',rawok,{'put_count':len(rawev),'event':rawev[-1] if rawev else None,'reported':rawref})
   try:norm=json.loads(normbody) if normbody is not None else {}
   except Exception:norm={}
   normok=(len(normev)==1 and normbody is not None and norm.get('events')==batch and norm.get('raw_batch_key')==rawref.get('key') and normev[-1].get('key')==normref.get('key') and normev[-1].get('bytes')==len(normbody) and normev[-1].get('sha256')==sha(normbody) and normref.get('bytes')==len(normbody) and normref.get('sha256')==sha(normbody) and normref.get('events_equal_input') is True and normref.get('event_count')==2)
   c.add('saved_normalized_json_and_hash',normok,{'put_count':len(normev),'decoded':norm,'reported':normref})
   tls=rawev+normev
   c.add('tls_put_records_and_response_completion',len(tls)==2 and all(e.get('tls') in ('TLSv1.2','TLSv1.3') and e.get('response_completed') is True for e in tls) and normref.get('response_released') is True and normref.get('held_response_ns',0)>=100_000_000,{'puts':[{'key':e.get('key'),'tls':e.get('tls'),'completed':e.get('response_completed'),'hold_ns':e.get('response_hold_ns')} for e in tls]})
   certp=guest/'fixture/mock-server-certificate.pem';bundlep=guest/'fixture/combined-ca-bundle.pem';trustp=guest/'fixture/truststore-metadata.json'
   try:
    trust=read_obj(trustp);cert=certp.read_bytes();bundle=bundlep.read_bytes();defaultn=trust.get('default_ca_bytes');der=ssl.PEM_cert_to_DER_cert(cert.decode('ascii'))
    trustok=(trust.get('container_image')==EXPECTED['image'] and trust.get('tls_verification','').startswith('required;') and trust.get('mock_certificate_sha256')==sha(cert) and trust.get('combined_bundle_sha256')==sha(bundle) and trust.get('combined_bundle_bytes')==len(bundle) and isinstance(defaultn,int) and defaultn>0 and sha(bundle[:defaultn])==trust.get('default_ca_sha256') and bundle[defaultn:].lstrip(b'\n')==cert and result.get('truststore_peer_certificate_sha256')==sha(der))
    c.add('truststore_and_peer_certificate',trustok,{'metadata':trust,'peer_certificate_der_sha256':sha(der)})
   except Exception as e:c.add('truststore_and_peer_certificate',False,f'{type(e).__name__}: {e}')
 else:
  c.missing('fixture_result_json',guest/'fixture/result.json')
  for nm in ('candidate_manifest.json','container.exit-code','container.stdout.log','container.stderr.log'): 
   if not (guest/nm).exists():c.missing('guest_'+nm,guest/nm)
 statuses=[x['status'] for x in c.rows];overall='FAIL' if 'FAIL' in statuses else 'INCOMPLETE' if 'INCOMPLETE' in statuses else 'PASS'
 report={'schema_version':1,'audit_status':overall,'scope':'independent read-only local real-helper platform-batch and TLS-export evidence audit; not AWS delivery, RSS or combined 64 MiB proof, qualification admission, or deployment',
  'run_label':a.run_label,'candidate_manifest_sha256':a.candidate_manifest_sha256,'work_dir':str(a.work_dir),'output_share':str(a.output_share),
  'checks':c.rows,'pass_count':statuses.count('PASS'),'fail_count':statuses.count('FAIL'),'incomplete_count':statuses.count('INCOMPLETE'),'canonical_or_production_mutation':False}
 out=a.report if a.report.is_absolute() else ROOT/a.report
 out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'audit_status':overall,'report':str(out),'pass_count':report['pass_count'],'fail_count':report['fail_count'],'incomplete_count':report['incomplete_count']},sort_keys=True))
 if tempdir is not None:shutil.rmtree(tempdir,ignore_errors=True)
 return 0 if overall=='PASS' else 1

if __name__=='__main__':raise SystemExit(main())
