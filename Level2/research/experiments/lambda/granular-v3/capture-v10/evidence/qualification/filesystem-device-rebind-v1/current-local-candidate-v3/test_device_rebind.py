import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("validate_candidate.py")
spec = importlib.util.spec_from_file_location("candidate_validator_v2", SCRIPT)
validator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validator)

def row(path="a", dev=31, sha="a" * 64):
    return {"path": path, "bytes": 9, "sha256": sha, "dev": dev, "inode": 100, "mode": 420, "mtime_ns": 200, "ctime_ns": 201, "nlink": 1, "kind": "regular"}

class DeviceRebindTests(unittest.TestCase):
    def test_only_device_change_passes_exact_inventory(self):
        result = validator.verify_device_rebind_rows([row()], [row(dev=34)], old_device=31, new_device=34, expected_count=1, expected_bytes=9)
        self.assertEqual(result["only_changed_field"], "dev")

    def test_changed_sha_is_refused(self):
        with self.assertRaisesRegex(validator.Pending, "non_device_row_change"):
            validator.verify_device_rebind_rows([row()], [row(dev=34, sha="b" * 64)], old_device=31, new_device=34, expected_count=1, expected_bytes=9)

    def test_changed_mtime_is_refused(self):
        changed = row(dev=34); changed["mtime_ns"] += 1
        with self.assertRaisesRegex(validator.Pending, "non_device_row_change"):
            validator.verify_device_rebind_rows([row()], [changed], old_device=31, new_device=34, expected_count=1, expected_bytes=9)

    def test_missing_duplicate_or_wrong_device_row_is_refused(self):
        with self.assertRaisesRegex(validator.Pending, "row_count_mismatch"):
            validator.verify_device_rebind_rows([row()], [], old_device=31, new_device=34, expected_count=1, expected_bytes=9)
        with self.assertRaisesRegex(validator.Pending, "duplicate_or_missing_path"):
            validator.verify_device_rebind_rows([row(), row()], [row(dev=34), row(dev=34)], old_device=31, new_device=34, expected_count=2, expected_bytes=18)
        with self.assertRaisesRegex(validator.Pending, "unexpected_row_device"):
            validator.verify_device_rebind_rows([row()], [row(dev=33)], old_device=31, new_device=34, expected_count=1, expected_bytes=9)

    def test_root_identity_requires_same_inode_mode_and_mtime(self):
        old = {"path": ".", "dev": 31, "inode": 7, "mode": 493, "mtime_ns": 11}
        new = {**old, "dev": 34}
        validator.verify_device_rebind_root(old, new, old_device=31, new_device=34)
        changed = {**new, "inode": 8}
        with self.assertRaisesRegex(validator.Pending, "root_identity_changed_beyond_device"):
            validator.verify_device_rebind_root(old, changed, old_device=31, new_device=34)

if __name__ == "__main__":
    unittest.main()
