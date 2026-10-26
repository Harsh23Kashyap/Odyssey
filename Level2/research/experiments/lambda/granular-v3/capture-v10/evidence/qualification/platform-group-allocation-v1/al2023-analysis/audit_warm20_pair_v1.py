from pathlib import Path
import json,hashlib,struct
B=Path(__file__).resolve().parent
SHA=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
record=struct.Struct('<Q16xQ16xQ120x')
results={}
for n,helper in [(10,'f03b554ddc5dc4885ec7ebebab0c360d340cfcb302ef2adec22707d58800ec12'),(11,'197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219')]:
 root=B/f'warm20-run{n:03}-output'/f'warm20-run{n:03}';base=root/'pressure-fixture';p=base/'report.json';d=json.loads(p.read_text());c=B/f'warm20-run{n:03}-candidate'
 assert (root/'guest-exit-code.txt').read_text().strip()=='0'
 assert d['complete'] and d['error'] is None and d['probe_exit_code']==0 and d['extension_exit_code']==0
 assert d['worker_identity_same_across_rounds'] and d['helper_pid_same_across_rounds'] and d['sampler_clock_domains_distinct']
 assert SHA(c/'binaries/telemetry-extension')==helper
 for row in d['source_snapshots']:
  mappings={'SUPPLEMENTAL/pressure_probe.rs':'supplemental/warm20-probe-source/src/main.rs','SUPPLEMENTAL/Cargo.toml':'supplemental/warm20-probe-source/Cargo.toml','SUPPLEMENTAL/Cargo.lock':'supplemental/warm20-probe-source/Cargo.lock'}
  q=c/mappings[row['path']] if row['path'] in mappings else c/'source'/row['path']
  assert q.stat().st_size==row['bytes'] and SHA(q)==row['sha256']
 puts={};put_count=0
 for e in d['s3_events']:
  if e.get('method')!='PUT':continue
  assert e['status']==200
  q=base/'uploaded-objects'/Path(e['body_path']).name
  assert q.stat().st_size==e['bytes'] and SHA(q)==e['sha256']
  if e['key'] in puts:assert puts[e['key']]['sha256']==e['sha256']
  puts[e['key']]=dict(e,local_file=str(q));put_count+=1
 rounds=d['sequential_rounds'];assert len(rounds)==20;rows=[];vm=[]
 for number,r in enumerate(rounds,1):
  assert r['round']==number and r['helper_receipt_settled'] and not r['helper_receipt_incomplete'] and r['workspace_removed_after_receipt']
  t=r['trace_index_before_runtime_done'];late=r['late_receipt'];worker=r['worker_before_runtime_done'];over=r['simultaneous_pressure_overlap']
  assert t['complete'] and not t['failure_reasons'] and t['rejected_events']==0 and t['open_spans']==0 and t['configured_producer_wait_ms']==100
  assert worker['heap']['capacity_bytes']==16777216 and worker['heap']['denied_allocations']==0
  assert late['status']=='COMPLETE' and late['trace_complete'] and late['archive_complete'] and late['resources_complete'] and late['final_workspace_cleanup']
  assert late['attempt_id']==r['attempt_id'] and late['aws_request_id']==r['request_id'] and late['artifact_prefix']==r['artifact_prefix']
  assert t['metadata']=={'supplemental-pressure-bounded-metadata':f'round-{number}-'+'m'*(128*1024-16)}
  assert over['verified'];samples=over['helper_vm_samples_during_held_put'];assert samples and all(x['vmsize_kib']<=40960 for x in samples);vm.extend(x['vmsize_kib'] for x in samples)
  for key,item in r['verified_uploaded_artifacts'].items():assert puts[key]['sha256']==item['sha256'] and puts[key]['bytes']==item['bytes']
  for item in late['artifacts']:assert puts[item['key']]['sha256']==item['sha256'] and puts[item['key']]['bytes']==item['bytes']
  seq=[];spans=set()
  for chunk in t['chunks']:
   key=chunk.get('key') or r['artifact_prefix']+'/trace/'+chunk['filename'];e=puts[key];q=Path(e['local_file']);assert e['sha256']==chunk['sha256'] and e['bytes']==chunk['bytes']
   with q.open('rb') as f:
    assert f.read(8)==b'GTRACE3\0';data=f.read()
   assert len(data)%176==0;decoded=list(record.iter_unpack(data));assert len(decoded)==chunk['events']
   assert decoded[0][0]==chunk['first_sequence'] and decoded[-1][0]==chunk['last_sequence']
   for ident,span,kind in decoded:
    seq.append(ident)
    if kind==1 and span:assert span not in spans;spans.add(span)
    elif kind==2 and span:assert span in spans;spans.remove(span)
  assert not spans and sorted(seq)==list(range(t['written_events'])) and len(seq)==t['attempted_events']
  rows.append({'round':number,'events':len(seq),'chunks':len(t['chunks']),'sampler_clock_domain':late['sampler_summary']['clock_domain'],'worker_pid':worker['worker_pid'],'worker_start_ticks':worker['worker_start_ticks']})
 assert len({x['sampler_clock_domain'] for x in rows})==20
 results[str(n)]={'report_sha256':SHA(p),'helper_sha256':helper,'rounds':rows,'verified_puts':put_count,'sampled_helper_vmsize_kib_min':min(vm),'sampled_helper_vmsize_kib_max':max(vm),'scope':'local synthetic warm-repeat diagnostic; not AWS reproduction or main campaign admission'}
out=B/'warm20-pair-audit-v1.json'
with out.open('x') as f:json.dump({'status':'PASS_PAIRED_LOCAL_WARM20_DIAGNOSTICS','runs':results,'admission_eligible':False},f,indent=2)
print(json.dumps({n:{k:v for k,v in r.items() if k!='rounds'} for n,r in results.items()}))
