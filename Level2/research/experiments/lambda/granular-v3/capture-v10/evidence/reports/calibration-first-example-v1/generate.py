from pathlib import Path
import hashlib,json
r=Path.cwd();aid='9b7319f1-24a0-4d19-9223-006f030d6ad3';ledger=r/'evidence/raw/calibration.jsonl'
rows=[json.loads(x) for x in ledger.read_text().splitlines()];matches=[v for v in rows if v.get('record_type')=='OUTCOME' and v.get('attempt_id')==aid];assert len(matches)==1
v=matches[0];o=v['observation'];s=o['model_stages_ns'];assert v['qualification']['benchmark_eligible'] and o['mode']=='fetch_only' and o['lifecycle']=='cold'
parts={k:value for k,value in s.items() if k!='handler_ns'};assert sum(parts.values())==s['handler_ns']
inputs=o['effective_inputs'];total=sum(x['size_bytes'] for x in inputs)
proof={'scope':'ONE_COLD_FETCH_ONLY_ILLUSTRATION_NOT_RETAINED_WARM_OR_SQL_RESULT','attempt_id':aid,'cell_id':v['cell_id'],'request_id':o['request_id'],'mode':o['mode'],'lifecycle':o['lifecycle'],'boundary':o['model_target_boundary'],'total_input_bytes':total,'model_stages_ns':s,'input_tables':[x['table'] for x in inputs],'outcome_record_sha256':hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':')).encode()).hexdigest(),'predicted':False,'sql_executed':False}
out=r/'evidence/reports/calibration-first-example-v1/example.json'
with out.open('x') as f:json.dump(proof,f,sort_keys=True,indent=2);f.write('\n')
text='\n\n### Worked real example — transfer calibration before SQL\n\nAttempt `'+aid+'` selected Q3/SF2 input files at3,072MB and one target partition. Its mode was **fetch_only**: we downloaded and verified customer, lineitem and orders, but did not execute Q3. The files total **'+f'{total:,}'+' bytes**. This was a **cold lifecycle** observation, retained as evidence and conditioning rather than presented as a retained warm result.\n\n| Directly measured disjoint stage | Integer nanoseconds | Seconds |\n|---|---:|---:|\n'
for k,value in parts.items():text+='| `'+k+'` | '+f'{value:,}'+' | '+f'{value/1e9:.9f}'+' |\n'
text+='| Application handler total | '+f'{s["handler_ns"]:,}'+' | '+f'{s["handler_ns"]/1e9:.9f}'+' |\n\nThe disjoint stages add exactly to the application total in integer nanoseconds. Fetch is the overall transfer makespan with up to two concurrent downloads; individual object timers can overlap and must not be summed as sequential time. Verification is the separate local checksum pass. The finalization suffix belongs to the declared application boundary. Cold initialization, AWS billed duration and controller round trip are separate boundaries. This is one observation explaining the instruments, not a runtime prediction, average performance claim or SQL result.\n\nThe reproducing producer is `capture-v10/evidence/reports/calibration-first-example-v1/generate.py`; its exact input record identity and output are saved in `example.json`.\n'
with (r.parent/'ENGINEERING-JOURNAL.md').open('a') as f:f.write(text)
print(json.dumps(proof,sort_keys=True))
