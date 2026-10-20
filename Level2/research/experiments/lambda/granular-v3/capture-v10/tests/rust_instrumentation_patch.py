"""Reproducible pinned-source hook edits; original SHA index is vendor/upstream-source-manifest.json.
Run once on fresh copied pinned sources. Fails rather than applying ambiguous edits.
"""
from pathlib import Path
import re,json
BASE=Path(__file__).resolve().parents[1]/'vendor'
CAT=[]
def braces(s,start):
 depth=0;i=start
 while i<len(s):
  if s.startswith('//',i):
   j=s.find('\n',i);i=len(s) if j<0 else j;continue
  if s.startswith('/*',i):
   level=1;i+=2
   while level:
    if s.startswith('/*',i):level+=1;i+=2
    elif s.startswith('*/',i):level-=1;i+=2
    else:i+=1
   continue
  if s[i]=='"':
   i+=1
   while i<len(s):
    if s[i]=='\\':i+=2
    elif s[i]=='"':i+=1;break
    else:i+=1
   continue
  if s[i]=="'":
   m=re.match(r"'(?:\\.|[^'\\\n])'",s[i:])
   if m:i+=len(m[0]);continue
  if s[i]=='{':depth+=1
  if s[i]=='}':
   depth-=1
   if depth==0:return i
  i+=1
 raise RuntimeError('unclosed body')
def wrap(rel,name,label,async_=False,ids=None,all_=False):
 p=BASE/rel;s=p.read_text();pattern=r'(?m)^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+'+name+r'(?:<[^\n]*>)?\s*\('
 matches=list(re.finditer(pattern,s));assert matches,(rel,name)
 if not all_:assert len(matches)==1,(rel,name,len(matches))
 for m in reversed(matches):
  a=s.index('{',m.end());
  semi=s.find(';',m.end(),a)
  if semi>=0:continue
  b=braces(s,a);body=s[a+1:b]
  assert 'granular_trace' not in body[:120],(rel,name,'already patched')
  if async_:
   call='instrument_current_with_ids' if ids else 'instrument_current'
   args=f'"{label}", '+(ids+', ' if ids else '')
   new='\n        granular_trace::'+call+'('+args+'async move {'+body+'\n        }).await\n    '
  else:
   generic='::<ArrayRef, _>' if label.startswith('parquet.array.') and name=='consume_batch' else ''
   new='\n        granular_trace::measure'+generic+'("'+label+'", || {'+body+'\n        })\n    '
  s=s[:a+1]+new+s[b:]
  CAT.append({'file':rel,'function':name,'boundary':label,'kind':'async_elapsed' if async_ else 'sync_inclusive','instances':1})
 p.write_text(s)
def replace(rel,old,new,label):
 p=BASE/rel;s=p.read_text();assert old in s,(rel,old[:60]);n=s.count(old);s=s.replace(old,new);p.write_text(s);CAT.append({'file':rel,'boundary':label,'instances':n,'kind':'nested_call'})
p='parquet-56.2.1/src/'
wrap(p+'arrow/async_reader/mod.rs','read_row_group','parquet.row_group.read_setup',True,'granular_trace::Ids { row_group: Some(row_group_idx as u64), ..Default::default() }')
wrap(p+'arrow/async_reader/mod.rs','fetch','parquet.column_ranges.fetch',True)
wrap(p+'arrow/arrow_reader/mod.rs','next_inner','parquet.batch.decode_to_arrow')
wrap(p+'file/serialized_reader.rs','decode_page','parquet.page.decode_setup')
wrap(p+'file/serialized_reader.rs','get_next_page','parquet.page.next')
wrap(p+'file/serialized_reader.rs','read_page_header_len','parquet.page.header_parse')
wrap(p+'file/serialized_reader.rs','read_page_header_len_from_bytes','parquet.page.header_parse_memory')
wrap(p+'column/reader.rs','read_records','parquet.column.read_records')
wrap(p+'column/reader.rs','skip_records','parquet.column.skip_records')
replace(p+'file/serialized_reader.rs','decompressor.decompress(compressed, &mut decompressed, Some(decompressed_size))?;',
'''granular_trace::counter("parquet.codec.bytes", compressed.len() as u64, decompressed_size as u64);
                granular_trace::measure("parquet.codec.decompress", || decompressor.decompress(compressed, &mut decompressed, Some(decompressed_size)))?;''','parquet.codec.decompress')
replace(p+'column/reader.rs','reader.read_rep_levels(out, remaining_records, remaining_levels)?','granular_trace::measure("parquet.level.repetition", || reader.read_rep_levels(out, remaining_records, remaining_levels))?','parquet.level.repetition')
replace(p+'column/reader.rs','reader.read_def_levels(out, levels_to_read)?','granular_trace::measure("parquet.level.definition", || reader.read_def_levels(out, levels_to_read))?','parquet.level.definition')
replace(p+'column/reader.rs','self.values_decoder.read(values, values_to_read)?','granular_trace::measure("parquet.values.decode", || self.values_decoder.read(values, values_to_read))?','parquet.values.decode')
replace(p+'arrow/async_reader/mod.rs','plan_builder.with_predicate(array_reader, predicate.as_mut())?','granular_trace::measure("parquet.predicate.decode_evaluate", || plan_builder.with_predicate(array_reader, predicate.as_mut()))?','parquet.predicate.decode_evaluate')
replace(p+'arrow/arrow_reader/mod.rs','self.array_reader.consume_batch()?','granular_trace::measure("parquet.arrow.consume_batch", || self.array_reader.consume_batch())?','parquet.arrow.consume_batch')
# Leaf and nested array readers: complete consume/read paths present in pinned crate.
for f in sorted((BASE/p/'arrow/array_reader').glob('*.rs')):
 rel=str(f.relative_to(BASE));s=f.read_text()
 for name in ['consume_batch','read_records','skip_records']:
  if re.search(r'(?m)^\s*fn '+name+r'\(',s):wrap(rel,name,'parquet.array.'+f.stem+'.'+name,all_=True)
# DataFusion meaningful internal calls; native metrics remain unchanged.
d='datafusion-physical-plan-50.3.0/src/'
for file,name,label,async_ in [
 ('joins/hash_join/exec.rs','collect_left_input','join.build.collect_and_construct',True),
 ('joins/hash_join/stream.rs','process_probe_batch','join.probe.process_batch',False),
 ('joins/hash_join/stream.rs','process_unmatched_build_batch','join.output.unmatched_build',False),
 ('aggregates/row_hash.rs','group_aggregate_batch','aggregate.group_batch',False),
 ('aggregates/row_hash.rs','emit','aggregate.emit',False),
 ('aggregates/row_hash.rs','spill','aggregate.spill',False),
 ('aggregates/row_hash.rs','spill_previous_if_necessary','aggregate.spill_decision',False),
 ('sorts/sort.rs','insert_batch','sort.insert_batch',True),
 ('sorts/sort.rs','sort','sort.finish_and_merge',True),
 ('sorts/sort.rs','consume_and_spill_append','sort.spill_append',True),
 ('sorts/sort.rs','spill_finish','sort.spill_finish',True),
 ('sorts/sort.rs','sort_and_spill_in_mem_batches','sort.sort_and_spill',True),
 ('sorts/sort.rs','in_mem_sort_stream','sort.in_memory',False),
 ('sorts/sort.rs','sort_batch','sort.batch',False),
 ('spill/spill_manager.rs','spill_record_batch_and_finish','spill.encode_write_finish',False),
 ('spill/spill_manager.rs','spill_record_batch_stream_and_return_max_batch_memory','spill.stream_write',True),
 ('spill/spill_manager.rs','read_spill_as_stream','spill.reader_setup',False),
 ('repartition/mod.rs','pull_from_input','exchange.input_task',True),
]:wrap(d+file,name,label,async_)
replace(d+'joins/hash_join/exec.rs','let single_batch = concat_batches(&schema, batches_iter)?;', 'let single_batch = granular_trace::measure("join.build.concat", || concat_batches(&schema, batches_iter))?;','join.build.concat')
replace(d+'aggregates/row_hash.rs','evaluate_group_by(&self.group_by, &batch)?','granular_trace::measure("aggregate.group_expressions", || evaluate_group_by(&self.group_by, &batch))?','aggregate.group_expressions')
replace(d+'aggregates/row_hash.rs','evaluate_many(&self.aggregate_arguments, &batch)?','granular_trace::measure("aggregate.argument_expressions", || evaluate_many(&self.aggregate_arguments, &batch))?','aggregate.argument_expressions')
replace(d+'aggregates/row_hash.rs','evaluate_optional(&self.filter_expressions, &batch)?','granular_trace::measure("aggregate.filter_expressions", || evaluate_optional(&self.filter_expressions, &batch))?','aggregate.filter_expressions')
# Preserve each filter/project/limit operator's native metrics and stream polls via execute_traced.
(BASE/'instrumented-hook-catalog.json').write_text(json.dumps({'schema_version':3,'admission':'SOURCE_HOOKS_ADDED_NOT_YET_ALL_EXERCISED','hooks':CAT},indent=2)+'\n')
