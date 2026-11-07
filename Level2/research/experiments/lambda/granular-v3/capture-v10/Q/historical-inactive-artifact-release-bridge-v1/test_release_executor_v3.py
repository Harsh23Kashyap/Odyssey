import importlib.util
import pathlib
import unittest

SCRIPT = pathlib.Path(__file__).with_name("release_executor_v3.py")
spec = importlib.util.spec_from_file_location("release_executor_v3", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class ExecutorTests(unittest.TestCase):

    def test_executor_pins_actual_bridge_v3_path_and_source_hash(self):
        import hashlib
        bridge_path = mod.CAP / mod.BRIDGE_REL
        self.assertEqual(mod.BRIDGE_REL, "Q/historical-inactive-artifact-release-bridge-v1/release_bridge_v3.py")
        self.assertEqual(hashlib.sha256(bridge_path.read_bytes()).hexdigest(), mod.BRIDGE_SHA)
        ref = mod.ref_file(bridge_path)
        loaded = mod.load_bridge(ref)
        self.assertTrue(callable(loaded.verify_bindings))
        with self.assertRaisesRegex(ValueError, "BRIDGE_SOURCE_PIN_MISMATCH"):
            mod.load_bridge({**ref, "path": "Q/historical-inactive-artifact-release-bridge-v1/release_bridge_v2.py"})

    def test_only_eligible_paths_can_be_reconciled_missing(self):
        rows = [
            {"path": "a", "release_eligible": True},
            {"path": "b", "release_eligible": False},
        ]
        journal = {"a": [{"status": "UNLINK_STARTED"}], "b": [{"status": "UNLINK_STARTED"}]}
        self.assertEqual(mod.authorized_missing_paths(rows, journal), {"a"})

    def test_unstarted_missing_path_is_not_authorized_for_reconciliation(self):
        rows = [{"path": "a", "release_eligible": True}]
        self.assertEqual(mod.authorized_missing_paths(rows, {}), set())

    def test_exact_old_helper_crash_states(self):
        helper = mod.load_bridge(mod.ref_file(mod.CAP / mod.BRIDGE_REL)).pinned_helper()
        self.assertEqual(helper.classify_member_state(False, False, [{"status": "UNLINK_STARTED"}]), "RECONCILE_ABSENT")
        self.assertEqual(helper.classify_member_state(False, False, [{"status": "UNLINK_COMPLETED"}]), "DONE")
        self.assertEqual(helper.classify_member_state(True, False, []), "UNLINK")
        with self.assertRaisesRegex(RuntimeError, "UNEXPLAINED_MISSING_MEMBER"):
            helper.classify_member_state(False, False, [])

    def test_executor_review_must_pin_all_code_and_proof_refs(self):
        ref = {"path": "Q/example", "bytes": 1, "sha256": "0" * 64}
        ref_names = ("inventory", "adoption", "release_review", "target_manifest", "workflow", "run_receipt",
                     "run_query_started", "run_query_terminal", "hosted_preflight", "hosted_started", "hosted_progress",
                     "hosted_terminal", "member_audit", "strict_result", "runtime_index", "build_manifest")
        refs = {key: ref for key in ref_names}
        facts = {"refs": refs,
                 "inventory": {"member_count": 2, "release_eligible_body_count": 1, "context_member_count": 1, "release_eligible_body_bytes": 10}}
        exact = {"bindings_ref": ref, "bridge_source_ref": ref, "executor_source_ref": ref, "executor_test_ref": ref, **refs}
        review = {"schema_version": mod.EXEC_REVIEW_SCHEMA, "status": mod.EXEC_REVIEW_STATUS, "release_authorized": True,
                  "bindings": exact, "counts": {"member_count": 2, "release_eligible_count": 1, "context_retained_count": 1, "eligible_bytes": 10},
                  "campaign_admission": False, "deployment_authorized": False, "dispatch_authorized": False,
                  "query_invoked": False, "reserve_access": False, "remote_archive_removal": False}
        mod.validate_executor_review(review, ref, ref, ref, ref, ref, facts)
        review["bindings"]["executor_source_ref"] = {**ref, "sha256": "1" * 64}
        with self.assertRaisesRegex(ValueError, "EXECUTION_REVIEW_BINDING_MISMATCH"):
            mod.validate_executor_review(review, ref, ref, ref, ref, ref, facts)

if __name__ == "__main__":
    unittest.main(verbosity=2)
