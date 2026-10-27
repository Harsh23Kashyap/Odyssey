import sys,json,pathlib,hashlib,collections
root=pathlib.Path.cwd();out=root/'evidence/reports/meeting-parquet-page-v1';sys.path.insert(0,str(root/'python'));import trace_reader
idx=json.loads((out/'trace-index.json').read_text());receipts=json.loads((out/'get-receipts.json').read_text());part=dict(idx);part['chunks']=[c for c in idx['chunks'] if c['ordinal'] in [r['ordinal'] for r in receipts]]
events=list(trace_reader.events(out,part));pages=collections.defaultdict(list)
for e in events:
 if e['page_id'] is not None:pages[e['page_id']].append(e)
for page,ev in pages.items():
 names=collections.defaultdict(list)
 for e in ev:names[e['boundary']].append(e)
 required=['parquet.page.reader_ordinal','parquet.page.native_type','parquet.page.offsets','parquet.page.sizes','parquet.codec.bytes']
 if not all(len(names[n])==1 for n in required):continue
 spans=collections.defaultdict(list)
 for e in names['parquet.codec.decompress']:spans[e['span_id']].append(e)
 pairs=[sorted(v,key=lambda e:e['kind']) for v in spans.values() if len(v)==2 and {e['kind'] for e in v}=={1,2}]
 if len(pairs)!=1:continue
 b,e=pairs[0]
 if e['outcome'] not in (1,2) or e['offset_ns']<b['offset_ns'] or e['duration_ns']<0:continue
 key=f"parquet/column/Some({b['file_id']})/{b['column_id']}";filekey=f"parquet/file/{b['file_id']}"
 result={'scope':'ONE_COMPLETE_PAGE_FROM_THREE_CHUNK_SUBSET_NOT_FULL_TRACE_REAUDIT','attempt_id':idx['invocation_id'],'clock_domain':'worker:'+idx['invocation_id'],'clock_origin_unix_ns':idx['clock_origin_unix_ns'],'page_id':page,'codec_metadata':idx['metadata'].get(key),'file_metadata':idx['metadata'].get(filekey),'codec_duration_ns':e['duration_ns'],'codec_input_bytes':names['parquet.codec.bytes'][0]['value_a'],'codec_output_bytes':names['parquet.codec.bytes'][0]['value_b'],'events':ev,'source_trace_reader_sha256':hashlib.sha256((root/'python/trace_reader.py').read_bytes()).hexdigest(),'downloaded_total_bytes':sum(x['bytes'] for x in receipts)}
 (out/'selected-page.json').write_text(json.dumps(result,indent=2)+'\n');print({k:v for k,v in result.items() if k not in ['events','file_metadata']});break
else:print('NO_COMPLETE_PAGE_PAIR_IN_BOUNDED_SUBSET')
