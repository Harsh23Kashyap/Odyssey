"""Regenerate the direct worker/application measurement catalog from current source.
This is a source inventory, not runtime qualification. No source code is modified.
"""
from pathlib import Path
import hashlib,json,re
ROOT=Path(__file__).resolve().parents[1]
SOURCES=('src/application_timing.rs','src/input_verification.rs','src/s3.rs','src/bin/bootstrap.rs','src/lib.rs')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def location(path,token):
 text=(ROOT/path).read_text();match=re.search(r'\s*'.join(re.escape(part) for part in token.split()),text)
 if match is None:raise ValueError('SOURCE_ANCHOR_MISSING:'+path+':'+token)
 offset=match.start()
 return {'path':path,'line':text.count('\n',0,offset)+1,'sha256':sha(ROOT/path),'anchor':token}
def entry(name,path,token,start,end,unit='nanoseconds',semantics='Direct monotonic elapsed; not pure CPU',availability='MEASURED if reached; null if not reached',overlap='Nested detail; do not add again to its containing stage'):
 return dict(name=name,source=location(path,token),start=start,end=end,unit=unit,numeric_type='u64 integer' if unit=='nanoseconds' else 'declared below',semantics=semantics,availability=availability,overlap=overlap)
A='src/application_timing.rs';W='src/bin/bootstrap.rs';S='src/s3.rs';V='src/input_verification.rs'
rows=[
 entry('application_stages_ns.handler_ns',A,'let full = ns(end.duration_since(self.start))','Shared Instant immediately before Worker::invoke await','First Instant immediately after that future returns','nanoseconds',overlap='Full application wall. Contains prefix plus directly measured finalization suffix; excludes observer publication and runtime response.'),
 entry('application_stages_ns.handler_prefix_ns',A,'let prefix = slot','Same shared application start Instant','Exactly saved prefix checkpoint after input/spill cleanup',overlap='Compatibility prefix. Contains old disjoint worker stages; never add prefix to those components.'),
 entry('application_stages_ns.finalization_suffix_ns',A,'let suffix = slot','Exactly saved prefix endpoint','Same outer completion endpoint as full handler',overlap='Disjoint from prefix, includes prefix resource sample, sampler stop, recorder seal, artifact publication and final cleanup inside invoke.'),
 entry('application_start/prefix/end_offset_ns',A,'application_prefix_offset_ns','Invocation observer origin before pre-invoke resource sample','Respective same-anchor endpoint','nanoseconds',semantics='Offsets, not durations. end-start=full; prefix-start=prefix; end-prefix=suffix.',overlap='Do not sum offsets.'),
 entry('resource_checkpoints.duration_ns',A,'fn checkpoint','Before resources::snapshot','Immediately after snapshot returns',semantics='Three bounded raw process/cgroup/rusage checkpoints, not query-isolated CPU. before/after samples outside application; prefix sample inside suffix.'),
 entry('application_completion_observer.serialize_ns',W,'let encoded = serde_json::to_vec(value)','Before one serialization of completion JSON','After serialization result',overlap='Outside application target; includes only completion serialization.'),
 entry('application_completion_observer.publish_ns',W,'let uploaded =','Before conditional completion PUT/reconciliation','After put_immutable returns success/error',overlap='Outside application target; SDK retries included, transport/per-call work not decomposed here.'),
 entry('application_completion_observer.marker_ns',W,'let marker_start','Before local advisory marker publication','After write/fsync/rename/directoryfsync result',overlap='Outside application. Returned response can contain this value; marker cannot contain its own completed duration.'),
 entry('s3.objects.headers_ns',S,'record["headers_ns"]','Immediately before GetObject.send await','Immediately after result, including failure',overlap='Per object; contains SDK attempts. Concurrent object elapsed values overlap.'),
 entry('s3.objects.local_create_ns',S,'record["local_create_ns"]','Before asynchronous local File::create','After success/error result',overlap='Inside object duration; failed call retained.'),
 entry('s3.objects.body_read_ns',S,'record["body_read_ns"] = json!','Before each timeout(reader.read) await','After each success/error/timeout result',semantics='Sum of sequential awaited body-read calls including EOF and failed call. Not pure network time.'),
 entry('s3.objects.local_write_ns',S,'record["local_write_ns"] = json!','Before each write_all await','After each success/error result',semantics='Sum of sequential write_all elapsed intervals; may include several OS writes.'),
 entry('s3.objects.local_flush_ns',S,'record["local_flush_ns"] = json!','Before local flush await','After success/error result'),
 entry('s3.objects.failure.duration_ns',S,'fn input_io_failure','Direct failed IO call start','Same failed call completion sample',semantics='Read/write/create/flush failure elapsed. Error kind/raw OS error retained. SDK header failure has separate direct elapsed.'),
 entry('s3.objects.failed_call_partial_bytes',S,'failed_call_partial_bytes','Failed read or write_all operation','Error result','bytes',semantics='Null, explicitly unknown because the error API does not expose partial bytes. bytes/written_bytes count successfully returned/read or fully written prefix only.',availability='UNAVAILABLE on error, never inferred zero'),
 entry('input_verification.duration_ns',V,'record["duration_ns"]','Per-file verification start','After ordinary success/failure evidence assembled',overlap='Inclusive per-file wall within input_verify stage.'),
 entry('input_verification.metadata_ns',V,'record["metadata_ns"]','Before filesystem metadata await','After metadata success/error'),
 entry('input_verification.size_check_ns',V,'record["size_check_ns"]','Before expected/actual length comparison','After boolean comparison'),
 entry('input_verification.open_ns',V,'record["open_ns"]','Before File::open await','After success/error result'),
 entry('input_verification.read_ns',V,'record["read_ns"]','Before each file read await','After returned count/error',semantics='Sum of sequential read calls including EOF and failure. Successful byte prefix retained; checksum null if incomplete.'),
 entry('input_verification.hash_ns',V,'record["hash_ns"]','Before each SHA256 update and its trace scope','After update scope',semantics='Sum of synchronous updates; separate finalize cost. Empty input with no updates has null, not fabricated measured zero.'),
 entry('input_verification.hash_finalize_ns',V,'record["hash_finalize_ns"]','Before finalize plus hex formatting','After finalize plus hex formatting'),
 entry('input_verification.checksum_compare_ns',V,'record["checksum_compare_ns"]','Before actual/expected SHA256 comparison','After boolean comparison'),
 entry('input_verification.failure.duration_ns',V,'fn failure','Failing operation start','Failing operation result',semantics='Typed failed-call elapsed retained before propagation. Completed earlier files remain in InputVerificationError.records and saved failure observation.'),
]
hooks=[]
pattern=r'(?:ctx\.event|granular_trace::span|ctx\.instrument)\s*\(\s*"([^"]+)"'
for source in SOURCES:
 text=(ROOT/source).read_text()
 for match in re.finditer(pattern,text):
  name=match.group(1)
  if name.startswith(('s3.','input.verify.')):
   hooks.append({'boundary':name,'source':{'path':source,'line':text.count('\n',0,match.start())+1,'sha256':sha(ROOT/source)},'event_semantics':'Read/write result events carry known count or requested count in value_a and direct elapsed ns in value_b. On failure a zero read payload is not a measured transferred-byte count; structured failure fields retain unknown partial bytes. Async scopes are inclusive and can overlap.'})
catalog={'schema_version':3,'contract':'r10-worker-direct-measurements-v1','application_timing_contract':'application-future-wall-v1','admission':'SOURCE_INVENTORY_REQUIRES_CURRENT_RUNTIME_QUALIFICATION','source_identities':[{'path':p,'sha256':sha(ROOT/p)}for p in SOURCES],'generator':{'path':str(Path(__file__).relative_to(ROOT)),'sha256':sha(Path(__file__))},'measurements':rows,'hook_locations':hooks,'returned_checksum_fields':['checksum_crc32','checksum_crc32_c','checksum_crc64_nvme','checksum_sha1','checksum_sha256','checksum_sha512','checksum_md5','checksum_xxhash64','checksum_xxhash3','checksum_xxhash128','checksum_type'],'checksum_semantics':'Pinned SDK returned strings/null; independent full-file SHA256 remains separate. Historical unrecorded algorithms are unknown, not retroactively absent.','failure_identity':'Input file ordinal matches S3 object ordinal; table/key/expected SHA in per-file records. Structured failure records are authoritative even when a generic future span ends Returned.','availability':'Full completion measured only when awaited application returns. Process kill/missing response+remote completion cannot become zero. Prefix/suffix null before checkpoint. Optional/resource records preserve absent/partial/oversize states. The R10 shared telemetry reservation pool is separately versioned and explicitly not a physical RSS cap.'}
path=ROOT/'config/worker-measurement-catalog.json';path.write_text(json.dumps(catalog,indent=2)+'\n')
vpath=ROOT/'vendor/instrumented-hook-catalog.json';v=json.loads(vpath.read_text());v['worker_catalog']={'path':str(path.relative_to(ROOT)),'sha256':sha(path),'scope':'Separate direct worker/application boundaries; pinned vendor hook inventory unchanged.'};vpath.write_text(json.dumps(v,indent=2)+'\n')
print(json.dumps({'measurements':len(rows),'worker_hook_locations':len(hooks),'catalog_sha256':sha(path)}))
