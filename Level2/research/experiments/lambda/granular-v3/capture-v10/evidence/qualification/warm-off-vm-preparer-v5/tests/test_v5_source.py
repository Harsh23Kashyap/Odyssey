"""Source-only checks for the v5 preparer and outer storage guard."""
import importlib.util
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import storage_guard

spec = importlib.util.spec_from_file_location("warmoff_prepare_v5", HERE / "prepare.py")
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)


class V5SourceTests(unittest.TestCase):
    def test_disk_floor_boundaries_are_exact(self):
        floor = 48 * 1024**3
        gib = 1024**3
        half_gib = 512 * 1024**2
        self.assertTrue(storage_guard.start_allowed(floor + gib, floor, gib))
        self.assertFalse(storage_guard.start_allowed(floor + gib - 1, floor, gib))
        self.assertFalse(storage_guard.stop_required(floor + half_gib, floor, half_gib))
        self.assertTrue(storage_guard.stop_required(floor + half_gib - 1, floor, half_gib))

    def test_storage_guard_owns_process_group_and_fixed_poll(self):
        source = (HERE / "storage_guard.py").read_text()
        self.assertIn("start_new_session=True", source)
        self.assertIn("os.killpg(proc.pid", source)
        self.assertIn("if args.poll_ms != 100", source)
        self.assertIn("CANCELLED_STORAGE_FLOOR", source)
        self.assertIn("storage_cancelled", source)

    def test_guest_adaptation_paces_warm_only_and_sets_both_helpers(self):
        template = (prepare.PACKET / "tools/guest_al2023_warmoff_diagnostic_v1.sh").read_text()
        adapted = prepare.adapt_guest(template)
        self.assertEqual(adapted.count("--sampler-window-seconds 13"), 1)
        self.assertEqual(adapted.count("--helper-mmap-threshold-bytes 131072"), 2)
        self.assertIn("--rounds 20 --sampler-window-seconds 13 --helper-mmap-threshold-bytes 131072", adapted)
        self.assertIn("--rounds 2 --helper-mmap-threshold-bytes 131072", adapted)
        self.assertIn('printf "%s\\n" "$warm_rc"', adapted)
        self.assertIn('printf "%s\\n" "$fresh_rc"', adapted)

    def test_preparer_pins_v2_and_retains_inner_1800_second_guard(self):
        source = (HERE / "prepare.py").read_text()
        self.assertIn("FOLLOWUP_INVENTORY_SHA='5f8496e2c070a26f8380767101f93d3af95389d3d5891b003a0f8486f0957485'", source)
        self.assertIn("FOLLOWUP_MANIFEST_SHA='57dfacf4e6172b273861939e5576cc0e4d6f6e6ba76d07afe87a81688fed86d9'", source)
        self.assertIn("'--max-seconds','1800'", source)
        self.assertIn("'--poll-ms','100'", source)
        self.assertIn("launch-storage-guard.sh", source)
        self.assertNotIn("warm-off-run003-work", source)


if __name__ == "__main__":
    unittest.main()
