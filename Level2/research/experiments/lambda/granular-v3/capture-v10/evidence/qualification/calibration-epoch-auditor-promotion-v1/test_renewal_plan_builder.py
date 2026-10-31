import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
spec=importlib.util.spec_from_file_location('reviewed_plan_builder',HERE/'build_renewal_plan.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)

class PlanBuilder(unittest.TestCase):
    def test_real_installed_chain_and_pending_plan(self):
        value=module.build(ROOT)
        self.assertEqual(value['status'],'PENDING_ROOT_REVIEW_EPOCH_CANONICAL_RENEWAL_PLAN')
        self.assertEqual(len(value['source_files']),10)
        self.assertEqual(value['expected_effective_delta_count'],21143)
        self.assertEqual(value['installation_chain_summary']['superseded_subjects'],
                         ['python/calibration_epoch_admission.py','python/controller.py'])
        self.assertEqual(len(value['installation_actions']),2)
        self.assertFalse(value['future_source_freeze_or_build_hash_embedded'])
        self.assertFalse(value['cloud_admission'])

    def test_unrelated_successful_action_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary).resolve();aid='fixture-action'
            target=root/'evidence/actions'/aid/'terminal.json';target.parent.mkdir(parents=True)
            value={'schema_version':3,'action_id':aid,'status':'SUCCEEDED','exit_code':0,
                   'cwd':str(root),'argv':['python3','-B','unrelated.py'],
                   'started_utc_ns':1,'completed_utc_ns':2}
            raw=module.encoded(value);target.write_bytes(raw)
            promotions=((aid,module.sha(raw),'evidence/qualification/fixture/','unused','promote.py'),)
            with patch.object(module,'PROMOTIONS',promotions):
                with self.assertRaisesRegex(ValueError,'NOT_EXACT_SUCCESS'):
                    module.installed_chain(root)

    def test_changed_reference_and_protected_path_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary).resolve();target=root/'fixture.json';target.write_text('{}')
            ref=module.reference(root,'fixture.json');target.write_text('{"changed":true}')
            with self.assertRaisesRegex(ValueError,'REFERENCE_CHANGED'):module.bound(root,ref)
            for name in ('../escape','evidence/sealed-reserve/x.json','evidence/confirmation/x.json'):
                with self.assertRaises(ValueError):module.regular(root,name,exists=False)

    def test_explicit_root_review_required_before_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary).resolve()
            with patch.object(module,'build',return_value={'status':'PENDING','source_files':[],
                    'expected_effective_delta_count':0,'installation_chain_summary':{}}):
                with self.assertRaisesRegex(ValueError,'ROOT_REVIEW_AND_OUTPUT_REQUIRED'):
                    module.main(['--root',str(root),'--write','--output',module.HERE+'test-plan.json'])
            self.assertEqual(list(root.iterdir()),[])

if __name__=='__main__':unittest.main()
