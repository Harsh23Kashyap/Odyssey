import hashlib, json, pathlib, re
BASE = pathlib.Path(__file__).resolve().parents[4]
IMPORT = BASE / "evidence/historical-import/v2"
INDEX_PATH = IMPORT / "index.json"
MANIFEST_PATH = BASE / "evidence/historical-import/EXPORT-MANIFEST.json"
INDEX = json.loads(INDEX_PATH.read_text())
EXPORT = json.loads(MANIFEST_PATH.read_text())
LEDGER = next(x for x in INDEX["ledgers"] if x["path"].endswith("discovery.jsonl"))
SOURCE = pathlib.Path(LEDGER["original_path"])
TARGET_ATTEMPT = "b7818653-12d2-465f-b06d-fb3a1187060f"
def sha_file(p):
 h=hashlib.sha256(); n=0
 with p.open("rb") as f:
  while True:
   b=f.read(1<<20)
   if not b: break
   h.update(b); n+=len(b)
 return h.hexdigest(),n
source_hash,source_bytes=sha_file(SOURCE)
if (source_hash,source_bytes)!=(LEDGER["sha256"],LEDGER["bytes"]): raise SystemExit("SOURCE_LEDGER_IDENTITY_MISMATCH")
source_stat=SOURCE.stat(); selected={}; pending={}
with SOURCE.open("rb") as f:
 for line_no,line in enumerate(f,1):
  obj=json.loads(line); aid=obj.get("attempt_id")
  if aid!=TARGET_ATTEMPT: continue
  if obj.get("record_type")=="DISPATCH": selected["dispatch"]={"line_number":line_no,"line_sha256":hashlib.sha256(line).hexdigest(),"record":obj}
  elif obj.get("record_type")=="OBSERVATION": selected["observation"]={"line_number":line_no,"line_sha256":hashlib.sha256(line).hexdigest(),"record":obj}
if (SOURCE.stat().st_size,SOURCE.stat().st_mtime_ns)!=(source_stat.st_size,source_stat.st_mtime_ns): raise SystemExit("SOURCE_CHANGED_DURING_EXTRACT")
if set(selected)!={"dispatch","observation"}: raise SystemExit("JOIN_RECORD_MISSING")
dispatch=selected["dispatch"]["record"]; outer=selected["observation"]["record"]; obs=outer["observation"]; payload=obs["payload"]
if dispatch["request"]["attempt_id"]!=obs["attempt_id"] or dispatch["request"]["cell_id"]!=obs["cell_id"]: raise SystemExit("JOIN_KEY_MISMATCH")
pattern=re.compile(r"elapsed|time|duration|timestamp|build|probe|repartition|decode",re.I)
operator_rows=[]
for node in payload.get("operator_metrics",[]):
 timers=[]
 for m in node.get("metrics",[]):
  if not pattern.search(m.get("name","")): continue
  unit="epoch_ns" if m.get("name") in ("start_timestamp","end_timestamp") else "ns"
  timers.append({"raw_metric_name":m.get("name"),"raw_value":m.get("value"),"display":m.get("display"),"unit":unit,"partition":m.get("partition"),"labels":m.get("labels",[])})
 if timers: operator_rows.append({"raw_operator_name":node.get("name"),"node_id":node.get("node_id"),"parent_id":node.get("parent_id"),"timers":timers})
manifest_metric=next(x for x in EXPORT["payload_files"] if x["path"].endswith("operator-metrics.jsonl"))
missing_checks=[str(IMPORT/"operator-metrics.jsonl"),str(pathlib.Path(INDEX["source_root"])/"evidence/historical/v2/operator-metrics.jsonl")]
code_path=pathlib.Path(__file__); code_sha,_=sha_file(code_path)
req=dispatch["request"]; spec=payload.get("spec",{}); func=dispatch["function"]["configuration"]
receipt={"schema":"historical-v2-raw-ledger-worked-example-v1","evidence_scope":"historical-v2 only","example_kind":"raw dispatch-observation join; not normalized operator-metrics import","join_key":{"attempt_id":req["attempt_id"],"cell_id":req["cell_id"]},"query_and_variant":{"campaign_id":req["campaign_id"],"block_id":req["block_id"],"mode":req["mode"],"query":req["query"],"scale_factor":req["scale_factor"],"target_partitions":req["target_partitions"],"cohort":outer.get("cohort")},"resource":{"function_name":func["FunctionName"],"function_arn":func["FunctionArn"],"memory_mb":func["MemorySize"],"actual_memory_mb":obs.get("actual_memory_mb"),"runtime":func["Runtime"],"architecture":func["Architectures"],"function_code_sha256_base64":func["CodeSha256"]},"identities":{"input_manifest_sha256":req["input_manifest_sha256"],"input_identity":payload.get("input_identity"),"frozen_model_sha256":payload.get("frozen_model_sha256"),"plan_sha256":payload.get("plan_sha256"),"sql_sha256":payload.get("sql_sha256"),"artifact_key":payload.get("artifact_key"),"artifact_sha256":payload.get("artifact_sha256"),"artifact_full_verified_in_original_record":payload.get("full_artifact_verified"),"request_id":obs.get("request_id"),"process_uuid":obs.get("process_uuid")},"source_provenance":{"source_index_path":str(BASE/"evidence/historical/v2/index.json"),"source_index_sha256":hashlib.sha256((BASE/"evidence/historical/v2/index.json").read_bytes()).hexdigest(),"import_index_path":str(INDEX_PATH),"import_index_sha256":hashlib.sha256(INDEX_PATH.read_bytes()).hexdigest(),"export_manifest_path":str(MANIFEST_PATH),"export_manifest_sha256":hashlib.sha256(MANIFEST_PATH.read_bytes()).hexdigest(),"raw_source_file":str(SOURCE),"raw_source_bytes":source_bytes,"raw_source_sha256":source_hash,"raw_source_record_type":"JSONL; no archive-member identity","dispatch_record":{"line_number":selected["dispatch"]["line_number"],"line_sha256":selected["dispatch"]["line_sha256"]},"observation_record":{"line_number":selected["observation"]["line_number"],"line_sha256":selected["observation"]["line_sha256"]},"transform_code_path":str(code_path),"transform_code_sha256":code_sha},"raw_observation_timers":{"operator_metric_container":"payload.operator_metrics","metric_value_unit":"nanoseconds for duration metrics; epoch nanoseconds for start/end timestamps","operators":operator_rows,"native_build_probe_repartition_fields":{"build_time":"present on HashJoinExec operator rows","probe_time":"absent from this record","repartition_time":"present on RepartitionExec operator rows","semantics":"DataFusion operator metrics, not separate OS-native instrumentation"}},"wall_and_cpu":{"lambda_platform_duration_ms":outer.get("platform",{}).get("duration_ms"),"lambda_billed_duration_ms":outer.get("platform",{}).get("billed_duration_ms"),"controller_round_trip_ns":outer.get("controller_round_trip_ns"),"handler_total_ns":obs.get("handler_total_ns"),"os_cpu_time":"not recorded in selected source record"},"semantics_and_limits":{"operator_timers_may_overlap":True,"operator_timer_values_must_not_be_summed":True,"decode_ns":payload.get("decode_ns"),"decode_status":payload.get("decode_status"),"direct_decompression_claim":False,"feature_repartitions":payload.get("features",{}).get("repartitions"),"feature_joins":payload.get("features",{}).get("joins"),"normalized_operator_metrics_import":{"expected_path":manifest_metric["path"],"expected_bytes":manifest_metric["bytes"],"expected_sha256":manifest_metric["sha256"],"checked_paths":[{"path":p,"exists":pathlib.Path(p).is_file()} for p in missing_checks],"status":"MISSING_LOCALLY; no normalized stream example claimed"}}}
out=pathlib.Path(__file__).resolve().parent
(out/"worked-example.json").write_text(json.dumps(receipt,indent=2,sort_keys=True)+"\n")
fragment="Historical v2 raw-ledger join (Q3, SF1, 3072 MiB, two target partitions; CONDITIONING): attempt `b7818653-12d2-465f-b06d-fb3a1187060f`, cell `Q3-sf1-m3072-n2`, joined by attempt/cell across discovery JSONL lines 25–26. The original indexed discovery ledger (109,173,460 bytes; SHA-256 `95ca824f…5f016cd`) was fully hashed and stable by size/mtime during selection. `HashJoinExec` rows expose `build_time` and `join_time`; `RepartitionExec` rows expose `fetch_time`, `repartition_time`, and `send_time` labeled by `outputPartition`. Values are nanoseconds; partition IDs and labels are retained per metric in `worked-example.json`. Operator times can overlap and must not be summed. Lambda wall duration was 4299.64 ms, handler total 4,295,788,017 ns, controller round trip 4,555,733,792 ns; OS CPU is absent. This record has 2 joins and 1 repartition. `decode_ns=null` / `NOT_INSTRUMENTED`, so no direct decompression claim is supported. The separately indexed normalized operator-metrics stream (764,802,755 bytes; SHA-256 `2f8c8f6a…cc5f7965`) is missing at both its imported and source-index-implied paths; this example uses only the verified raw observation."
(out/"journal-fragment.md").write_text(fragment)
print(json.dumps({"receipt":str(out/"worked-example.json"),"journal_fragment":str(out/"journal-fragment.md"),"transform_code":str(code_path),"transform_code_sha256":code_sha,"source_sha256":source_hash,"source_bytes":source_bytes,"record_lines":{k:v["line_number"] for k,v in selected.items()}},sort_keys=True))
