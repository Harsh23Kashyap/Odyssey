#!/usr/bin/env python3
"""Prepare a non-promoted, local readiness evidence candidate.

This script is deliberately offline: it does not run workloads, call cloud APIs,
preserve or replace the canonical qualification receipt, or assert admission.
All four identity hashes are mandatory CLI inputs so stale evidence cannot be
silently reused.
"""
from __future__ import annotations
import argparse, hashlib, json, os, tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
BASE = Path(__file__).resolve().parent
FREEZE = "4b8ed54372a49ae885e5f874b388a488590bc465dba52b5cf0f8b6abb6b1c6f0"
MANIFEST = "7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a"
BUILD_ACTION = "ad4680ad1d6d4178a51b59045710f3d0"
WORKER = "e3883e1c0d8346499d926bef1ea6d68ea6e01594ef136f3ec0402565a0454595"
LAYER = "83d582df10af6a11f886e7428c2321e8bf3f1ef9ac18146877114d4a403e8898"
CANONICAL = ROOT / "evidence/qualification/telemetry-allocation-x86.json"

def sha(p: Path) -> str:
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()

def file_ref(p: Path, expected: str | None = None) -> dict:
    p = p if p.is_absolute() else ROOT/p
    if p.is_symlink() or not p.is_file(): raise RuntimeError(f"missing/non-regular evidence: {p}")
    got=sha(p)
    if expected and got != expected: raise RuntimeError(f"hash mismatch: {p}: {got}")
    return {"path":str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p),"bytes":p.stat().st_size,"sha256":got}

def load(rel: str, expected: str | None = None):
    p=ROOT/rel; ref=file_ref(p,expected); return json.loads(p.read_text()),ref

def has_key_value(value, key, expected):
    if isinstance(value,dict):
        if value.get(key)==expected:return True
        return any(has_key_value(v,key,expected) for v in value.values())
    if isinstance(value,list):return any(has_key_value(v,key,expected) for v in value)
    return False

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--freeze-sha256',required=True); ap.add_argument('--manifest-sha256',required=True)
    ap.add_argument('--canonical-sha256',required=True); ap.add_argument('--source-review-sha256',required=True)
    ap.add_argument('--protocol-audit',required=True,type=Path)
    ap.add_argument('--protocol-archive',required=True,type=Path)
    ap.add_argument('--protocol-sidecar',required=True,type=Path)
    ap.add_argument('--protocol-preparation',required=True,type=Path)
    ap.add_argument('--protocol-host-guard',required=True,type=Path)
    ap.add_argument('--protocol-audit-sha256',required=True)
    ap.add_argument('--protocol-archive-sha256',required=True)
    ap.add_argument('--protocol-sidecar-sha256',required=True)
    ap.add_argument('--protocol-preparation-sha256',required=True)
    ap.add_argument('--protocol-host-guard-sha256',required=True)
    ap.add_argument('--pressure-audit',required=True,type=Path)
    ap.add_argument('--pressure-archive',required=True,type=Path)
    ap.add_argument('--pressure-sidecar',required=True,type=Path)
    ap.add_argument('--pressure-preparation',required=True,type=Path)
    ap.add_argument('--pressure-host-guard',required=True,type=Path)
    ap.add_argument('--pressure-audit-sha256',required=True)
    ap.add_argument('--pressure-archive-sha256',required=True)
    ap.add_argument('--pressure-sidecar-sha256',required=True)
    ap.add_argument('--pressure-preparation-sha256',required=True)
    ap.add_argument('--pressure-host-guard-sha256',required=True)
    a=ap.parse_args()
    if (a.freeze_sha256,a.manifest_sha256)!=(FREEZE,MANIFEST): raise RuntimeError('provided freeze/build hashes are not this exact reviewed build')

    freeze,fr=load('evidence/source/freeze.json',FREEZE)
    manifest,mr=load('evidence/build/manifest.json',MANIFEST)
    action,ar=load(f'evidence/actions/{BUILD_ACTION}/terminal.json')
    if freeze.get('status')!='FROZEN' or manifest.get('source_freeze_sha256')!=FREEZE or manifest.get('architecture')!='x86_64': raise RuntimeError('freeze/manifest identity mismatch')
    if action.get('status')!='SUCCEEDED' or action.get('action_id')!=BUILD_ACTION: raise RuntimeError('build action is not successful current action')
    review,rr=load('evidence/qualification/memory-probe/buffer-repair-v1/source-review-receipt.json',a.source_review_sha256)
    sources=review.get('identity',{}).get('source_files',[])
    if review.get('status')!='SOURCE_DELTA_REVIEW_ONLY_NOT_RUNTIME_QUALIFICATION' or review.get('identity',{}).get('source_freeze_sha256')!=FREEZE or review.get('identity',{}).get('build_manifest_sha256')!=MANIFEST or review.get('identity',{}).get('worker_package_sha256')!=WORKER or review.get('identity',{}).get('telemetry_layer_sha256')!=LAYER or not sources or any(not x.get('matches_current_freeze') for x in sources): raise RuntimeError('source delta review does not bind current build')
    owner,orr=load('evidence/qualification/memory-probe/telemetry-allocation-ownership-bounded-drain-v1/source-ownership-review.json','53c72c28047755ceaa2114f2cb4cdb458e2f77d451b3fc1febd3e5e8a80303e7')
    if owner.get('status')!='SOURCE_SCOPE_REVIEW_CURRENT_FREEZE_NOT_QUALIFICATION': raise RuntimeError('prior ownership review status mismatch (prior context only)')

    pair,pr=load(str(BASE.relative_to(ROOT)/'paired-run-archive-audit-v1.json'))
    if pair.get('status')!='PAIRED_ARCHIVES_AUDITED' or pair.get('build')!={'action_id':BUILD_ACTION,'manifest_sha256':MANIFEST,'source_freeze_sha256':FREEZE}: raise RuntimeError('paired archive audit identity mismatch')
    refs=[fr,mr,ar,rr,orr,pr]
    for q in ('Q3','Q9'):
        row=pair['runs'][q]; tr=row['trace_audit']
        if (not row['archive']['expected_sha256_matches'] or row['archive']['receipt']['status']!='RESULTS_ARCHIVED' or row['archive']['receipt']['guest_exit_code']!=0 or not tr.get('complete') or tr.get('decoded_trace_record_count') != (200667 if q=='Q3' else 294071) or row.get('identity',{}).get('build')!=WORKER or row.get('identity',{}).get('telemetry')!=LAYER or row.get('lifecycle',{}).get('helper_final_workspace_cleanup') is not True): raise RuntimeError(f'{q} archived trace audit mismatch')
        refs.extend([file_ref(Path(row['archive']['path']),row['archive']['sha256']),file_ref(Path(row['archive']['receipt']['path']),row['archive']['receipt']['sha256'])])
    preservation,pres=load(str(BASE.relative_to(ROOT)/'archive-paired-raw-v1/preservation-receipt.json'))
    objects=preservation.get('objects',[])
    if preservation.get('status')!='BUFFER_REPAIR_COMPONENT_PACKET_FULL_GET_VERIFIED' or not objects or not all(o.get('full_get_sha256_verified') is True for o in objects): raise RuntimeError('paired raw archive preservation is not full-GET verified')
    refs.append(pres)
    local_raw=BASE/'archive-paired-raw-v1/buffer-repair-paired-q3-q9-evidence.tar.gz'
    local_index=BASE/'archive-paired-raw-v1/selection-index.json'
    archive_obj=next((o for o in objects if o['key'].endswith('/buffer-repair-paired-q3-q9-evidence.tar.gz')),None)
    index_obj=next((o for o in objects if o['key'].endswith('/selection-index.json')),None)
    if not archive_obj or not index_obj: raise RuntimeError('preservation receipt has no identifiable local archive/index objects')
    refs.extend([file_ref(local_raw,archive_obj['sha256']),file_ref(local_index,index_obj['sha256'])])
    preservation_verification,pvr=load(str(BASE.relative_to(ROOT)/'archive-paired-raw-v1/preservation-verification.json'))
    if (preservation_verification.get('status')!='PRESERVATION_RECEIPT_FULL_GET_VERIFIED' or preservation_verification.get('receipt_sha256')!=pres['sha256'] or preservation_verification.get('receipt_s3',{}).get('full_get_sha256_verified') is not True or preservation_verification.get('receipt_s3',{}).get('sha256')!=pres['sha256']): raise RuntimeError('full-GET verification receipt does not bind preservation receipt')
    refs.append(pvr)

    protocol_audit_path=a.protocol_audit if a.protocol_audit.is_absolute() else ROOT/a.protocol_audit
    protocol_archive_path=a.protocol_archive if a.protocol_archive.is_absolute() else ROOT/a.protocol_archive
    protocol_preparation_path=a.protocol_preparation if a.protocol_preparation.is_absolute() else ROOT/a.protocol_preparation
    protocol_guard_path=a.protocol_host_guard if a.protocol_host_guard.is_absolute() else ROOT/a.protocol_host_guard
    proto,protor=load(str(protocol_audit_path),a.protocol_audit_sha256)
    ids=proto.get('identities',{}); summ=proto.get('suite_summary',{})
    cases=summ.get('cases',[])
    if proto.get('result')!='PASS_COMPONENTS_ONLY' or ids.get('source_freeze_sha256')!=FREEZE or ids.get('canonical_build_manifest_sha256')!=MANIFEST or len(cases)!=6 or summ.get('combined_64_mib_qualified') is not False or summ.get('admission_eligible') is not False or any(c.get('complete') is not True and c.get('status')!='SUCCEEDED' for c in cases): raise RuntimeError('six-case component audit mismatch or overclaim')
    protocol_sidecar,protocol_sr=load(str(a.protocol_sidecar),a.protocol_sidecar_sha256)
    protocol_ar=file_ref(protocol_archive_path,a.protocol_archive_sha256)
    if (proto.get('archive',{}).get('identity',{}).get('sha256')!=a.protocol_archive_sha256 or proto.get('archive',{}).get('identity',{}).get('bytes')!=protocol_ar['bytes'] or proto.get('archive',{}).get('receipt',{}).get('archive_sha256')!=a.protocol_archive_sha256 or proto.get('archive',{}).get('receipt',{}).get('status')!='RESULTS_ARCHIVED' or proto.get('archive',{}).get('receipt',{}).get('sha256')!=a.protocol_sidecar_sha256 or protocol_sidecar.get('status')!='RESULTS_ARCHIVED' or protocol_sidecar.get('guest_exit_code')!=0 or protocol_sidecar.get('archive_sha256')!=a.protocol_archive_sha256 or protocol_sidecar.get('admission_eligible') is not False): raise RuntimeError('protocol report/raw sidecar/archive identity mismatch')
    protocol_prep,protocol_pr=load(str(protocol_preparation_path),a.protocol_preparation_sha256)
    protocol_guard_ref=file_ref(protocol_guard_path,a.protocol_host_guard_sha256)
    guard_script=protocol_prep.get('host_guard',{})
    if (guard_script.get('path') is None or protocol_prep.get('candidate',{}).get('source_freeze_sha256')!=FREEZE or protocol_prep.get('candidate',{}).get('canonical_build_manifest_sha256')!=MANIFEST): raise RuntimeError('protocol preparation does not bind exact current build and host-guard script')
    guard_script_ref=file_ref(Path(guard_script['path']),guard_script.get('sha256'))
    wrapper=protocol_prep.get('qemu_wrapper',{}); qmp=protocol_prep.get('qmp_path_file',{})
    wrapper_ref=file_ref(Path(wrapper.get('path','')),wrapper.get('sha256'))
    guard=json.loads(protocol_guard_path.read_text()); argv=guard.get('command_argv',[])
    work_dir=Path(wrapper['path']).parent
    if (guard.get('status')!='PROCESS_EXITED' or guard.get('process_exit_code')!=0 or guard.get('process_reaped') is not True or not str(guard.get('phase','')).startswith('buffer-repair-protocol-v1') or not argv or Path(argv[0]).resolve()!=Path(wrapper['path']).resolve() or Path(guard.get('qmp_path_file','')).resolve()!=Path(qmp.get('path','')).resolve() or Path(guard.get('stdout_log','')).parent.resolve()!=work_dir.resolve() or Path(guard.get('stderr_log','')).parent.resolve()!=work_dir.resolve()): raise RuntimeError('protocol host-guard receipt does not show completed exact prepared wrapper/work run')
    if not has_key_value(proto,'host_guard_receipt_sha256',a.protocol_host_guard_sha256): raise RuntimeError('protocol independent audit does not bind host-guard receipt hash')
    with tarfile.open(protocol_archive_path,'r:gz') as tf:
        matches=[m for m in tf.getmembers() if m.name.endswith('/preparation-receipt.json') or m.name=='./preparation-receipt.json']
        if len(matches)!=1 or tf.extractfile(matches[0]).read()!=protocol_preparation_path.read_bytes(): raise RuntimeError('protocol archive preparation receipt mismatch')
    refs.extend([protor,protocol_ar,protocol_sr,protocol_pr,protocol_guard_ref,guard_script_ref,wrapper_ref,file_ref(Path(qmp['path']),qmp['sha256'])])
    package,pkr=load(str(BASE.relative_to(ROOT)/'package-review-v1.json'))
    if package.get('status')!='ROOT_REVIEWED_PACKAGE_IDENTITIES_ONLY' or package.get('manifest_sha256')!=MANIFEST or package.get('source_freeze_sha256')!=FREEZE or package.get('runtime_qualification_claimed') is not False: raise RuntimeError('package identity review mismatch')
    for n,h in [('worker',WORKER),('layer',LAYER),('bootstrap',package['artifacts']['bootstrap']['sha256']),('extension',package['artifacts']['extension']['sha256']),('launcher',package['artifacts']['launcher']['sha256'])]:
        art=package['artifacts'][n]
        r=file_ref(Path(art['path']),h)
        if r['bytes']!=art['bytes']: raise RuntimeError(f'{n} package byte-count mismatch')
        refs.append(r)
    refs.append(pkr)

    pressure_path=a.pressure_audit if a.pressure_audit.is_absolute() else ROOT/a.pressure_audit
    pressure,pressure_ref=load(str(pressure_path),a.pressure_audit_sha256)
    sidecar,pressure_receipt_ref=load(str(a.pressure_sidecar),a.pressure_sidecar_sha256)
    pi=pressure.get('independent_audit',{})
    if (pressure.get('status')!='SUPPLEMENTAL_PRESSURE_PROTOCOL_PASS_NOT_ADMISSION' or pressure.get('narrow_pass') is not True or pressure.get('admission_eligible') is not False or pressure.get('combined_64_mib_qualified') is not False or len(pressure.get('checks',{}))!=25 or not pressure['checks'] or not all(pressure['checks'].values()) or pi.get('source_freeze_sha256')!=FREEZE or pi.get('build_manifest_sha256')!=MANIFEST or pi.get('archive_sha256')!=a.pressure_archive_sha256 or pi.get('host_guard_receipt_sha256')!=a.pressure_host_guard_sha256):
        raise RuntimeError('full truststore pressure audit is not a current 25-check non-admission pass')
    if sidecar.get('status')!='RESULTS_ARCHIVED' or sidecar.get('guest_exit_code')!=0 or sidecar.get('archive_sha256')!=pi.get('archive_sha256') or sidecar.get('admission_eligible') is not False:
        raise RuntimeError('full truststore raw run receipt does not bind audited archive')
    pressure_archive_path=a.pressure_archive if a.pressure_archive.is_absolute() else ROOT/a.pressure_archive
    prep_path=a.pressure_preparation if a.pressure_preparation.is_absolute() else ROOT/a.pressure_preparation
    raw_pressure_ref=file_ref(pressure_archive_path,a.pressure_archive_sha256)
    prep_ref=file_ref(a.pressure_preparation,a.pressure_preparation_sha256)
    guard_ref=file_ref(a.pressure_host_guard,a.pressure_host_guard_sha256)
    if (pressure.get('archive_integrity',{}).get('archive_sha256')!=a.pressure_archive_sha256 or pressure.get('archive_integrity',{}).get('hashes_match') is not True or pressure.get('archive_integrity',{}).get('archive_bytes')!=raw_pressure_ref['bytes'] or sidecar.get('archive_bytes')!=raw_pressure_ref['bytes']):
        raise RuntimeError('pressure audit/sidecar/archive byte identity mismatch')
    with tarfile.open(pressure_archive_path,'r:gz') as tf:
        matches=[m for m in tf.getmembers() if m.name.endswith('/preparation-receipt.json') or m.name=='./preparation-receipt.json']
        if len(matches)!=1: raise RuntimeError('pressure archive lacks one unambiguous preparation receipt')
        embedded=tf.extractfile(matches[0]).read()
    if embedded!=prep_path.read_bytes(): raise RuntimeError('pressure preparation receipt differs from archived preparation bytes')
    refs.extend([pressure_ref,pressure_receipt_ref,raw_pressure_ref,prep_ref,guard_ref])

    canonical_ref=file_ref(CANONICAL,a.canonical_sha256)
    if CANONICAL.is_symlink(): raise RuntimeError('canonical receipt is symlink')
    contract,cr=load('config/telemetry-allocation-contract-v2.json')
    if (not contract.get('requested_scope') or contract.get('accounting_envelope_bytes')!=56*1024**2 or contract.get('unassigned_headroom_bytes')!=8*1024**2 or contract.get('combined_allocation_cap_bytes')!=64*1024**2 or contract.get('physical_rss_hard_cap') is not False): raise RuntimeError('allocation contract semantics changed')
    guard_path=a.pressure_host_guard if a.pressure_host_guard.is_absolute() else ROOT/a.pressure_host_guard
    guard=json.loads(guard_path.read_text())
    if guard.get('status')!='PROCESS_EXITED' or guard.get('process_exit_code')!=0 or guard.get('process_reaped') is not True or not str(guard.get('phase','')).startswith('simultaneous-full-truststore-v1-run-'): raise RuntimeError('pressure host guard does not record a completed protected run')
    refs.extend([canonical_ref,cr])
    # Candidate preparation does not write the canonical receipt or history copy.
    out=BASE/'local-readiness-candidate-v1.json'
    expected_remote={"worker_fixed_heap_bytes":16*1024**2,"worker_producer_arena_bytes":4*1024**2,"helper_rlimit_as_bytes":40*1024**2,"helper_rust_global_alloc_cap_bytes":31*1024**2,"shared_ring_mapping_bytes":1052672,"ring_slots":4096,"ring_record_bytes":176,"trace_protocol_version":1,"producer_wait_ms":100}
    profiles={"extension_build_profile":manifest['extension_build_profile'],"bootstrap_build_profile":manifest['bootstrap_build_profile'],"extension_profile_override":manifest['extension_profile_override']}
    if manifest.get('remote_trace_memory_identity')!=expected_remote: raise RuntimeError('manifest memory identity mismatch')
    script_ref=file_ref(Path(__file__))
    refs.append(script_ref)
    candidate={"schema_version":1,"qualification_stage":"LOCAL_PINNED_X86_READINESS","outcome":"PASS","contract_id":contract['contract_id'],"source_freeze_sha256":FREEZE,"build_manifest_sha256":MANIFEST,"worker_package_sha256":WORKER,"telemetry_layer_sha256":LAYER,"architecture":"x86_64","covered_scope":contract['requested_scope'],"accounting_envelope_bytes":56*1024**2,"unassigned_headroom_bytes":8*1024**2,"combined_allocation_cap_bytes":64*1024**2,"physical_rss_hard_cap":False,"review_script_sha256":script_ref['sha256'],"remote_trace_memory_identity":expected_remote,"build_profiles":profiles,"scope_limits":["56 MiB additive accounting envelope: 16 MiB worker fixed heap plus 40 MiB helper RLIMIT_AS.","4 MiB producer arena is nested in worker heap; helper allocator/runtime are within the 40 MiB helper address-space bound.","8 MiB remains unassigned; this is not a physical RSS cap or full-cap saturation proof.","These finite local component receipts do not establish AWS behavior or main-campaign readiness, stress, overhead, or fault qualification."],"main_campaign_admitted":False,"canonical_receipt_precondition_sha256":a.canonical_sha256,"evidence":refs}
    data=(json.dumps(candidate,indent=2,sort_keys=True)+'\n').encode()
    fd=os.open(out,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'wb') as f: f.write(data);f.flush();os.fsync(f.fileno())
    print(json.dumps({"candidate":str(out.relative_to(ROOT)),"sha256":hashlib.sha256(data).hexdigest(),"main_campaign_admitted":False,"canonical_modified":False},indent=2))
if __name__=='__main__': main()
