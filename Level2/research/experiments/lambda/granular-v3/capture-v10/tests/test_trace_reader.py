import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'python'))
from trace_reader import ABSENT, IDENTITY_CONTRACT, MAGIC, NAMES, RECORD, inspect


class TraceFixture:
    def __init__(self):
        self.rows=[]
        self.boundaries={}
        self.span=0

    def event(self,name,kind=4,span=0,ids=None,a=0,b=0):
        bid=self.boundaries.setdefault(name,len(self.boundaries)+1)
        row={key:0 for key in NAMES}
        row.update({key:ABSENT for key in NAMES[8:16]})
        row.update(sequence=len(self.rows),offset_ns=len(self.rows),thread_id=1,span_id=span,
                   boundary_id=bid,kind=kind,value_a=a,value_b=b)
        row.update(ids or {})
        self.rows.append(row)

    def measured(self,name,ids):
        self.span+=1
        self.event(name,1,self.span,ids)
        self.event(name,2,self.span,ids)

    def page(self,page=100,reader=10,ordinal=0,native_index=0,page_type=0):
        ids=dict(file_id=1,row_group_id=2,column_id=3,page_id=page)
        self.event('parquet.page.reader_ordinal',ids=ids,a=reader,b=ordinal)
        self.event('parquet.page.native_type',ids=ids,a=native_index,b=page_type)
        self.event('parquet.page.offsets',ids=ids,a=ABSENT,b=200+ordinal)
        self.event('parquet.page.sizes',ids=ids,a=20,b=40)
        self.measured('parquet.page.decode_setup',ids)
        self.measured('parquet.codec.decompress',ids)
        return ids

    def batch(self,batch=200,reader=20,ordinal=0):
        ids=dict(file_id=1,row_group_id=2,batch_id=batch)
        self.event('parquet.batch.reader_ordinal',ids=ids,a=reader,b=ordinal)
        self.measured('parquet.batch.decode_to_arrow',ids)
        return ids

    def audit(self,integrity_only=False):
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp)
            data=MAGIC+b''.join(RECORD.pack(*(row[key] for key in NAMES)) for row in self.rows)
            (directory/'000.gtrace').write_bytes(data)
            index={'attempted_events':len(self.rows),'written_events':len(self.rows),'complete':True,
                   'boundaries':{str(value):key for key,value in self.boundaries.items()},
                   'chunks':[{'filename':'000.gtrace','sha256':hashlib.sha256(data).hexdigest(),
                              'events':len(self.rows),'bytes':len(data)}]}
            (directory/'trace-index.json').write_text(json.dumps(index))
            return inspect(directory,integrity_only=integrity_only)


class TraceIdentityTests(unittest.TestCase):
    def test_partial_unavailable_index_returns_explicit_incomplete_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp)
            (directory/'trace-index.json').write_text(json.dumps({
                'availability':'UNAVAILABLE','complete':False,
                'failure_reasons':['status timed out; last helper state draining']}))
            result=inspect(directory)
        self.assertFalse(result['complete'])
        self.assertIsNone(result['events'])
        self.assertIsNone(result['unfinished_spans'])
        self.assertIn('trace index missing fields: attempted_events,written_events,boundaries,chunks',
                      result['errors'])
        self.assertFalse(result['identity_coverage']['complete'])

    def test_malformed_complete_index_is_not_treated_as_empty_trace(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp)
            (directory/'trace-index.json').write_text(json.dumps({'complete':True}))
            result=inspect(directory)
        self.assertFalse(result['complete'])
        self.assertIsNone(result['events'])
        self.assertIn('trace index missing fields: attempted_events,written_events,boundaries,chunks',
                      result['errors'])

    def test_dictionary_and_first_data_page_have_distinct_identity_despite_same_native_index(self):
        fixture=TraceFixture()
        fixture.page(100,ordinal=0,native_index=0,page_type=2)
        ids=fixture.page(101,ordinal=1,native_index=0,page_type=0)
        fixture.measured('parquet.values.decode',ids)
        fixture.measured('parquet.level.definition',ids)
        result=fixture.audit()
        self.assertTrue(result['complete'],result)
        self.assertEqual(result['identity_coverage']['distinct_pages'],2)
        self.assertEqual(result['identity_coverage']['contract'],IDENTITY_CONTRACT)

    def test_page_identity_collision_is_rejected(self):
        fixture=TraceFixture();fixture.page(100,ordinal=0,page_type=2);fixture.page(100,ordinal=1)
        result=fixture.audit()
        self.assertFalse(result['complete'])
        self.assertIn('PAGE_METADATA_MISSING_OR_DUPLICATED',result['identity_coverage']['errors'])

    def test_reader_ordinal_collision_is_rejected_even_with_different_page_ids(self):
        fixture=TraceFixture();fixture.page(100);fixture.page(101)
        self.assertIn('PAGE_READER_ORDINAL_REUSED',fixture.audit()['identity_coverage']['errors'])

    def test_values_require_column_and_page_identity(self):
        fixture=TraceFixture();fixture.measured('parquet.values.decode',dict(file_id=1,row_group_id=2))
        result=fixture.audit()
        self.assertFalse(result['complete'])
        self.assertIn('MISSING_IDENTITIES:parquet.values.decode:column_id,page_id',result['identity_coverage']['errors'])

    def test_broad_column_scope_requires_no_single_page(self):
        fixture=TraceFixture()
        fixture.measured('parquet.column.read_records',dict(file_id=1,row_group_id=2,column_id=3))
        self.assertTrue(fixture.audit()['complete'])

    def test_multi_column_batch_requires_no_fictitious_column_or_page(self):
        fixture=TraceFixture();fixture.batch(200,ordinal=0);fixture.batch(201,ordinal=1)
        result=fixture.audit()
        self.assertTrue(result['complete'],result)
        self.assertEqual(result['identity_coverage']['distinct_batch_calls'],2)

    def test_constant_batch_id_is_rejected(self):
        fixture=TraceFixture();fixture.batch(200,ordinal=0);fixture.batch(200,ordinal=1)
        self.assertIn('BATCH_MAPPING_MISSING_OR_REUSED',fixture.audit()['identity_coverage']['errors'])

    def test_batch_missing_file_is_rejected(self):
        fixture=TraceFixture();fixture.measured('parquet.batch.decode_to_arrow',dict(row_group_id=2,batch_id=1))
        self.assertIn('MISSING_IDENTITIES:parquet.batch.decode_to_arrow:file_id',fixture.audit()['identity_coverage']['errors'])

    def test_page_context_cannot_change_between_spans(self):
        fixture=TraceFixture();ids=fixture.page();ids['column_id']=4
        fixture.measured('parquet.values.decode',ids)
        self.assertIn('PAGE_ID_REUSED_OR_CONTEXT_CHANGED',fixture.audit()['identity_coverage']['errors'])

    def test_page_metadata_must_exist_and_have_valid_native_type(self):
        fixture=TraceFixture();ids=fixture.page(page_type=99)
        result=fixture.audit()
        self.assertIn('PAGE_NATIVE_TYPE_INVALID',result['identity_coverage']['errors'])
        fixture=TraceFixture();fixture.measured('parquet.codec.decompress',ids)
        self.assertIn('PAGE_METADATA_MISSING_OR_DUPLICATED',fixture.audit()['identity_coverage']['errors'])

    def test_integrity_only_does_not_export_coverage_counts_or_durations(self):
        fixture=TraceFixture();fixture.page();fixture.batch()
        result=fixture.audit(integrity_only=True)
        self.assertTrue(result['complete'])
        self.assertNotIn('inclusive_overlapping_duration_sums_ns',result)
        self.assertNotIn('checked_boundary_event_counts',result['identity_coverage'])
        self.assertNotIn('distinct_pages',result['identity_coverage'])

    def test_unknown_non_parquet_boundary_is_preserved_without_fabricated_id_requirement(self):
        fixture=TraceFixture();fixture.measured('future.unknown.native',{})
        result=fixture.audit()
        self.assertTrue(result['complete'])
        self.assertEqual(result['boundary_event_counts']['future.unknown.native'],2)


if __name__=='__main__':
    unittest.main()
