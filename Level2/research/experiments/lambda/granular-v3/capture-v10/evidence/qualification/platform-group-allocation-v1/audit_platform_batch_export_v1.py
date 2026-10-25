#!/usr/bin/env python3
"""Independently audit one saved local platform-batch exporter run.

This script reads retained evidence only. It does not launch QEMU/Docker,
change campaign state, or infer success from the fixture's PASS label alone.
"""
import argparse
import base64
import hashlib
import json
import re
import ssl
from pathlib import Path, PurePosixPath

ROOT=Path(__file__).resolve().parents[3]
HERE=Path(__file__).resolve().parent
EXPECTED={
    'candidate_manifest_sha256':'5d9e96071de13eb15a952185c225bad628030ea8c625b8d55add893609db7475',
    'source_freeze_sha256':'8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3',
    'build_manifest_sha256':'058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976',
    'extension_sha256':'5a6c9f40c8ae6466e74f60515051fe88843dde3ae4acede1b5072a269f6332b2',
    'launcher_sha256':'13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb',
    'harness_sha256':'8659311fb962c6da422ae07a03264c19b74cc4875149f1ea3af5c846a76631f8',
    'base_harness_sha256':'e3cf68514cc06121c3618376f48635fd0523a0f07adb11b81deb177289628984',
    'container_image':'python@sha256:2ed6491b93cd49272ee6de2b5a38440c3448360322c089fc23e370722d74179d',
    'allocator_cap_bytes':31*1024*1024,
    'address_space_cap_bytes':40*1024*1024,
}

def digest_bytes(data): return hashlib.sha256(data).hexdigest()
def digest_file(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()
def read_json(path,limit=64*1024*1024):
    p=Path(path)
    if p.is_symlink() or not p.is_file() or p.stat().st_size>limit:raise ValueError(f'not a bounded regular file: {p}')
    return json.loads(p.read_bytes())

class Audit:
    def __init__(self): self.checks=[]
    def add(self,name,ok,detail): self.checks.append({'name':name,'status':'PASS' if ok else 'FAIL','detail':detail})
    def missing(self,name,path):
        self.checks.append({'name':name,'status':'INCOMPLETE','detail':f'missing evidence: {path}'})
    def json(self,name,path):
        if not path.exists(): self.missing(name,path); return None
        try:return read_json(path)
        except Exception as e:
            self.add(name,False,f'cannot read evidence: {type(e).__name__}: {e}'); return None

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--candidate-root',type=Path,default=HERE/'candidate-run-003')
    p.add_argument('--candidate-manifest-sha256',default=EXPECTED['candidate_manifest_sha256'])
    p.add_argument('--work-dir',type=Path,required=True,help='QEMU run work directory containing guard receipt and seed')
    p.add_argument('--guest-output',type=Path,required=True,help='host output-share child corresponding to /mnt/qual-output/run-NNN')
    p.add_argument('--report',type=Path,required=True)
    a=p.parse_args(); audit=Audit()
    candidate=a.candidate_root.resolve(strict=True)
    cm_path=candidate/'candidate-manifest.json'
    if not cm_path.is_file():
        audit.missing('candidate_manifest',cm_path); cm=None
    else:
        cm=read_json(cm_path)
        audit.add('candidate_manifest_identity',digest_file(cm_path)==a.candidate_manifest_sha256,
                  {'actual_sha256':digest_file(cm_path),'expected_sha256':a.candidate_manifest_sha256})
        rows=cm.get('files') if isinstance(cm,dict) else None
        safe=True; detail=[]
        if not isinstance(rows,list) or not rows: safe=False; detail.append('empty or invalid file rows')
        else:
            seen=set()
            for row in rows:
                rel=row.get('path') if isinstance(row,dict) else None
                rp=PurePosixPath(rel) if isinstance(rel,str) else None
                if rp is None or not rel or rp.is_absolute() or '..' in rp.parts or rel in seen:
                    safe=False; detail.append(f'unsafe/duplicate candidate path: {rel!r}'); continue
                seen.add(rel); target=candidate
                for part in rp.parts:
                    target=target/part
                    if target.is_symlink():safe=False; detail.append(f'symlink in candidate path: {rel}'); break
                try:
                    target=target.resolve(strict=True); target.relative_to(candidate)
                    if not target.is_file() or target.stat().st_size!=row.get('bytes') or digest_file(target)!=row.get('sha256'):
                        safe=False; detail.append(f'candidate file identity mismatch: {rel}')
                except Exception as e:safe=False; detail.append(f'candidate file unreadable: {rel}: {e}')
        audit.add('candidate_inventory_integrity',safe,detail or f'validated {len(rows) if isinstance(rows,list) else 0} file entries')
        binds={
            'source_freeze_sha256':EXPECTED['source_freeze_sha256'],
            'build_manifest_sha256':EXPECTED['build_manifest_sha256'],
            'telemetry_extension_sha256':EXPECTED['extension_sha256'],
            'telemetry_limit_launcher_sha256':EXPECTED['launcher_sha256'],
            'derived_harness_sha256':EXPECTED['harness_sha256'],
            'base_harness_sha256':EXPECTED['base_harness_sha256']}
        ok=(cm.get('candidate_id')=='platform-group-allocation-current-8b178c97-v3'
            and cm.get('status')=='STAGED_NOT_EXECUTED'
            and cm.get('classification')=='NOT_CANONICAL_NOT_ADMISSION'
            and cm.get('admission_eligible') is False
            and all(cm.get(k)==v for k,v in binds.items()))
        audit.add('candidate_build_and_scope_binding',ok,{k:cm.get(k) for k in binds} | {'candidate_id':cm.get('candidate_id'),'admission_eligible':cm.get('admission_eligible')})
    prep=audit.json('preparation_receipt',a.work_dir/'preparation-receipt.json')
    if prep:
        ok=(prep.get('status')=='PREPARED_NOT_LAUNCHED'
            and prep.get('candidate_manifest_sha256')==a.candidate_manifest_sha256
            and prep.get('vm_launched') is False and prep.get('docker_started') is False
            and prep.get('guest',{}).get('nic')=='none'
            and prep.get('guest',{}).get('container_image')==EXPECTED['container_image'])
        audit.add('prepared_no_nic_context',ok,{k:prep.get(k) for k in ('status','candidate_manifest_sha256','vm_launched','docker_started','guest')})
        wrapper=prep.get('qemu_wrapper',{}); launch=prep.get('guarded_launch',{})
        for key,label in ((wrapper,'qemu_wrapper'),(launch,'guarded_launch')):
            path=ROOT/key.get('path','')
            ok=bool(key.get('sha256') and path.is_file() and not path.is_symlink() and digest_file(path)==key.get('sha256'))
            audit.add(label+'_identity',ok,{'path':str(path),'sha256':key.get('sha256')})
        if wrapper.get('path'):
            txt=(ROOT/wrapper['path']).read_text(errors='replace')
            audit.add('qemu_wrapper_no_nic', '-nic none' in txt and 'qemu-system-x86_64' in txt,
                      {'path':wrapper['path'],'contains_nic_none':'-nic none' in txt})
        qmp=a.work_dir/'qmp-path.txt'
        if qmp.exists():
            q=qmp.read_text()
            good=q.endswith('\n') and q.count('\n')==1 and q.startswith('/tmp/edinburgh-qual-') and q.endswith('.sock\n') and len(q[:-1].encode())<100 and '/../' not in q
            audit.add('qmp_guard_preflight_binding',good,{'path':q.strip(),'bytes':len(q[:-1].encode())})
        else:audit.missing('qmp_guard_preflight_binding',qmp)
        seed=a.work_dir/'seed/user-data'
        if seed.is_file():
            s=seed.read_text()
            audit.add('guest_poweroff_seed', 'mode: poweroff' in s and 'condition: true' in s and 'timeout: 30' in s,
                      {'path':str(seed),'power_state_present':'power_state:' in s})
        else:audit.missing('guest_poweroff_seed',seed)
    guard=audit.json('host_guard_terminal',a.work_dir/'host-guard-platform-group-allocation-run-004.json')
    if guard:
        audit.add('host_guard_reaped_cleanly',guard.get('status')=='PROCESS_EXITED' and guard.get('process_exit_code')==0 and guard.get('process_reaped') is True,
                  {k:guard.get(k) for k in ('status','process_exit_code','process_reaped','phase','termination_actions')})
        if prep and guard.get('command_argv'):
            expected=(ROOT/prep.get('qemu_wrapper',{}).get('path','')).resolve()
            actual=Path(guard['command_argv'][0]).resolve()
            audit.add('guard_invoked_bound_wrapper',actual==expected,{'actual':str(actual),'expected':str(expected)})
    guest=a.guest_output.resolve()
    exitfile=guest/'container.exit-code'
    if exitfile.is_file():
        val=exitfile.read_text().strip()
        audit.add('fixture_container_exit',val=='0',{'exit_code_text':val})
    else:audit.missing('fixture_container_exit',exitfile)
    res_path=guest/'fixture/result.json'; result=audit.json('fixture_result_json',res_path)
    if result:
        audit.add('fixture_reports_pass',result.get('status')=='PASS',{'status':result.get('status'),'scope':result.get('scope'),'fixture_error':result.get('fixture_error')})
        idvals={'source_freeze_sha256':EXPECTED['source_freeze_sha256'],'build_manifest_sha256':EXPECTED['build_manifest_sha256'],
                'base_harness_sha256':EXPECTED['base_harness_sha256'],'derived_harness_sha256':EXPECTED['harness_sha256'],
                'launcher_sha256':EXPECTED['launcher_sha256'],'extension_sha256':EXPECTED['extension_sha256'],
                'container_image':EXPECTED['container_image'],'used_real_aws_credentials':False}
        audit.add('fixture_identity_binding',all(result.get(k)==v for k,v in idvals.items()),{k:result.get(k) for k in idvals})
        audit.add('fixture_memory_accounting_limits',result.get('allocator_within_31_mib') is True
                  and result.get('rlimit_contract_pass') is True
                  and result.get('launcher_rlimit',{}).get('requested_bytes')==EXPECTED['address_space_cap_bytes']
                  and 0<result.get('launcher_rlimit',{}).get('effective_bytes',0)<=EXPECTED['address_space_cap_bytes']
                  and 0<result.get('launcher_rlimit',{}).get('hard_bytes',0)<=EXPECTED['address_space_cap_bytes']
                  and result.get('rlimit_readback',{}).get('effective_bytes')==result.get('rlimit_readback',{}).get('readback_bytes')
                  and 0<result.get('rlimit_readback',{}).get('readback_bytes',0)<=EXPECTED['address_space_cap_bytes']
                  and 0<result.get('rlimit_readback',{}).get('hard_bytes',0)<=EXPECTED['address_space_cap_bytes'],
                  {'launcher_rlimit':result.get('launcher_rlimit'),'rlimit_readback':result.get('rlimit_readback'),
                   'allocator_within_31_mib':result.get('allocator_within_31_mib')})
        snapshots=result.get('allocator_snapshots'); snapok=(isinstance(snapshots,list) and {x.get('boundary') for x in snapshots if isinstance(x,dict)}=={'startup','shutdown'}
          and all(x.get('cap_bytes')==EXPECTED['allocator_cap_bytes'] and 0<=x.get('live_bytes',-1)<=EXPECTED['allocator_cap_bytes']
                  and 0<=x.get('high_water_bytes',-1)<=EXPECTED['allocator_cap_bytes'] and x.get('denied_allocations')==0 for x in snapshots))
        audit.add('allocator_startup_shutdown_and_denials',snapok,{'snapshots':snapshots,'denials':result.get('allocator_denials')})
        samples=result.get('helper_samples_during_platform_put'); pid=result.get('helper_pid'); inherited=result.get('helper_inherited_environment')
        sampleok=(isinstance(samples,list) and len(samples)>=3 and isinstance(pid,int) and pid>0
          and all(x.get('pid')==pid and x.get('exe')=='/opt/granular-telemetry/telemetry-extension'
                  and isinstance(x.get('start_ticks'),int) and x.get('start_ticks')>0
                  and isinstance(x.get('nspid_hierarchy'),list) and x['nspid_hierarchy'][-1]==pid
                  and x.get('within_40_mib_vmsize') is True and x.get('vmsize_kib',10**9)*1024<=EXPECTED['address_space_cap_bytes'] for x in samples))
        if isinstance(inherited,dict):sampleok=sampleok and all(x.get('start_ticks')==inherited.get('start_ticks') for x in samples)
        audit.add('sampled_vm_size_and_process_identity',sampleok,{'helper_pid':pid,'sample_count':len(samples) if isinstance(samples,list) else None,
                  'sample_start_ticks':sorted({x.get('start_ticks') for x in samples}) if isinstance(samples,list) else [],'inherited_environment':inherited})
        final=result.get('final_status') or {}
        finalok=result.get('shutdown_status_pass') is True and final.get('shutdown_flush_complete') is True and final.get('pending_files')==0 and final.get('orphan_files')==0 and final.get('export_errors')==0 and final.get('receive_errors')==0
        audit.add('shutdown_flush_and_final_status',finalok,final)
        events=result.get('runtime_events',[])
        audit.add('runtime_registration_subscription_shutdown',all(x in events for x in ('register','subscribe','shutdown')),
                  {'events':events})
        rawpath=guest/'raw-platform-envelope.json'; corrpath=guest/'request-correlation.json'
        raw_input=rawpath.read_bytes() if rawpath.is_file() else None
        if raw_input is None:audit.missing('raw_input_envelope',rawpath)
        correlation=audit.json('request_correlation',corrpath)
        expected_batch=[{'type':'platform.runtimeDone','record':{'requestId':result.get('request_id')}},
                        {'type':'platform.report','record':{'requestId':result.get('request_id')}}]
        batchok=False
        try:batchok=(raw_input is not None and json.loads(raw_input)==expected_batch and result.get('raw_batch_bytes')==len(raw_input)
                     and result.get('raw_batch_sha256')==digest_bytes(raw_input) and isinstance(correlation,dict)
                     and correlation.get('artifact_prefix'))
        except Exception:pass
        audit.add('two_event_raw_input_identity',batchok,{'request_id':result.get('request_id'),'raw_sha256':digest_bytes(raw_input) if raw_input is not None else None,'raw_bytes':len(raw_input) if raw_input is not None else None,'correlation':correlation})
        s3ev=result.get('s3_events'); rawev=[x for x in s3ev if isinstance(x,dict) and x.get('method')=='PUT' and '/platform-raw/' in x.get('key','')] if isinstance(s3ev,list) else []
        normev=[x for x in s3ev if isinstance(x,dict) and x.get('method')=='PUT' and '/platform/' in '/'+x.get('key','').lstrip('/') and '/platform-raw/' not in x.get('key','')] if isinstance(s3ev,list) else []
        rawref=result.get('raw_upload') or {}; normref=result.get('normalized_upload') or {}
        body_paths=[]
        def body_bytes(event):
            bp=event.get('body_path','')
            prefix='/output/fixture/'
            if not isinstance(bp,str) or not bp.startswith(prefix):return None
            rel=PurePosixPath(bp[len(prefix):])
            if rel.is_absolute() or '..' in rel.parts:return None
            path=guest/'fixture'/Path(*rel.parts)
            if path.is_symlink() or not path.is_file():return None
            body_paths.append(str(path));return path.read_bytes()
        raw_body=body_bytes(rawev[-1]) if rawev else None
        norm_body=body_bytes(normev[-1]) if normev else None
        raw_ok=(len(rawev)==1 and raw_body is not None and raw_input is not None and raw_body==raw_input
          and rawev[-1].get('bytes')==len(raw_body) and rawev[-1].get('sha256')==digest_bytes(raw_body)
          and rawref.get('key')==rawev[-1].get('key') and rawref.get('bytes')==len(raw_body) and rawref.get('sha256')==digest_bytes(raw_body))
        audit.add('raw_put_saved_bytes_and_reported_hash',raw_ok,{'raw_put_count':len(rawev),'body_path':body_paths[0] if body_paths else None,'raw_event':rawev[-1] if rawev else None,'result_ref':rawref})
        normjson={}
        try:normjson=json.loads(norm_body) if norm_body is not None else {}
        except Exception:pass
        norm_ok=(len(normev)==1 and norm_body is not None and normjson.get('events')==expected_batch
          and normjson.get('raw_batch_key')==rawref.get('key') and normev[-1].get('key')==normref.get('key')
          and normev[-1].get('bytes')==len(norm_body) and normev[-1].get('sha256')==digest_bytes(norm_body)
          and normref.get('bytes')==len(norm_body) and normref.get('sha256')==digest_bytes(norm_body)
          and normref.get('events_equal_input') is True and normref.get('event_count')==2)
        audit.add('normalized_put_saved_json_and_reported_hash',norm_ok,{'normalized_put_count':len(normev),'body_path':body_paths[-1] if len(body_paths)>1 else None,'normalized_upload':normref,'decoded':normjson})
        tls_events=rawev+normev
        tlsok=(len(tls_events)==2 and all(x.get('tls') in ('TLSv1.2','TLSv1.3') and x.get('response_completed') is True for x in tls_events)
          and normref.get('response_released') is True and normref.get('held_response_ns',0)>=100_000_000)
        audit.add('tls_records_and_response_completion',tlsok,{'events':[{'key':x.get('key'),'tls':x.get('tls'),'response_completed':x.get('response_completed'),'hold_ns':x.get('response_hold_ns')} for x in tls_events]})
        cert_path=guest/'fixture/mock-server-certificate.pem'; bundle_path=guest/'fixture/combined-ca-bundle.pem'; trust=audit.json('truststore_metadata',guest/'fixture/truststore-metadata.json')
        if trust and cert_path.is_file() and bundle_path.is_file():
            cert=cert_path.read_bytes(); bundle=bundle_path.read_bytes(); default_bytes=trust.get('default_ca_bytes'); default_hash=trust.get('default_ca_sha256')
            der=ssl.PEM_cert_to_DER_cert(cert.decode('ascii'))
            t_ok=(trust.get('container_image')==EXPECTED['container_image'] and trust.get('tls_verification','').startswith('required;')
              and trust.get('mock_certificate_sha256')==digest_bytes(cert) and trust.get('combined_bundle_sha256')==digest_bytes(bundle)
              and trust.get('combined_bundle_bytes')==len(bundle) and isinstance(default_bytes,int) and bundle[:default_bytes] and digest_bytes(bundle[:default_bytes])==default_hash
              and bundle[default_bytes:].lstrip(b'\n')==cert and result.get('truststore_peer_certificate_sha256')==digest_bytes(der))
            audit.add('tls_truststore_and_peer_certificate',t_ok,{'truststore':trust,'peer_certificate_der_sha256':digest_bytes(der),'combined_bundle_sha256':digest_bytes(bundle)})
        else:
            if not cert_path.exists():audit.missing('mock_server_certificate',cert_path)
            if not bundle_path.exists():audit.missing('combined_ca_bundle',bundle_path)
    else:
        # Preserve the actual failure status and classify dependent checks as unavailable.
        for name in ('fixture_identity_binding','fixture_memory_accounting_limits','allocator_startup_shutdown_and_denials','sampled_vm_size_and_process_identity','shutdown_flush_and_final_status','raw_uploaded_body','normalized_uploaded_body','tls_records','truststore'):
            audit.checks.append({'name':name,'status':'INCOMPLETE','detail':'fixture result JSON unavailable'})
        for name,path in (('helper_stdout',guest/'fixture/helper.stdout.log'),('helper_stderr',guest/'fixture/helper.stderr.log'),('raw_input_envelope',guest/'fixture/raw-platform-envelope.json')):
            if not path.exists():audit.missing(name,path)
    statuses=[x['status'] for x in audit.checks]
    overall='FAIL' if 'FAIL' in statuses else ('INCOMPLETE' if 'INCOMPLETE' in statuses else 'PASS')
    report={'schema_version':1,'audit_status':overall,'scope':'independent retained-evidence audit for local platform batch grouping/TLS export; not AWS delivery, RSS proof, combined 64 MiB proof, qualification admission, or deployment',
      'candidate_manifest_sha256':a.candidate_manifest_sha256,'work_dir':str(a.work_dir),'guest_output':str(a.guest_output),
      'checks':audit.checks,'pass_count':statuses.count('PASS'),'fail_count':statuses.count('FAIL'),'incomplete_count':statuses.count('INCOMPLETE'),
      'canonical_or_production_mutation':False}
    out=a.report if a.report.is_absolute() else ROOT/a.report
    out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    print(json.dumps({'audit_status':overall,'report':str(out),'pass_count':report['pass_count'],'fail_count':report['fail_count'],'incomplete_count':report['incomplete_count']},sort_keys=True))
    return 0 if overall=='PASS' else 1

if __name__=='__main__':raise SystemExit(main())
