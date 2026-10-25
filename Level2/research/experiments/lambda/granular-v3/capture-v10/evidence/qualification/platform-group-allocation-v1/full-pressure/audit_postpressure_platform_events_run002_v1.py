#!/usr/bin/env python3
"""Independent supplemental check for raw and normalized platform events saved by pressure run-002."""
from __future__ import annotations
import argparse, hashlib, json, tarfile
from pathlib import Path

ARCHIVE_SHA = "dd8e3560529a840c16d7b39efb16dfc20d221fa99f9e30903dd93fd6ad9adebe"
RAW_KEY = "campaigns/fixture-campaign/platform-raw/6ae5b977-2bc6-4239-9689-d17ba5a467fb/6c9ca3c6-1b61-4cb9-bcec-2c3d214e1dfd.json"
NORMALIZED_KEY = "campaigns/fixture-campaign/requests/fixture-remote-request-1/platform/6c9ca3c6-1b61-4cb9-bcec-2c3d214e1dfd-fixture-remote-request-1.json"
RAW_SHA = "b44fd376f13aeb4b7d8064040440d0dc0717049e9c3afe3bc6625092b3b49b7f"
NORMALIZED_SHA = "32b551cf8793981f538219ddaf01dd054f6e8dfb3ca65684089512c87cd3674a"
RAW_MEMBER = "pressure-overlap/uploaded-objects/object-0012.body"
NORMALIZED_MEMBER = "pressure-overlap/uploaded-objects/object-0013.body"
REPORT_MEMBER = "pressure-overlap/report.json"
HELPER_MEMBER = "pressure-overlap/surviving-workspace/correlations/fixture-remote-request-1.helper-capture.json"
EVENTS = [{"type":"platform.runtimeDone","record":{"requestId":"fixture-remote-request-1"}},
          {"type":"platform.report","record":{"requestId":"fixture-remote-request-1"}}]

def sha(b: bytes) -> str: return hashlib.sha256(b).hexdigest()
def main() -> int:
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--archive', type=Path, required=True)
    ap.add_argument('--archive-receipt', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    a=ap.parse_args()
    if a.output.exists() or a.output.is_symlink(): raise FileExistsError(a.output)
    raw_archive=a.archive.read_bytes()
    if sha(raw_archive)!=ARCHIVE_SHA: raise ValueError('pressure run archive SHA mismatch')
    receipt=json.loads(a.archive_receipt.read_text())
    if receipt.get('archive_sha256')!=ARCHIVE_SHA or receipt.get('archive_bytes')!=len(raw_archive): raise ValueError('archive receipt mismatch')
    with tarfile.open(a.archive,'r:gz') as tf:
        members={m.name.removeprefix('./'):m for m in tf.getmembers() if m.isfile()}
        def get(name):
            if name not in members: raise ValueError('missing archive member '+name)
            f=tf.extractfile(members[name]); b=f.read()
            if len(b)!=members[name].size: raise ValueError('member size mismatch '+name)
            return b
        report_bytes=get(REPORT_MEMBER); report=json.loads(report_bytes)
        raw_body=get(RAW_MEMBER); normalized_body=get(NORMALIZED_MEMBER)
        helper=json.loads(get(HELPER_MEMBER))
    raw=json.loads(raw_body); normalized=json.loads(normalized_body)
    events=report.get('s3_events',[])
    raw_event=next((e for e in events if e.get('key')==RAW_KEY),None)
    norm_event=next((e for e in events if e.get('key')==NORMALIZED_KEY),None)
    held_key=(report.get('simultaneous_pressure_overlap') or {}).get('helper_first_chunk_put_key')
    held_event=next((e for e in events if e.get('key')==held_key),None)
    positions={id(e):i for i,e in enumerate(events)}
    batch=(report.get('telemetry_batches') or [None])[0]
    checks={
      'raw_platform_put_exact_key_status_body_hash': bool(raw_event and raw_event.get('status')==200 and raw_event.get('bytes')==len(raw_body)==160 and raw_event.get('sha256')==RAW_SHA and sha(raw_body)==RAW_SHA and raw_event.get('body_path','').endswith('/object-0012.body')),
      'normalized_platform_put_exact_key_status_body_hash': bool(norm_event and norm_event.get('status')==200 and norm_event.get('bytes')==len(normalized_body)==529 and norm_event.get('sha256')==NORMALIZED_SHA and sha(normalized_body)==NORMALIZED_SHA and norm_event.get('body_path','').endswith('/object-0013.body')),
      'raw_events_json_match_runtime_done_and_report': raw==EVENTS,
      'normalized_records_link_exact_raw_batch_and_events': bool(normalized.get('schema_version')==3 and normalized.get('source')=='AWS_TELEMETRY_API' and normalized.get('raw_batch_key')==RAW_KEY and normalized.get('events')==raw and normalized.get('delivery_status')=='ARCHIVED_THIS_BATCH_ONLY' and normalized.get('global_capture_complete') is False),
      'telemetry_batch_ack_matches_raw_body': bool(batch and batch.get('status')==200 and batch.get('body')=='OK' and batch.get('sha256')==RAW_SHA),
      'platform_puts_follow_successfully_released_held_chunk': bool(held_event and held_event.get('status')==200 and held_event.get('response_gate_released') is True and positions[id(raw_event)]>positions[id(held_event)] and positions[id(norm_event)]>positions[id(raw_event)]),
      'runtime_completion_and_helper_shutdown_clean': bool(report.get('complete') is True and report.get('error') is None and report.get('runtime_events',[])[-1:] == ['shutdown'] and report.get('runtime_done_sent_for')=='fixture-remote-request-1' and report.get('worker_before_runtime_done',{}).get('archive_complete') is True and report.get('worker_before_runtime_done',{}).get('trace_complete') is True and report.get('workspace_removed_after_receipt') is True and helper.get('status')=='COMPLETE' and helper.get('errors')==[] and helper.get('final_workspace_cleanup') is True),
    }
    out={'schema_version':1,'status':'PASS_SUPPLEMENTAL_POSTPRESSURE_PLATFORM_EVENT_ARCHIVE_CHECK' if all(checks.values()) else 'FAIL_SUPPLEMENTAL_POSTPRESSURE_PLATFORM_EVENT_ARCHIVE_CHECK','scope':'Supplemental local mock evidence only; not AWS telemetry capture, campaign outcome, or admission.','archive_sha256':ARCHIVE_SHA,'archive_bytes':len(raw_archive),'report_sha256':sha(report_bytes),'raw_platform_event':{'key':RAW_KEY,'member':RAW_MEMBER,'bytes':len(raw_body),'sha256':sha(raw_body)},'normalized_platform_event':{'key':NORMALIZED_KEY,'member':NORMALIZED_MEMBER,'bytes':len(normalized_body),'sha256':sha(normalized_body),'raw_batch_key':normalized.get('raw_batch_key')},'held_chunk_key':held_key,'helper_status':helper.get('status'),'helper_errors':helper.get('errors'),'helper_final_workspace_cleanup':helper.get('final_workspace_cleanup'),'checks':checks,'all_checks_pass':all(checks.values()),'admission_eligible':False}
    a.output.parent.mkdir(parents=True,exist_ok=True)
    with a.output.open('x') as f: json.dump(out,f,indent=2,sort_keys=True);f.write('\n')
    print(json.dumps({'status':out['status'],'failed_checks':[k for k,v in checks.items() if not v],'output':str(a.output)},sort_keys=True))
    return 0 if all(checks.values()) else 1
if __name__=='__main__': raise SystemExit(main())
