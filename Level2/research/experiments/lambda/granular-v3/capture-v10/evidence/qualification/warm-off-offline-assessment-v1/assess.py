#!/usr/bin/env python3
"""Bounded offline assessment of the saved Linux OFF diagnostic, not admission."""
import hashlib,json,re
from pathlib import Path,PurePosixPath
ROOT=Path(__file__).resolve().parents[3];HERE=Path(__file__).resolve().parent
BASE=ROOT/'evidence/qualification/warm-off-vm-preparer-v3/warm-off-run002-output/warm-off-run002'
CAP=32*1024**2
def read(p):
 p=Path(p);assert p.is_file() and not p.is_symlink() and p.stat().st_size<=CAP
 return p.read_bytes()
def sha(p):return hashlib.sha256(read(p)).hexdigest()
def data(p):return json.loads(read(p))
def main():
 verified=[]
 for line in read(BASE/'artifact-hashes.tsv').decode().splitlines():
  h,name=line.split(maxsplit=1);name=name.lstrip('*');rel=PurePosixPath(name)
  assert re.fullmatch('[0-9a-f]{64}',h) and not rel.is_absolute() and '..' not in rel.parts
  p=BASE/rel;assert p.resolve().is_relative_to(BASE.resolve()) and sha(p)==h
  verified.append({'path':str(rel),'sha256':h,'bytes':p.stat().st_size})
 assert len(verified)==len({r['path'] for r in verified})
 copy=data(BASE/'results-copy-status.json');assert copy['results_copy_status']=='COPIED' and copy['guest_exit_code']==1
 stderr=read(BASE/'full-helper-pressure.stderr.log').decode()
 assert 'report size outside 1..2097152 byte bound' in stderr
 suites={}
 for name,count in [('warm-off-session',20),('fresh-process-control',2)]:
  p=BASE/name/'evidence.json';v=data(p);rows=v['sequential_rounds']
  assert v['complete'] is True and v['error'] is None and v['extension_exit_code']==0 and len(rows)==count and v.get('first_begin_failure') is None
  assert [r['round'] for r in rows]==list(range(1,count+1))
  assert v['helper_process_identity_stable'] is True and v['worker_identity_same_across_rounds'] is True
  limits=v['helper_launcher_rlimit'];assert limits['effective_bytes']==limits['hard_bytes']==41943040
  for snapshot in v['helper_allocator_snapshots']:
   assert snapshot['cap_bytes']==32505856 and snapshot['denied_allocations']==0
  samples=[];identities=set();workers=set()
  for r in rows:
   assert r['helper_receipt_settled'] is True and r['helper_receipt_incomplete'] is False and r['workspace_removed_after_receipt'] is True
   w=r['worker_before_runtime_done'];assert w['trace_enabled'] is False and w['written_event_count']==w['attempted_event_count']==0
   workers.add((w['worker_pid'],w['worker_start_ticks']))
   for c in r['helper_memory_checkpoints']:
    assert c['stage'] in ['before_begin','begin_ready','sealed','receipt_settled']
    identities.add((c['pid'],c['start_ticks']))
    heap=0;anon={}
    for entry in c['maps_entries']:
     a,b=(int(x,16) for x in entry['range'].split('-'));length=b-a;assert length>0
     if entry['path']=='[heap]':heap+=length
     if not entry['path'] and entry['permissions'].startswith('rw'):anon[str(length)]=anon.get(str(length),0)+1
    vm=c['vmsize_kib']*1024;rss=c['vmrss_kib']*1024
    assert vm<=41943040
    samples.append({'round':r['round'],'stage':c['stage'],'vmsize_kib_native':c['vmsize_kib'],'vmsize_bytes':vm,'rss_kib_native':c['vmrss_kib'],'rss_bytes':rss,'threads':c['threads'],'heap_mapping_bytes':heap,'anonymous_rw_sizes_and_counts':anon,'maps_sha256':c['maps_sha256']})
  assert len(identities)==len(workers)==1 and len(samples)==4*count
  suites[name]={'raw_report_sha256':sha(p),'raw_report_bytes':p.stat().st_size,'complete':True,'rounds':count,'helper_pid_start_ticks':list(next(iter(identities))),'worker_pid_start_ticks':list(next(iter(workers))),'rlimit':limits,'allocator_snapshots':v['helper_allocator_snapshots'],'memory_checkpoints':samples,'max_vmsize_bytes':max(x['vmsize_bytes'] for x in samples),'max_observed_rss_bytes':max(x['rss_bytes'] for x in samples)}
 result={'status':'UNCHANGED_HELPER_OFF_ZERO_EVENT_DIAGNOSTIC_NOT_REPRODUCED','scope':'20 sequential warm OFF sessions and 2 fresh-control sessions under loopback mocks in emulated Linux; not real AWS/DataFusion workload or proof of fix','original_guest_exit_code':1,'original_reporting_failure':'2 MiB comparator input cap rejected valid 3.56 MiB maps report; original files and failure retained','bounded_offline_report_cap_bytes':CAP,'artifact_hashes_verified_count':len(verified),'artifact_rows':verified,'suites':suites,'production_changed':False,'cloud_campaign_admitted':False}
 out=HERE/'assessment.json';assert not out.exists();out.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
 print('NONREPRODUCTION; verified artifacts',len(verified),'warm20 fresh2; no admission')
if __name__=='__main__':main()
