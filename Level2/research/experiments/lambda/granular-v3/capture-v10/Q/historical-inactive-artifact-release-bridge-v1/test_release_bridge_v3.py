import importlib.util
import pathlib
import unittest

SCRIPT = pathlib.Path(__file__).with_name("release_bridge_v3.py")
spec = importlib.util.spec_from_file_location("release_bridge_v3", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class ReleaseBridgeTests(unittest.TestCase):
    def test_exact_bridge_v3_source_hash(self):
        import hashlib
        self.assertEqual(hashlib.sha256(SCRIPT.read_bytes()).hexdigest(), "dcc207270cd9cb7983c82fea228f22ace5417a4f9f0303123919cc91a70f2870")

    def test_actual_github_run_is_joined_to_hosted_preflight_runner(self):
        import json
        cap = SCRIPT.parents[2]
        run_path = cap / "evidence/actions/b77414f764f04595806a992208ea5d6a/command.stdout.log"
        preflight_path = cap / "Q/hosted-exact-archive-readback-v2/hosted-run-42382642071/preflight.json"
        run = json.loads(run_path.read_bytes())
        preflight = json.loads(preflight_path.read_bytes())
        identity = mod.verify_run_identity(run, preflight)
        self.assertEqual(identity["run_id"], "42382642071")
        self.assertEqual(identity["head_sha"], "5fe6942f5b34bdbc662689500e84ac2edd0656a8")
        self.assertEqual(identity["workflow_id"], 408424526)

    def test_actual_hosted_reader_documents_keep_native_schema(self):
        import json
        cap = SCRIPT.parents[2]
        base = cap / "Q/hosted-exact-archive-readback-v2"
        target_path = base / "targets/historical-cache-v4.json"
        target_raw = target_path.read_bytes()
        target_ref = {"path": target_path.relative_to(cap).as_posix(), "bytes": len(target_raw), "sha256": mod.digest(target_raw)}
        target = json.loads(target_raw)
        run_dir = base / "hosted-run-42382642071"
        read = lambda name: json.loads((run_dir / name).read_bytes())
        audit_path = run_dir / "member-audit.json"
        audit_raw = audit_path.read_bytes()
        audit_ref = {"path": audit_path.relative_to(cap).as_posix(), "bytes": len(audit_raw), "sha256": mod.digest(audit_raw)}
        mod.verify_hosted_reader_chain(target_ref, target, read("preflight.json"), read("STARTED.json"),
                                       read("progress.json"), read("terminal.json"), audit_ref, read("member-audit.json"))
        self.assertEqual(read("terminal.json")["status"], "FULL_GET_AND_ALL_MEMBERS_SHA256_VERIFIED")

    def test_synthetic_succeeded_terminal_is_not_accepted_as_hosted_terminal(self):
        import json
        cap = SCRIPT.parents[2]
        base = cap / "Q/hosted-exact-archive-readback-v2"
        target_path = base / "targets/historical-cache-v4.json"
        target_raw = target_path.read_bytes()
        target_ref = {"path": target_path.relative_to(cap).as_posix(), "bytes": len(target_raw), "sha256": mod.digest(target_raw)}
        target = json.loads(target_raw)
        run_dir = base / "hosted-run-42382642071"
        read = lambda name: json.loads((run_dir / name).read_bytes())
        audit_path = run_dir / "member-audit.json"
        audit_raw = audit_path.read_bytes()
        audit_ref = {"path": audit_path.relative_to(cap).as_posix(), "bytes": len(audit_raw), "sha256": mod.digest(audit_raw)}
        terminal = read("terminal.json")
        terminal["status"] = "SUCCEEDED"
        with self.assertRaisesRegex(ValueError, "HOSTED_TERMINAL_SCHEMA_OR_STATUS"):
            mod.verify_hosted_reader_chain(target_ref, target, read("preflight.json"), read("STARTED.json"),
                                           read("progress.json"), terminal, audit_ref, read("member-audit.json"))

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
        template = json.loads((SCRIPT.parent / "bindings-template-v3.json").read_text())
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
