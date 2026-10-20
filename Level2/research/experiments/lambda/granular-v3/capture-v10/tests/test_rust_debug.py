import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'python'))
from rust_debug import normalize_debug,DebugSyntaxError,NORMALIZATION_VERSION,UNORDERED_FIELDS
from plan_diff import compare_plan_snapshots,parity_evidence,qualified_plan_parity
from workloads import digest

ROOT=Path(__file__).resolve().parents[1]
FIXTURES=ROOT/'tests/fixtures/native-plan-parity'
A='Column { name: "a", index: 0 }'
B='Column { name: "b", index: 1 }'


class RustDebugTests(unittest.TestCase):
    def test_exact_five_allowlisted_paths(self):
        self.assertEqual(set(UNORDERED_FIELDS),{('EquivalenceGroup','map'),('OrderingEquivalenceCache','leading_map'),('LexOrdering','set'),('Schema','metadata'),('Field','metadata')})
        samples=[('EquivalenceGroup','map',f'{A}: 0, {B}: 1',f'{B}: 1, {A}: 0'),
                 ('OrderingEquivalenceCache','leading_map',f'{A}: [0, 2], {B}: [1]',f'{B}: [1], {A}: [0, 2]'),
                 ('LexOrdering','set',f'{A}, {B}',f'{B}, {A}'),
                 ('Schema','metadata','"a": "one", "b": "two"','"b": "two", "a": "one"'),
                 ('Field','metadata','"a": "one", "b": "two"','"b": "two", "a": "one"')]
        for typ,field,left,right in samples:
            with self.subTest(typ=typ,field=field):
                self.assertEqual(normalize_debug(f'{typ} {{ {field}: {{{left}}} }}'),normalize_debug(f'{typ} {{ {field}: {{{right}}} }}'))

    def test_indexset_vectors_tuples_hash_keys_and_struct_fields_preserve_order(self):
        samples=[(f'EquivalenceClass {{ exprs: {{{A}, {B}}}, constant: None }}',f'EquivalenceClass {{ exprs: {{{B}, {A}}}, constant: None }}'),
                 (f'Hash([{A}, {B}], 2)',f'Hash([{B}, {A}], 2)'),
                 (f'LexOrdering {{ exprs: [{A}, {B}], set: {{{A}, {B}}} }}',f'LexOrdering {{ exprs: [{B}, {A}], set: {{{B}, {A}}} }}'),
                 ('Unknown { map: {a: 1, b: 2} }','Unknown { map: {b: 2, a: 1} }'),
                 ('Unknown { items: {a, b} }','Unknown { items: {b, a} }'),
                 ('(1, 2)','(2, 1)'),('Unknown { a: 1, b: 2 }','Unknown { b: 2, a: 1 }')]
        for left,right in samples:
            with self.subTest(left=left):self.assertNotEqual(normalize_debug(left),normalize_debug(right))

    def test_sort_flags_map_values_and_member_values_remain_significant(self):
        samples=[('SortOptions { descending: false, nulls_first: true }','SortOptions { descending: true, nulls_first: true }'),
                 ('SortOptions { descending: false, nulls_first: true }','SortOptions { descending: false, nulls_first: false }'),
                 (f'EquivalenceGroup {{ map: {{{A}: 0, {B}: 1}} }}',f'EquivalenceGroup {{ map: {{{B}: 0, {A}: 1}} }}'),
                 (f'OrderingEquivalenceCache {{ leading_map: {{{A}: [0, 2]}} }}',f'OrderingEquivalenceCache {{ leading_map: {{{A}: [2, 0]}} }}'),
                 (f'LexOrdering {{ set: {{{A}, {B}}} }}',f'LexOrdering {{ set: {{{A}, Column {{ name: "b", index: 2 }}}} }}')]
        for left,right in samples:
            with self.subTest(left=left):self.assertNotEqual(normalize_debug(left),normalize_debug(right))

    def test_literals_are_exact_and_delimiters_inside_them_are_not_parsed(self):
        # Use independently valid escaped tokens, including Rust Unicode syntax.
        literal=r'"a,{[(:)]} \"quote\" \\ \n \u{7b}"'
        left=f'Schema {{ metadata: {{{literal}: "x", "other": "y"}} }}'
        right=f'Schema {{ metadata: {{"other": "y", {literal}: "x"}} }}'
        self.assertEqual(normalize_debug(left),normalize_debug(right))
        self.assertNotEqual(normalize_debug(left),normalize_debug(left.replace('quote','different')))
        self.assertNotEqual(normalize_debug('"a"'),normalize_debug(r'"\u{61}"'))
        self.assertNotEqual(normalize_debug('1'),normalize_debug('1.0'))
        self.assertNotEqual(normalize_debug('[-1, 2]'),normalize_debug('[-2, 1]'))
        normalize_debug("Some(('a', b'\\x41', b\"x\"))")

    def test_invalid_or_partial_syntax_and_duplicates_fail_closed(self):
        invalid=['PlanProperties { x: [1,2) }','PlanProperties { x: 1 } trailing',
                 'PlanProperties { x: 1 + 2 }','PlanProperties { x: }',
                 'Unknown { a: 1, a: 2 }','{a: 1, b}',r'"bad\q"',r'"bad\u{d800}"',
                 "'ab'",'LexOrdering { set: {a,a} }','EquivalenceGroup { map: {a: 1,a: 2} }',
                 'Schema { metadata: [1,2] }','PlanProperties { x: ... }','Unknown {']
        for text in invalid:
            with self.subTest(text=text),self.assertRaises(DebugSyntaxError):normalize_debug(text)
        with self.assertRaises(DebugSyntaxError):normalize_debug('Schema {}',expected_root='PlanProperties')
        with self.assertRaises(DebugSyntaxError):normalize_debug('['*140+'0'+']'*140)

    def test_actual_seven_native_snapshots_match_without_mutating_raw_evidence(self):
        index=json.loads((FIXTURES/'index.json').read_text())
        self.assertEqual(len(index['cells']),7)
        raw_mismatches=0
        for item in index['cells']:
            original_path=FIXTURES/item['cell_id']/'independent-plan-comparison.json'
            worker_path=FIXTURES/item['cell_id']/'observation.json'
            self.assertEqual(hashlib.sha256(original_path.read_bytes()).hexdigest(),item['comparison_sha256'])
            self.assertEqual(hashlib.sha256(worker_path.read_bytes()).hexdigest(),item['observation_sha256'])
            old=json.loads(original_path.read_text());observation=json.loads(worker_path.read_text())
            original=old['catalog_snapshot'];worker=observation.get('feature_snapshot') or observation['feature_snapshots']['postplan']
            self.assertEqual(digest(worker),old['worker_snapshot_sha256'])
            before=copy.deepcopy((original,worker))
            report=compare_plan_snapshots(original,worker)
            with self.subTest(cell=item['cell_id']):
                self.assertEqual(report['status'],'MATCH',report.get('normalization'))
                self.assertEqual(report['changed_nodes'],[])
                self.assertEqual(report['normalization']['version'],NORMALIZATION_VERSION)
                self.assertTrue(qualified_plan_parity({'plan_parity_status':'MATCH','plan_comparison':{'status':'MATCH','parity_evidence':parity_evidence(report)}}))
                self.assertEqual((original,worker),before)
                if old['status']=='MISMATCH':
                    raw_mismatches+=1
                    self.assertTrue(report['raw_changed_nodes'])
                    self.assertEqual(report['raw_changed_nodes'],old['changed_nodes'])
        self.assertEqual(raw_mismatches,4)

    def test_real_property_mutation_or_unparsable_snapshot_cannot_qualify(self):
        old=json.loads((FIXTURES/'Q1-sf1-m10240-n1/independent-plan-comparison.json').read_text())
        original=old['catalog_snapshot']
        for case in ('changed_sort_flag','missing','truncated','wrong_root'):
            worker=copy.deepcopy(original)
            if case=='changed_sort_flag':worker['nodes'][0]['properties']=worker['nodes'][0]['properties'].replace('descending: false','descending: true',1)
            elif case=='missing':worker['nodes'][0].pop('properties')
            elif case=='truncated':worker['nodes'][0]['properties']=worker['nodes'][0]['properties'][:-1]
            else:worker['nodes'][0]['properties']='Unknown {}'
            report=compare_plan_snapshots(original,worker)
            with self.subTest(case=case):
                self.assertEqual(report['fingerprint_comparison'],'MATCH')
                self.assertEqual(report['status'],'MISMATCH' if case=='changed_sort_flag' else 'UNAVAILABLE')
                self.assertTrue(report['raw_changed_nodes'])

    def test_contract_v1_or_missing_normalizer_version_cannot_qualify(self):
        old=json.loads((FIXTURES/'Q18-sf10-m10240-n1/independent-plan-comparison.json').read_text())
        report=compare_plan_snapshots(old['catalog_snapshot'],old['catalog_snapshot'])
        evidence=parity_evidence(report)
        for key,value in [('contract','verified-canonical-nodes-features-v1'),('node_debug_normalization_version',None),('node_debug_normalization_status','UNAVAILABLE')]:
            bad=copy.deepcopy(evidence);bad[key]=value
            self.assertFalse(qualified_plan_parity({'plan_parity_status':'MATCH','plan_comparison':{'status':'MATCH','parity_evidence':bad}}))


if __name__=='__main__':unittest.main()
