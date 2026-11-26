import hashlib,json,math,unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'python'))
from auditor_cost_reference import CostReference

class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.root=Path(__file__).resolve().parent; self.capture=self.root.parent
        self.raw=(self.capture/'python/auditor_job_cost_reference.json').read_bytes()
        self.ref=json.loads(self.raw)
        self.digest=hashlib.sha256(self.raw).hexdigest()
        self.cost=CostReference(self.raw,self.digest,self.ref['auditor'])
    def test_cold_job_checks_domain(self):
        self.assertEqual(self.cost.estimate(1,1),600)
        with self.assertRaisesRegex(ValueError,'DOMAIN'):self.cost.estimate(10**12,1)
    def test_joint_dimensions_add_and_round_up(self):
        self.cost.accepted_sample(1,1,1)
        b,n=self.ref['reference_bytes'],self.ref['reference_objects']
        self.assertEqual(self.cost.estimate(b,n),math.ceil(6*self.ref['upper_seconds']))
        self.assertGreater(self.cost.estimate(b,n),self.cost.estimate(b,1))
    def test_manifest_boundary_and_t07_fit(self):
        self.cost.accepted_sample(1,1,1)
        self.assertLessEqual(self.cost.estimate(300000000,216)+135,840)
        self.assertLessEqual(self.cost.estimate(self.ref['reference_bytes'],self.ref['reference_objects'])+135,840)
        for b,n in [(self.ref['reference_bytes']+1,1),(1,2*self.ref['reference_objects']+1)]:
            with self.assertRaises(ValueError):self.cost.estimate(b,n)
    def test_digest_and_identity_fail_closed(self):
        with self.assertRaises(ValueError):CostReference(self.raw+b' ',self.digest,self.ref['auditor'])
        bad=dict(self.ref['auditor'],version='2')
        with self.assertRaises(ValueError):CostReference(self.raw,self.digest,bad)
    def test_numeric_pathologies_fail_closed(self):
        for v in [0,-1,True,'1',math.inf,math.nan,10**10000]:
            with self.assertRaises(ValueError):self.cost.accepted_sample(v,1,1)
            with self.assertRaises(ValueError):self.cost.estimate(v,1)
    def test_slow_current_job_increases_only_this_client_upper(self):
        self.cost.accepted_sample(900,1,1);before=self.cost.estimate(1,1)
        self.assertGreater(before+135,840)
        self.cost.accepted_sample(1,1,1);self.assertEqual(before,self.cost.estimate(1,1))
    def test_large_sample_retains_unnormalized_highwater(self):
        self.cost.accepted_sample(300,self.ref['reference_bytes'],self.ref['reference_objects'])
        self.assertEqual(self.cost.upper,300)
        self.assertEqual(self.cost.estimate(self.ref['reference_bytes'],self.ref['reference_objects']),1800)

    def test_complete_corpus_digest_count_uniqueness_and_envelope(self):
        raw=(self.root/'fixtures/auditor_cost_reference/audited-cost-corpus.json').read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),self.ref['evidence_sha256'])
        data=json.loads(raw);rows=data['comparables']
        self.assertEqual(self.ref['reference_bytes'],max(r['total_verified_bytes'] for r in rows))
        self.assertEqual(self.ref['reference_objects'],max(r['total_verified_objects'] for r in rows))
        self.assertEqual(self.ref['upper_seconds'],max(max(r['controller_full_audit_call_seconds']) for r in rows))
        self.assertEqual(len(rows),self.ref['sample_count']);self.assertEqual(len({r['receipt_path'] for r in rows}),len(rows))
        self.cost.accepted_sample(1,1,1)
        for row in rows:
            self.assertTrue(row['receipt_path'].startswith(('evidence/attempts/overhead/','evidence/attempts/auxiliary/')))
            self.assertGreaterEqual(self.cost.estimate(row['total_verified_bytes'],row['total_verified_objects']),2*max(row['controller_full_audit_call_seconds']))

    def test_pending_295_object_manifest_fits_without_larger_cold_budget(self):
        self.assertEqual(self.cost.estimate(171826355,295),600)
        self.assertLessEqual(self.cost.estimate(171826355,295)+135,840)
    def test_weighted_boundary_is_exact_at_half_bytes_and_369_objects(self):
        b=self.ref['reference_bytes']//2
        self.assertEqual(self.cost.estimate(b,369),600)
        for pair in [(b+1,369),(b,370),(1,493)]:
            with self.assertRaisesRegex(ValueError,'DOMAIN'):self.cost.estimate(*pair)
    def test_reference_dimensions_remain_empirical_integers(self):
        self.assertIs(type(self.cost.bytes),int);self.assertIs(type(self.cost.objects),int)
        self.assertEqual(self.cost.objects,246)
        bad=dict(self.ref,reference_objects=246.0)
        raw=json.dumps(bad).encode()
        with self.assertRaisesRegex(ValueError,'DIMENSIONS_NOT_INTEGER'):
            CostReference(raw,hashlib.sha256(raw).hexdigest(),self.ref['auditor'])
    def test_new_domain_does_not_suppress_slow_sample_guard(self):
        self.cost.accepted_sample(300,171826355,295)
        self.assertGreater(self.cost.estimate(171826355,295)+135,840)

if __name__=='__main__':unittest.main(verbosity=2)
