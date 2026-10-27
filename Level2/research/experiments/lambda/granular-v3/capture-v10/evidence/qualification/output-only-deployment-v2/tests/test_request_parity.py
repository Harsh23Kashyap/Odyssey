import hashlib
import importlib.util
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[4]
CANDIDATE=ROOT/'evidence/qualification/output-only-deployment-v2/sources/candidate/python'
ACTIVE=ROOT/'python'
sys.path[:0]=[str(CANDIDATE),str(ACTIVE)]
import controller as candidate_controller
assert Path(candidate_controller.__file__).resolve() == CANDIDATE/'controller.py'

spec=importlib.util.spec_from_file_location('active_controller_for_parity',ACTIVE/'controller.py')
active_controller=importlib.util.module_from_spec(spec); spec.loader.exec_module(active_controller)


class RequestParityTests(unittest.TestCase):
    def setUp(self):
        self.config=json.loads((ROOT/'config/campaign.json').read_text())
        self.config['_config_sha256']=hashlib.sha256((ROOT/'config/campaign.json').read_bytes()).hexdigest()
        self.workloads=json.loads((ROOT/'config/workloads.json').read_text())

    def test_all_main_and_operator_requests_are_byte_equivalent(self):
        samples=[('discovery',cell) for cell in active_controller.cells(self.config,'discovery',self.workloads)]
        samples += [('auxiliary',cell) for cell in active_controller.cells(self.config,'auxiliary',self.workloads)
                    if cell.get('auxiliary_kind')=='operator']
        self.assertEqual(len(samples),160+112)
        self.assertEqual(hashlib.sha256((ROOT/'config/campaign.json').read_bytes()).hexdigest(),self.config['_config_sha256'])
        for block,cell in samples:
            with self.subTest(block=block,cell=cell['cell_id']):
                original=active_controller.build_request(ROOT,self.config,block,dict(cell),'attempt-fixed')
                candidate=candidate_controller.build_request(ROOT,self.config,block,dict(cell),'attempt-fixed')
                self.assertEqual(candidate,original)
                self.assertEqual(json.dumps(candidate,separators=(',',':')).encode(),
                                 json.dumps(original,separators=(',',':')).encode())

    def test_output_request_pins_output_package_without_extending_rust_wire_schema(self):
        cell=next(row for row in active_controller.cells(self.config,'auxiliary',self.workloads)
                  if row.get('auxiliary_kind')=='output')
        selection={'role':'output','package_sha256':'a'*64,'role_manifest_sha256':'b'*64,
                   'source_freeze_sha256':'c'*64,'build_manifest_sha256':'d'*64}
        descriptor={'manifest_sha256':'1'*64,'catalog_sha256':'2'*64,
                    'workload_catalog_sha256':hashlib.sha256((ROOT/'config/workloads.json').read_bytes()).hexdigest(),
                    'archive_receipt_sha256':'3'*64,'bytes':1234,'row_count':1000}
        with patch('output_fixture_contract.descriptor_for',return_value=descriptor):
            request=candidate_controller.build_request(ROOT,self.config,'auxiliary',cell,'attempt-output',selection)
        self.assertEqual(request['expected_identities']['build'],'a'*64)
        self.assertEqual(request['output_fixture']['manifest_sha256'],'1'*64)
        self.assertNotIn('worker_role',request)
        self.assertNotIn('role_manifest_sha256',request)


if __name__=='__main__': unittest.main()
