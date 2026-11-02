#!/usr/bin/env python3
"""Independent bounded review of run-002 raw diagnostic bytes; no rerun."""
import hashlib, json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
RUN=ROOT/'evidence/qualification/warm-off-vm-preparer-v3/warm-off-run002-output/warm-off-run002'
OUT=Path(__file__).resolve().parent/'review.json'
def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def read(rel):
 p=RUN/rel; b=p.read_bytes(); return json.loads(b),{'path':str(p.relative_to(ROOT)),'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
def mapped_kib(cp,path=None,anon_rw=False):
 total=0
 for m in cp['maps_entries']:
  if path is not None and m['path']!=path: continue
  if anon_rw and (m['path'] or not m['permissions'].startswith('rw')): continue
  lo,hi=(int(v,16) for v in m['range'].split('-')); total+=hi-lo
 return total//1024

def main():
 hashes_path=RUN/'artifact-hashes.tsv'; rows=[]; total_bytes=0
 for line in hashes_path.read_text().splitlines():
  want,rel=line.split('  ',1); p=RUN/rel.removeprefix('./')
  if not p.is_file(): raise AssertionError('artifact missing: '+rel)
  n=p.stat().st_size; got=sha(p); total_bytes+=n
  rows.append({'path':rel,'bytes':n,'sha256_expected':want,'sha256_observed':got,'matches':got==want})
 if not rows or not all(r['matches'] for r in rows): raise AssertionError('artifact inventory digest mismatch')
 warm,wref=read('warm-off-session/evidence.json'); fresh,fref=read('fresh-process-control/evidence.json')
 for d,count,label in ((warm,20,'warm'),(fresh,2,'fresh')):
  assert d['complete'] is True and d['error'] is None and d['requested_rounds']==count
  assert d['trace_enabled'] is False and d['requested_events_per_round']==0 and d['fault_case'] is None
  assert d['probe_exit_code']==0 and d['extension_exit_code']==0
  assert d['helper_launcher_rlimit']['requested_bytes']==40*1024**2
  assert d['helper_launcher_rlimit']['effective_bytes']==40*1024**2
  assert d['helper_launcher_rlimit']['hard_bytes']==40*1024**2
  assert d['helper_process_identity_stable'] is True
  assert len(d['sequential_rounds'])==count
  workers={(r['worker_before_runtime_done']['worker_pid'],r['worker_before_runtime_done']['worker_start_ticks']) for r in d['sequential_rounds']}
  helpers={(c['pid'],c['start_ticks']) for r in d['sequential_rounds'] for c in r['helper_memory_checkpoints']}
  assert len(workers)==1 and len(helpers)==1 and d['worker_identity_same_across_rounds'] is True and d['helper_pid_same_across_rounds'] is True
  for r in d['sequential_rounds']:
   w=r['worker_before_runtime_done']; ix=r['trace_index_before_runtime_done']
   assert w['trace_enabled'] is False and w['attempted_event_count']==0 and w['written_event_count']==0 and w['written_event_count_available'] is True
   assert ix['enabled'] is False and ix['complete'] is True and ix['attempted_events']==0 and ix['written_events']==0 and ix['failure_reasons']==[]
   assert r['helper_receipt_settled'] is True and r['helper_receipt_incomplete'] is False
   assert len(r['verified_uploaded_artifacts'])==8 and r['workspace_removed_after_receipt'] is True
   assert len(r['helper_memory_checkpoints'])==4
  snaps=d['helper_allocator_snapshots']
  assert len(snaps)==2 and all(x['cap_bytes']==31*1024**2 and x['denied_allocations']==0 for x in snaps)
 timeline=[]
 for label,d in (('warm',warm),('fresh',fresh)):
  for r in d['sequential_rounds']:
   for c in r['helper_memory_checkpoints']:
    timeline.append({'sequence':label,'round':r['round'],'stage':c['stage'],'monotonic_ns':c['monotonic_ns'],
      'pid':c['pid'],'start_ticks':c['start_ticks'],'threads':c['threads'],
      'vmsize_kib':c['vmsize_kib'],'vmrss_kib':c['vmrss_kib'],
      'heap_mapping_kib':mapped_kib(c,'[heap]'),'anonymous_rw_mapping_kib':mapped_kib(c,anon_rw=True),
      'maps_total_virtual_kib':c['maps_total_virtual_bytes']//1024,'maps_entry_count':c['maps_entry_count'],'maps_sha256':c['maps_sha256']})
 cmp=(RUN/'full-helper-pressure.stderr.log').read_text()
 copy=json.loads((RUN/'results-copy-status.json').read_text())
 warm_exit=(RUN/'warm-fixture-exit-code.txt').read_text().strip();fresh_exit=(RUN/'fresh-control-exit-code.txt').read_text().strip();guest_exit=(RUN/'guest-exit-code.txt').read_text().strip()
 assert len(warm['sequential_rounds'])==20 and all('begin_failed' not in r or r['begin_failed'] is not True for r in warm['sequential_rounds'])
 assert 'report size outside 1..2097152 byte bound' in cmp and wref['bytes']>2*1024**2
 assert copy['results_copy_status']=='COPIED' and copy['bytes']>0 and warm_exit in ('0','0n') and fresh_exit in ('0','0n') and guest_exit=='1'
 compact={}
 for label in ('warm','fresh'):
  xs=[x for x in timeline if x['sequence']==label]
  compact[label]={'checkpoint_count':len(xs),'vmsize_kib_min':min(x['vmsize_kib'] for x in xs),'vmsize_kib_max':max(x['vmsize_kib'] for x in xs),
    'vmrss_kib_min':min(x['vmrss_kib'] for x in xs),'vmrss_kib_max':max(x['vmrss_kib'] for x in xs),
    'heap_mapping_kib_min':min(x['heap_mapping_kib'] for x in xs),'heap_mapping_kib_max':max(x['heap_mapping_kib'] for x in xs),
    'anonymous_rw_mapping_kib_min':min(x['anonymous_rw_mapping_kib'] for x in xs),'anonymous_rw_mapping_kib_max':max(x['anonymous_rw_mapping_kib'] for x in xs)}
 result={'schema_version':1,'classification':'DIAGNOSTIC_NONREPRODUCTION_NOT_FIX_NOT_ADMISSION','status':'RAW_EVIDENCE_VERIFIED_COMPARATOR_PIPELINE_FAILED',
  'source_run_root':str(RUN.relative_to(ROOT)),'artifact_inventory':{'path':str(hashes_path.relative_to(ROOT)),'sha256':sha(hashes_path),'entry_count':len(rows),'sum_listed_file_bytes':total_bytes,'all_entries_hash_verified':True,'entries':rows},
  'raw_evidence':{'warm':{**wref,'complete':warm['complete'],'error':warm['error'],'rounds':len(warm['sequential_rounds']),'trace_enabled':warm['trace_enabled'],'events_per_round':warm['requested_events_per_round'],'same_worker_pid_start_ticks':True,'same_helper_pid_start_ticks':True,'worker_identity':{'pid':next(iter({r['worker_before_runtime_done']['worker_pid'] for r in warm['sequential_rounds']})),'start_ticks':next(iter({r['worker_before_runtime_done']['worker_start_ticks'] for r in warm['sequential_rounds']}))},'helper_identity':{'pid':next(iter({c['pid'] for r in warm['sequential_rounds'] for c in r['helper_memory_checkpoints']})),'start_ticks':next(iter({c['start_ticks'] for r in warm['sequential_rounds'] for c in r['helper_memory_checkpoints']}))},'rounds_with_zero_written_events':20,'rounds_with_settled_complete_receipts':20,'verified_artifact_count':sum(len(r['verified_uploaded_artifacts']) for r in warm['sequential_rounds']),'rlimit_as':warm['helper_launcher_rlimit'],'allocator_snapshots':warm['helper_allocator_snapshots']},
   'fresh_control':{**fref,'complete':fresh['complete'],'error':fresh['error'],'rounds':len(fresh['sequential_rounds']),'trace_enabled':fresh['trace_enabled'],'events_per_round':fresh['requested_events_per_round'],'same_worker_pid_start_ticks':True,'same_helper_pid_start_ticks':True,'rounds_with_zero_written_events':2,'rounds_with_settled_complete_receipts':2,'verified_artifact_count':sum(len(r['verified_uploaded_artifacts']) for r in fresh['sequential_rounds']),'rlimit_as':fresh['helper_launcher_rlimit'],'allocator_snapshots':fresh['helper_allocator_snapshots']}},
  'memory_timeline_summary':compact,'memory_timeline':timeline,
  'comparison_pipeline':{'warm_fixture_exit_code_raw':warm_exit,'fresh_control_exit_code_raw':fresh_exit,'guest_exit_code_raw':guest_exit,'results_copy_status':copy,'warm_report_bytes':wref['bytes'],'comparator_cap_bytes':2*1024**2,'stderr_sha256':sha(RUN/'full-helper-pressure.stderr.log'),'failure':'Comparator rejected the 3,568,224-byte warm report because its cap is 2,097,152 bytes; no comparison report was produced.'},
  'interpretation':'In this trace-disabled, zero-event synthetic fixture, raw reports show 20 warm rounds plus 2 fresh-process rounds, no Begin failure, zero denied helper allocations, and settled receipts. This is a bounded nonreproduction only; the fixture omits actual DataFusion artifact-upload sizes. The comparison pipeline failed on its report-size cap, so no pipeline comparison result is claimed.',
  'scope_limits':['No production-source change or fix claim','No readiness or admission result','No actual DataFusion upload-size reproduction','No VM rerun','No SDK activity'],
  'review_script_sha256':sha(Path(__file__))}
 OUT.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'output':str(OUT.relative_to(ROOT)),'sha256':sha(OUT),'artifact_entries':len(rows),'warm_bytes':wref['bytes'],'timeline_points':len(timeline),'status':result['status']},sort_keys=True))
if __name__=='__main__': main()
