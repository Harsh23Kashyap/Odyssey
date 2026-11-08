from pathlib import Path
import hashlib,json,os,datetime
r=Path(__file__).resolve().parents[1]
p=r/'Q/real-readiness-worked-examples-v1/real-readiness-worked-examples-v1.json'
raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()=='437b2aff14aca4680630c7f099e9bb265cb3438b98eeb62f7ec1d3e030e67393'
x=json.loads(raw);q3=next(e for e in x['examples'] if e['cell_id']=='Q3-sf1-m10240-n1')
assert all(q3['accepted_qualifications'].values())
q=r/'Q/real-readiness-journal-integration-v1';q.mkdir()
text="""
## Real traced Lambda example: Q3 at SF1, 10,240 MB and one partition

This is an accepted current readiness observation, not a discovery/model result. Attempt `01669a62-8b04-400e-8158-75af3a5562b7` returned ten correct rows, with all 209,454 attempted events encoded and written, zero rejected events and zero open spans. Its request ID joins to AWS REPORT duration 10,536.04 ms and billed duration 10,537 ms. Configured memory was 10,240 MB; AWS reported maximum used memory of 3,023 MB.

| Boundary or stage | Observed elapsed time |
|---|---:|
| Application future, including finalization suffix | 8,291.894 ms |
| Handler prefix before finalization suffix | 5,954.990 ms |
| S3 fetch stage | 3,582.226 ms |
| Input verification | 1,310.061 ms |
| Query collection | 843.446 ms |
| Application finalization suffix | 2,336.904 ms |

The whole application, handler prefix, query stage and AWS REPORT have different boundaries. The rows overlap hierarchically and must not all be added. These are elapsed durations, not CPU measurements. The historical `sequential_stage_observations_ns.handler_ns` field represents the prefix in this observation; the explicit application-future boundary is the complete application duration. Platform overhead cannot be attributed to a specific mechanism from the difference alone.

The join at plan node 4 reports 3,241,776 input rows, 30,519 output rows, 161.376 ms build time and 351.315 ms elapsed compute. These native metrics describe overlapping elapsed work, so build time is not an extra additive wall-time stage. The complete plan and raw observation remain necessary to interpret build/probe sides and partition context.

One verified trace chunk contains page 41020 in row group 27: 44,521 compressed bytes, 44,515 uncompressed bytes, and a 9,194 ns (9.194 microsecond) decompression span. Associated value-decoder observations record 4,416 requested and produced values. This is one page, not the query's total decompression cost. The page event lacks a codec-name field; codec identity remains unavailable in this example pending an exact metadata join. The slightly larger compressed payload is retained as observed, without assuming that compression always saves bytes.

[Machine examples and exact source identities](capture-v10/Q/real-readiness-worked-examples-v1/real-readiness-worked-examples-v1.json) include a second accepted Q6 scan example, raw ledger line references, platform event IDs, trace completeness and a full-SHA-verified page chunk. The example preparation used two bounded S3 reads and no Lambda invocation. This worked example does not supply fitted prediction coefficients; that remains dependent on discovery and model freezing.
"""
b=text.encode();j=r.parent/'ENGINEERING-JOURNAL.md'
with j.open('ab') as f:f.write(b);f.flush();os.fsync(f.fileno())
(q/'entry.md').write_bytes(b)
(q/'result.json').write_text(json.dumps({'status':'REAL_LAMBDA_EXAMPLE_APPENDED','source_sha256':hashlib.sha256(raw).hexdigest(),'entry_sha256':hashlib.sha256(b).hexdigest(),'created_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'model_result_claimed':False},indent=2)+'\n')
print('Real Lambda walkthrough appended')
