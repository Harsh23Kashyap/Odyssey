import decimal
import datetime
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'python'))
import references
import workloads

class ReferenceTests(unittest.TestCase):
    def test_numeric_contract(self):
        self.assertTrue(references.compare_value(1.,1.0000001))
        self.assertFalse(references.compare_value(1,2))
        self.assertFalse(references.compare_value(True,1))
        self.assertFalse(references.compare_value('1',1))
        self.assertTrue(references.compare_value(None,None))
        self.assertFalse(references.compare_value(None,0))
        self.assertFalse(references.compare_value(float('nan'),float('nan')))
        self.assertTrue(references.compare_value(decimal.Decimal('1.1'),1.1))
        self.assertFalse(references.compare_value(9007199254740992,9007199254740993))
        self.assertFalse(references.compare_value(decimal.Decimal('1.0000001'),decimal.Decimal('1.0')))
        self.assertTrue(references.compare_value('1.100',{'decimal':'1.1'}))
        self.assertFalse(references.compare_value('1.1000001',{'decimal':'1.1'}))
        self.assertFalse(references.compare_value(1,{'decimal':'1.0000001'}))
        self.assertTrue(references.compare_value({'decimal':'1.000000'},1.0000004))
        self.assertFalse(references.compare_value({'decimal':'1.000000'},1.0001))
        self.assertFalse(references.compare_value('1.000000',1.0000004))
        self.assertFalse(references.compare_value(1000000001.0,1000000000))
        self.assertFalse(references.compare_value({'decimal':'1000000001'},1000000000))
        self.assertTrue(references.compare_value(1000000000.0,1000000000))
        self.assertTrue(references.compare_value({'decimal':'1000000000.00'},1000000000))
        self.assertFalse(references.compare_value(float(9007199254740993),9007199254740993))

    def test_auxiliary_typed_digest(self):
        self.assertEqual(references.canonical_decimal('100.00'),'1e2')
        self.assertEqual(references.canonical_decimal('1.20'),'12e-1')
        self.assertEqual(references.canonical_decimal('-0.00'),'0')
        columns=['i','d','s','date','null']; families=['integer','decimal','string','date','integer']
        row=[7,decimal.Decimal('100.00'),'é"\n',datetime.date(2020,1,2),None]
        self.assertEqual(references.typed_row(row,families).decode(),
                         '[["integer","7"],["decimal","1e2"],["string","é\\\"\\n"],["date","2020-01-02"],["null"]]')
        a=references.StreamingDigest(columns,families)
        b=references.StreamingDigest(columns,families)
        a.add(row);a.add([8,*row[1:]])
        b.add([8,*row[1:]]);b.add(row)
        self.assertEqual(references.compare_digest(a.result(),b.result())['status'],'PASS_PROBABILISTIC')
        self.assertEqual(references.compare_digest(a.result(),b.result(),ordered=True)['status'],'FAIL')
        c=references.StreamingDigest(columns,families,chunk_rows=1)
        c.add(row);c.add([8,*row[1:]]);c.add(row)
        self.assertEqual(references.compare_digest(a.result(),c.result())['status'],'FAIL')
        d=references.StreamingDigest(columns,families,chunk_rows=1)
        d.add([8,*row[1:]]);d.add(row)
        self.assertEqual(d.result()['sorted_row_hashes_sha256'],a.result()['sorted_row_hashes_sha256'])
        with self.assertRaisesRegex(ValueError,'UNSUPPORTED'):
            references.StreamingDigest(['x'],['floating'])

    def test_multiset_keeps_duplicates(self):
        a = [{'x':1},{'x':1}]
        self.assertFalse(references.multiset_matches(a,[{'x':1},{'x':2}],['x']))
        self.assertTrue(references.multiset_matches(a,list(reversed(a)),['x']))

    def test_unordered_numeric_matching(self):
        a = [{'x':1.0000001},{'x':2.}]
        self.assertTrue(references.multiset_matches(a,[{'x':2.},{'x':1.}],['x']))

    def test_ordered_ties_and_limit_boundary(self):
        oracle = [{'id':1,'score':3.},{'id':2,'score':2.},{'id':3,'score':2.}]
        expected = {'columns':['id','score'],'rows':oracle[:2],'row_count':2,
            'order_policy':{'kind':'ordered_ties'},'tie_groups':references.order_groups(oracle,[('score','desc')],2)}
        valid = {'columns':['id','score'],'rows':[oracle[0],oracle[2]]}
        self.assertEqual(references.compare_results(valid,expected)['status'],'PASS')
        valid['rows'].reverse()
        self.assertEqual(references.compare_results(valid,expected)['status'],'FAIL')

    def test_frozen_auxiliary_grid(self):
        c = workloads.catalog()
        self.assertEqual(len(c['operator_templates']),14)
        self.assertEqual(len(c['operator_cells']),112)
        self.assertEqual(len(c['output_cells']),12)
        self.assertEqual(len({r['cell_id'] for r in c['operator_cells']+c['output_cells']}),124)
        self.assertEqual(c['operator_templates'][-1]['physical_override']['operator'],'RepartitionExec')
        self.assertTrue(all(r['scale_factor']==1 for r in c['output_cells']))

if __name__ == '__main__':
    unittest.main()
