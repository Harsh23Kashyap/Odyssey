import importlib.util
import pathlib
import unittest

SCRIPT = pathlib.Path(__file__).with_name("release_bridge_v2.py")
spec = importlib.util.spec_from_file_location("release_bridge_v2", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class ReleaseBridgeTests(unittest.TestCase):
    def test_exact_bridge_v2_source_hash(self):
        import hashlib
        self.assertEqual(hashlib.sha256(SCRIPT.read_bytes()).hexdigest(), "b22b9fe9fae8936a429925426858c85e503f2742c0b15c998adb45c365e3c5ad")

    def test_only_explicitly_eligible_members_are_selected(self):
        eligible, retained = mod.select_members([
            {"path": "a", "release_eligible": True},
            {"path": "b", "release_eligible": False},
        ])
        self.assertEqual([r["path"] for r in eligible], ["a"])
        self.assertEqual([r["path"] for r in retained], ["b"])

    def test_unknown_eligibility_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "INVENTORY_ELIGIBILITY_UNKNOWN"):
            mod.select_members([{"path": "a"}])

    def test_duplicate_paths_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "INVENTORY_DUPLICATE_PATH"):
            mod.select_members([
                {"path": "a", "release_eligible": True},
                {"path": "a", "release_eligible": False},
            ])

    def test_template_future_refs_do_not_pass_preflight(self):
        import json
        template = json.loads((SCRIPT.parent / "bindings-template-v1.json").read_text())
        with self.assertRaisesRegex(ValueError, "BINDINGS_NOT_READY"):
            mod.verify_bindings(template)

    def test_actual_inventory_eligibility_partition(self):
        import json
        cap = SCRIPT.parents[2]
        inv = json.loads((cap / "Q/historical-inactive-artifact-preservation-v4/inventory-v4.json").read_text())
        eligible, retained = mod.select_members(inv["members"])
        self.assertEqual(len(eligible), inv["release_eligible_body_count"])
        self.assertEqual(len(retained), inv["context_member_count"])
        self.assertEqual(sum(r["bytes"] for r in eligible), inv["release_eligible_body_bytes"])

    def test_pinned_release_v2_helper_identity(self):
        helper = mod.pinned_helper()
        self.assertTrue(callable(helper.member_identity))
        self.assertTrue(callable(helper.no_open_handles))
        self.assertTrue(callable(helper.validate_local_members))

if __name__ == "__main__":
    unittest.main(verbosity=2)
