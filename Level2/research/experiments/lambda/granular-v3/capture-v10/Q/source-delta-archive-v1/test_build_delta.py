import hashlib
import importlib.util
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("source_delta", HERE / "build_delta.py")
delta = importlib.util.module_from_spec(spec)
spec.loader.exec_module(delta)


def row(path, body):
    return {"path": path, "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}


class SourceDeltaTests(unittest.TestCase):
    def test_exact_three_replacements_and_one_addition_reconstruct(self):
        base = [
            row("python/campaign.py", b"old campaign"),
            row("python/readiness_budget_epoch_admission.py", b"old admission"),
            row("python/readiness_budget_epoch_policy.py", b"old policy"),
            row("python/untouched.py", b"same"),
        ]
        current = [
            row("python/campaign.py", b"new campaign"),
            row("python/readiness_budget_epoch_admission.py", b"new admission"),
            row("python/readiness_budget_epoch_policy.py", b"new policy"),
            row("python/untouched.py", b"same"),
            row("python/current_native_qualification_transition.py", b"new gate"),
        ]
        composed, changed = delta.compose_rows(base, current)
        self.assertEqual(changed, delta.CHANGED)
        self.assertEqual(composed, sorted(current, key=lambda item: item["path"]))

    def test_unlisted_changed_body_is_rejected(self):
        base = [row("python/campaign.py", b"old"), row("python/untouched.py", b"old")]
        current = [
            row("python/campaign.py", b"new"),
            row("python/untouched.py", b"changed"),
            row("python/current_native_qualification_transition.py", b"gate"),
        ]
        with self.assertRaisesRegex(ValueError, "CHANGED_PATHSET"):
            delta.compose_rows(base, current)

    def test_missing_gate_addition_is_rejected(self):
        base = [row("python/campaign.py", b"old"), row("python/untouched.py", b"same")]
        current = [row("python/campaign.py", b"new"), row("python/untouched.py", b"same")]
        with self.assertRaisesRegex(ValueError, "ADDED_PATHSET"):
            delta.compose_rows(base, current)

    def test_duplicate_source_path_is_rejected(self):
        base = [row("python/campaign.py", b"old"), row("python/campaign.py", b"old")]
        current = [row("python/campaign.py", b"new"), row("python/current_native_qualification_transition.py", b"gate")]
        with self.assertRaisesRegex(ValueError, "DUPLICATE_PATH"):
            delta.compose_rows(base, current)

    def test_changed_path_set_is_exact_not_subset(self):
        base = [row(path, b"old") for path in sorted(delta.DELTA - {"python/current_native_qualification_transition.py"})]
        base.append(row("python/untouched.py", b"same"))
        current = [row(path, b"new") for path in sorted(delta.DELTA - {"python/current_native_qualification_transition.py"})]
        current.extend([row("python/untouched.py", b"same"), row("python/current_native_qualification_transition.py", b"gate")])
        self.assertEqual(delta.compose_rows(base, current)[1], delta.CHANGED)


if __name__ == "__main__":
    unittest.main()
