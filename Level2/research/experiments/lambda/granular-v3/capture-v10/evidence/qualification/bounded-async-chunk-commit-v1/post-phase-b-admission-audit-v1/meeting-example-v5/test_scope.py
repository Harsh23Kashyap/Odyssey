from __future__ import annotations
import copy
import importlib.util
import json
from pathlib import Path
import unittest

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("meeting_example_scope_v5",HERE/"validate_meeting_example.py")
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
ROOT=Path(__file__).resolve().parents[5]
DOC=json.loads((HERE/"meeting-example-v5.json").read_text())
MD=(HERE/"meeting-example-v5.md").read_text()

class ScopeTests(unittest.TestCase):
    def test_actual_scope_and_unchanged_trace_facts(self):
        result=module.validate(ROOT)
        self.assertEqual(result["status"],"V5_SCOPE_CORRECTION_VALIDATED_NOT_ADMISSION")
        self.assertTrue(result["trace_timing_ids_unchanged"])
    def test_offline_flags_cannot_be_relabelled_as_hosted_effects(self):
        changed=copy.deepcopy(DOC)
        changed["current_hosted_local_mock"]["offline_diagnostic_scope"]="These flags describe fixture execution."
        with self.assertRaisesRegex(ValueError,"OFFLINE_SCOPE_NOT_EXPLICIT"):
            module.validate_payload(ROOT,changed,MD)
    def test_docker_cannot_be_claimed_absent_from_hosted_fixture(self):
        changed=copy.deepcopy(DOC)
        changed["current_hosted_local_mock"]["hosted_fixture_effects"]["docker_invoked"]=False
        with self.assertRaisesRegex(ValueError,"HOSTED_DOCKER_SCOPE"):
            module.validate_payload(ROOT,changed,MD)
    def test_actual_lambda_or_query_execution_facts_are_pinned(self):
        changed=copy.deepcopy(DOC)
        changed["current_hosted_local_mock"]["execution_evidence"]["lambda_invoked"]=True
        with self.assertRaisesRegex(ValueError,"DOCUMENTED_EXECUTION_FACT:lambda_invoked"):
            module.validate_payload(ROOT,changed,MD)
    def test_missing_https_or_loopback_attribution_refuses(self):
        changed=copy.deepcopy(DOC)
        changed["current_hosted_local_mock"]["hosted_fixture_effects"]["host_input_downloads"]="No network."
        with self.assertRaisesRegex(ValueError,"HOSTED_NETWORK_SCOPE"):
            module.validate_payload(ROOT,changed,MD)

if __name__=="__main__":unittest.main()
