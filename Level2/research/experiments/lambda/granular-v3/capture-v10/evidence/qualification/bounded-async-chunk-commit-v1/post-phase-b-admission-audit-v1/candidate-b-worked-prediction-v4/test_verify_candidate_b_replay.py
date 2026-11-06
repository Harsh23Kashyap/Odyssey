#!/usr/bin/env python3
"""Small synthetic regressions for v4 replay helpers; no campaign data access."""
from __future__ import annotations

import importlib.util
import pathlib
import sys
import unittest

sys.dont_write_bytecode = True
SCRIPT = pathlib.Path(__file__).with_name("verify_candidate_b_replay.py")
SPEC = importlib.util.spec_from_file_location("candidate_b_v4_under_test", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC is not None and SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class StreamLineTests(unittest.TestCase):
    def collect(self, chunks: list[bytes], target: int = 2) -> tuple[int, bytes]:
        number = 0
        selected = bytearray()
        for chunk in chunks:
            number = MODULE.retain_selected_line_fragment(chunk, number, target, selected, 64)
        return number, bytes(selected)

    def test_pre_target_row_tail_is_not_carried_into_target(self) -> None:
        number, selected = self.collect([b"first-row-fragment", b"-end\nsecond\nthird\n"])
        self.assertEqual(number, 3)
        self.assertEqual(selected, b"second\n")

    def test_target_row_split_across_chunks_is_reassembled(self) -> None:
        number, selected = self.collect([b"first\nsec", b"ond-row", b"-tail\nthird\n"])
        self.assertEqual(number, 3)
        self.assertEqual(selected, b"second-row-tail\n")

    def test_after_target_rows_are_not_appended(self) -> None:
        number, selected = self.collect([b"first\nsecond\n", b"third-row-fragment", b"-end\n"])
        self.assertEqual(number, 3)
        self.assertEqual(selected, b"second\n")

    def test_target_row_size_cap_is_enforced(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "SELECTED_RAW_LINE_SIZE_CAP_EXCEEDED"):
            MODULE.retain_selected_line_fragment(b"12345\n", 1, 2, bytearray(), 5)


class DeltaTests(unittest.TestCase):
    def test_exact_replay_is_valid_and_bit_exact(self) -> None:
        self.assertEqual(
            MODULE.checked_replay_delta_metrics([0.0, -0.0, 0.0], 0.0001),
            {"max_absolute_delta": 0.0, "bit_exact_match": True},
        )

    def test_near_replay_is_valid_but_not_bit_exact(self) -> None:
        self.assertEqual(
            MODULE.checked_replay_delta_metrics([0.00005, 0.0], 0.0001),
            {"max_absolute_delta": 0.00005, "bit_exact_match": False},
        )

    def test_bound_and_out_of_bound_replay_are_rejected(self) -> None:
        for value in (0.0001, 0.00011):
            with self.subTest(value=value), self.assertRaisesRegex(RuntimeError, "REPLAY_FLOAT_DELTA_LIMIT_EXCEEDED"):
                MODULE.checked_replay_delta_metrics([value], 0.0001)

    def test_missing_or_nonfinite_delta_is_rejected(self) -> None:
        for values in ([], [float("nan")], [float("inf")]):
            with self.subTest(values=values), self.assertRaisesRegex(RuntimeError, "REPLAY_DELTA_MISSING_OR_NONFINITE"):
                MODULE.checked_replay_delta_metrics(values, 0.0001)


if __name__ == "__main__":
    unittest.main()
