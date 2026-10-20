from pathlib import Path
import json,re
source=Path(__file__).with_name('rust_instrumentation_patch.py').read_text()
exec(source.split("p='parquet-56.2.1/src/'")[0])
CAT=json.loads((BASE/'instrumented-hook-catalog.json').read_text())['hooks']
d='datafusion-physical-plan-50.3.0/src/'
for f,n,label in [
 ('joins/utils.rs','update_hash','join.build.hash_and_insert'),
 ('joins/utils.rs','apply_join_filter_to_indices','join.filter.evaluate'),
 ('joins/utils.rs','build_batch_from_indices','join.output.materialize'),
 ('joins/utils.rs','adjust_indices_by_join_type','join.indices.align'),
 ('joins/hash_join/stream.rs','lookup_join_hashmap','join.probe.lookup'),
 ('joins/hash_join/exec.rs','compute_bounds','join.dynamic_filter.bounds'),
 ('spill/in_progress_spill_file.rs','append_batch','spill.file.append_batch'),
 ('spill/in_progress_spill_file.rs','finish','spill.file.finish'),
 ('spill/mod.rs','write','spill.ipc.encode_write'),
]:wrap(d+f,n,label)
replace(d+'repartition/mod.rs','let result = stream.next().await;', 'let result = granular_trace::instrument_current("exchange.input.next", stream.next()).await;','exchange.input.next')
replace(d+'repartition/mod.rs','tx.send(Some(Ok(batch))).await.is_err()', 'granular_trace::instrument_current_with_ids("exchange.channel.send", granular_trace::Ids {partition:Some(partition as u64), ..Default::default()}, tx.send(Some(Ok(batch)))).await.is_err()','exchange.channel.send')
replace(d+'repartition/mod.rs','let size = batch.get_array_memory_size();','let size = batch.get_array_memory_size();\n                granular_trace::counter("exchange.output.batch", batch.num_rows() as u64, size as u64);','exchange.output.batch')
replace(d+'aggregates/row_hash.rs','self.group_values\n                .intern(group_values, &mut self.current_group_indices)?;', 'granular_trace::measure("aggregate.group.intern", || self.group_values.intern(group_values, &mut self.current_group_indices))?;','aggregate.group.intern')
replace(d+'aggregates/row_hash.rs','''acc.update_batch(
                            values,
                            group_indices,
                            opt_filter,
                            total_num_groups,
                        )?;''','''granular_trace::measure("aggregate.accumulator.update", || acc.update_batch(
                            values,
                            group_indices,
                            opt_filter,
                            total_num_groups,
                        ))?;''','aggregate.accumulator.update')
replace(d+'aggregates/row_hash.rs','acc.merge_batch(values, group_indices, None, total_num_groups)?;', 'granular_trace::measure("aggregate.accumulator.merge", || acc.merge_batch(values, group_indices, None, total_num_groups))?;','aggregate.accumulator.merge')
# Keep native counters and all trace identities; these are measured as overlapping work.
(BASE/'instrumented-hook-catalog.json').write_text(json.dumps({'schema_version':3,'admission':'SOURCE_HOOKS_ADDED_NOT_YET_ALL_EXERCISED','hooks':CAT},indent=2)+'\n')
