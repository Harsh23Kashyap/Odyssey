import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
def module(name,file):
    spec=importlib.util.spec_from_file_location(name,HERE/file)
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value
contract=module('epoch_contract_test','renewal_contract.py')
preparer=module('epoch_preparer_test','prepare_epoch_renewal.py')
issuer=module('epoch_issuer_test','issue_epoch_qualification.py')

def put(root,name,value):
    path=root/name;path.parent.mkdir(parents=True,exist_ok=True)
    raw=(json.dumps(value,sort_keys=True,indent=2)+'\n').encode();path.write_bytes(raw)
    return {'path':name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}

class Renewal(unittest.TestCase):
    def test_exact_subject_plan_and_tool_bytes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary).resolve();rows=[];modules={}
            for path in sorted(contract.REQUIRED_SUBJECTS):
                reference=put(root,path,{'fixture':path})
                candidate=put(root,'evidence/qualification/candidate/'+Path(path).name,{'fixture':path})
                rows.append({'active_path':path,'candidate_path':candidate['path'],
                             'candidate_bytes':candidate['bytes'],'candidate_sha256':candidate['sha256']})
            for name in contract.REQUIRED_MODULES:
                path='python/'+name+'.py'
                if not (root/path).exists():put(root,path,{'fixture':path})
                modules[name]=contract.sha(root/path)
            tools={name:put(root,'evidence/qualification/tools/'+name,{'fixture':name})
                   for name in ('prepare_epoch_renewal.py','issue_epoch_qualification.py','renewal_contract.py')}
            action=put(root,'evidence/actions/fixture/terminal.json',
                       {'schema_version':3,'status':'SUCCEEDED','exit_code':0,'fixture':True})
            plan={'schema_version':1,'status':'ROOT_REVIEWED_EPOCH_CANONICAL_RENEWAL_PLAN',
                  'source_files':rows,'exact_subject_paths':sorted(contract.REQUIRED_SUBJECTS),
                  'installation_actions':[action],'active_module_sha256':modules,'tool_refs':tools,
                  'expected_effective_delta_sha256':'a'*64,'expected_effective_delta_count':1}
            with patch.object(contract,'verify_installation',return_value={'fixture_seam':True}):
                self.assertIs(contract.verify_plan(root,plan,require_promoted=True),plan)
            plan['exact_subject_paths'].append('python/unlisted.py')
            with self.assertRaisesRegex(ValueError,'EXACT_SUBJECT_SET'):
                contract.verify_plan(root,plan,require_promoted=True)
            plan['exact_subject_paths'].pop()
            (root/tools['renewal_contract.py']['path']).write_text('changed')
            with self.assertRaisesRegex(ValueError,'REFERENCE_CHANGED'):
                contract.verify_plan(root,plan,require_promoted=True)

    def test_exact_prior_canonical_identity(self):
        path=preparer.ROOT/'evidence/qualification/telemetry-allocation-x86.json'
        self.assertEqual(preparer.sha(path),preparer.OLD_CANONICAL_SHA256)
        canonical=json.loads(path.read_bytes())
        self.assertEqual(len(canonical['evidence']),1613)
        self.assertEqual(len(canonical['controller_context_rebind']['accepted_readiness_attempt_ids']),40)
        self.assertEqual(preparer.verify_prior_rebind(canonical)[0],canonical['controller_context_rebind'])

    def test_effective_delta_cannot_be_replaced_by_legacy_delta(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary).resolve()
            refs={key:put(root,'evidence/qualification/'+key+'.json',{'fixture':key})
                  for key in ('contract_ref','review_pointer_ref','review_ref')}
            delta=['python/archive.py','python/controller.py']
            raw=(json.dumps(delta,sort_keys=True,separators=(',',':'))+'\n').encode()
            plan={'expected_effective_delta_count':2,'expected_effective_delta_sha256':hashlib.sha256(raw).hexdigest(),
                  'source_contract_references':refs}
            value={'controller_only_changed_paths':['python/controller.py'],
                   'effective_controller_only_changed_paths':delta,
                   'calibration_epoch_source_contract':dict(refs,cloud_admission=False)}
            self.assertEqual(contract.verify_effective_delta(root,plan,value),delta)
            value['effective_controller_only_changed_paths']=value['controller_only_changed_paths']
            with self.assertRaisesRegex(ValueError,'EFFECTIVE_DELTA_CHANGED'):
                contract.verify_effective_delta(root,plan,value)

    def test_effective_delta_reference_mutation_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary).resolve(); ref=put(root,'evidence/qualification/proof.json',{})
            (root/ref['path']).write_text('{"changed":true}')
            with self.assertRaisesRegex(ValueError,'REFERENCE_CHANGED'):contract.bound(root,ref)

    def test_protected_paths_refuse_before_read(self):
        with tempfile.TemporaryDirectory() as temporary:
            for path in ('evidence/sealed-reserve/x.json','evidence/confirmation/x.json','../escape'):
                with self.assertRaises(ValueError):contract.regular(Path(temporary),path)

    def test_pending_or_changed_root_review_refused(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary).resolve();path=root/'review.json'
            validation={'candidate_path':'candidate.json','candidate_sha256':'a'*64,
                'canonical_precondition_sha256':'b'*64,'source_freeze_sha256':'c'*64,
                'build_manifest_sha256':'d'*64,'sidecar_sha256':'e'*64,'compatibility_sha256':'f'*64,
                'proof_sha256':'1'*64,'prior_evidence_rows':1601,'added_evidence_rows':6,'total_evidence_rows':1607}
            disposable={'status':'PASS','scope':'TEST_FIXTURE'}
            with patch.object(issuer,'ROOT',root):
                value=issuer.review_template(validation,disposable);path.write_bytes(issuer.jbytes(value))
                with self.assertRaisesRegex(ValueError,'REVIEW_SCOPE_MISMATCH'):
                    issuer.verify_review(path,issuer.sha(path),validation,disposable)
                value.update(status='APPROVED',reviewer='test fixture reviewer');path.write_bytes(issuer.jbytes(value))
                self.assertEqual(issuer.verify_review(path,issuer.sha(path),validation,disposable),value)
                with self.assertRaisesRegex(ValueError,'HASH_MISMATCH'):
                    issuer.verify_review(path,'0'*64,validation,disposable)

    def test_actual_issuance_replacement_rolls_back_on_validator_error(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary).resolve(); canonical=root/'evidence/qualification/telemetry-allocation-x86.json'
            old={'fixture':'old canonical bytes'};put(root,str(canonical.relative_to(root)),old);oldraw=canonical.read_bytes()
            put(root,'config/campaign.json',{});put(root,'config/telemetry-allocation-contract-v2.json',{})
            review=root/'review.json';put(root,'review.json',{'reviewer':'fixture reviewer'})
            candidate={'controller_context_rebind':{'status':'PREPARED_NOT_APPLIED'},'candidate_only':True}
            validation={'candidate':candidate,'candidate_sha256':'a'*64,'canonical_precondition_sha256':issuer.sha(canonical)}
            class Reject:
                def telemetry_resource_contract(self,*args):raise ValueError('SYNTHETIC_PRODUCTION_REJECTION')
            with patch.multiple(issuer,ROOT=root,CANONICAL=canonical,HISTORY=root/'evidence/qualification/history'), \
                 patch.object(issuer,'validate_candidate',return_value=validation), \
                 patch.object(issuer,'disposable_validate',return_value={'status':'PASS','fixture':True}), \
                 patch.object(issuer,'verify_review',return_value={}), \
                 patch.object(issuer,'load_production_campaign',return_value=Reject()):
                result=issuer.issue(root/'candidate.json',review,issuer.sha(review),root/'evidence/qualification/test-issuance')
            self.assertEqual(result['status'],'ROLLED_BACK_AFTER_VALIDATOR_REJECTION')
            self.assertEqual(canonical.read_bytes(),oldraw)

if __name__=='__main__':unittest.main()
