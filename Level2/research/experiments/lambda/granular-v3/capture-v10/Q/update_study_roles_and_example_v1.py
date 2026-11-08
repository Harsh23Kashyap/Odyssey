from pathlib import Path
import hashlib,json,os
r=Path(__file__).resolve().parents[1];repo=r.parents[5];p=repo/'Level2/reports/study-guide/edinburgh-study-guide.html';q=r/'Q/study-role-and-real-page-checkpoint-v1';q.mkdir()
raw=p.read_bytes();text=raw.decode()
old='Calibration recertification records 47 complete and one exhausted cell, with archive audit closed. Calibration platform-evidence collection is running; its gate has not yet passed.'
new='Calibration recertification records 47 complete and one exhausted cell, with archive audit closed. Its platform gate has now passed for all 261 current-cohort attempts; historical missing evidence remains explicit. The current W/T role manifests are installed and pass active strict loaders for 12 output cells and 112 operator bindings after two fresh qualified configuration readbacks. Ordinary qualification must still bind those roles before auxiliary dispatch. Operator mapping passed; the normal overhead block is continuing after a successful bounded attempt.'
assert text.count(old)==1;text=text.replace(old,new)
anchor='<p id="checkpoint-w16-20261107">';assert text.count(anchor)==1
addition='<p id="real-lambda-page-example-20261108"><b>Real Lambda trace example:</b> Current Q3 at SF1, 10,240 MB and one partition returned ten correct rows. Application-future elapsed time was 8,291.894 ms, S3 fetch 3,582.226 ms, input verification 1,310.061 ms and query collection 843.446 ms; AWS REPORT duration was 10,536.04 ms. These are different, nested boundaries and must not all be added. A joined lineitem/l_extendedprice page has SNAPPY codec metadata, 44,521 compressed bytes, 44,515 uncompressed bytes and a 9,194 ns codec span, with 4,416 non-null values requested and decoded. This is one page, not total query decompression or CPU time. <a href="../../research/experiments/lambda/granular-v3/capture-v10/Q/real-readiness-worked-examples-v2/real-readiness-worked-examples-v2.json">Exact trace identities and source evidence</a>.</p>'
text=text.replace(anchor,addition+anchor)
(q/'before.html').write_bytes(raw)
updated=text.encode()
with p.open('wb') as f:f.write(updated);f.flush();os.fsync(f.fileno())
(q/'result.json').write_text(json.dumps({'status':'STUDY_CHECKPOINT_AND_REAL_TRACE_EXAMPLE_UPDATED','before_sha256':hashlib.sha256(raw).hexdigest(),'after_sha256':hashlib.sha256(updated).hexdigest(),'qualification_admission_claimed':False,'model_result_claimed':False},indent=2)+'\n')
print('Study guide updated with current gates and real traced page')
