import pathlib,json,hashlib,re,html,datetime
from decimal import Decimal
Q=pathlib.Path(__file__).resolve().parent;CAP=Q.parents[2];REPO=CAP.parents[5]
# Resolve the known study file from the project root, independent of invocation cwd.
repo=next(p for p in CAP.parents if (p/'Level2/reports/study-guide/edinburgh-study-guide.html').is_file())
h=repo/'Level2/reports/study-guide/edinburgh-study-guide.html';s=h.read_text();x=json.loads((Q/'result-v3.json').read_text());root=next(r for r in x['root_build_spans'] if r['partition_id']==0)
base='../../research/experiments/lambda/granular-v3/capture-v10/Q/worked-join-example-20261110-v1/direct-build-paired-v1/'
rows=[('Async collect and construct, partition 0',f'{Decimal(root["elapsed_ns"])/1000000:.6f} ms','Unavailable for this async span')]
labels={'join.build.hash_and_insert':'One build batch: hash and insert','join.build.evaluate_keys':'Nested key evaluation','join.build.hash_keys':'Nested key hashing','join.build.table_insert':'Nested hash-table insertion'}
for row in x['example_hash_batch_tree']:
 rows.append((labels[row['boundary']],f'{Decimal(row["elapsed_ns"])/1000:.3f} µs',f'{Decimal(row["thread_cpu_ns"])/1000:.3f} µs'))
table='<table><thead><tr><th>Build boundary</th><th>Elapsed duration</th><th>Thread CPU duration</th></tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+html.escape(v)+'</td>' for v in row)+'</tr>' for row in rows)+'</tbody></table>'
section='<div id="granular-direct-build-20261110"><h4>The build phase of the same join</h4><p>Direct begin/end records identify HashJoinExec node 33 building its input before the probe below. The row counters sum to <strong>54,573 rows in partition 0</strong>, matching its native build-input metric, and 54,209 rows in partition 1. The smaller synchronous spans below describe one build batch; they are nested inside the broader asynchronous build.</p>'+table+'<p>The asynchronous span includes collecting input and waiting for its stream. DataFusion’s native partition-0 <code>build_time</code> is 2.936725 ms: its timer surrounds each synchronous poll of the build future, so it measures a different scope. Neither elapsed value is exclusive CPU time. Thread CPU is reported separately for the synchronous spans. Partition 1 begins its async span on thread 9 and ends on thread 10; a single-thread CPU delta is unavailable for that async span. Nested timings are inclusive and are not added to their parents.</p><p><a href="'+base+'result-v3.json">Paired build evidence and identities</a> · <a href="'+base+'source-semantics.json">Frozen-source timer definitions</a>.</p></div>'
assert 'id="granular-direct-build-20261110"' not in s
marker='<h4>A join probe and its output</h4>';assert s.count(marker)==1;s=s.replace(marker,section+marker,1)
old='The separate native build metrics have a broader scope; direct build events are still needed for the complete build-to-probe walkthrough.'
new='The build phase above and this probe/output tree share the invocation, node 33, partition 0 and task identity 130528. Paired records show build completion before this later probe. Each timing keeps its own boundary and time window.'
assert s.count(old)==1;s=s.replace(old,new,1)
old='The overall subjective milestone estimate remains approximately 35% done and 65% left; the revised conditional remaining time is 6–11 days, superseding earlier ranges.'
new='At the 9 November checkpoint, the subjective milestone estimate was approximately 35% done and 65% left, with a conditional 6–11-day range. The current status panel links the newer estimate.'
assert s.count(old)==1;s=s.replace(old,new,1)
pat=r'<p id="current-recorder-progress-20261110"[^>]*>.*?</p>';match=re.search(pat,s,re.S);assert match
p=match.group();tail=' <a href="../../research/experiments/lambda/granular-v3/capture-v10/Q/overall-progress-estimate-20261110-v6/estimate.json">Current planning estimate: approximately 35% done, 65% left, 7–14 days under stable access and no major repairs</a>.';p=p[:-4]+tail+'</p>';s=s[:match.start()]+p+s[match.end():]
h.write_text(s)
# Check exact displayed values and local evidence links; this is not a browser-render check.
a=s.index('<div id="granular-direct-build-20261110">');b=s.index('</div>',a)+6;fragment=s[a:b]
for row in rows:
 for value in row:assert html.escape(value) in fragment
links=re.findall(r'href="([^"]+)"',fragment)
for link in links:assert (h.parent/link).resolve().is_file()
result={'schema_version':1,'campaign_id':'lambda-granular-v3-capture-r10','status':'STUDY_BUILD_PROBE_VALUES_AND_LINKS_VERIFIED_VISUAL_UNVERIFIED','finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'html_sha256':hashlib.sha256(h.read_bytes()).hexdigest(),'build_evidence_sha256':hashlib.sha256((Q/'result-v3.json').read_bytes()).hexdigest(),'rows_from_saved_evidence':rows,'local_links_checked':links,'visual_render_verified':False,'native_or_controller_source_changed':False}
with (Q/'study-update-result.json').open('x') as f:json.dump(result,f,indent=2)
print(result['status'])
