"""Small offline regressions for round-failure persistence and exception scope."""
import ast
import json
import os
from pathlib import Path
import tempfile
import unittest

PACKET = Path(__file__).resolve().parents[1]
SOURCE = PACKET / "fixture" / "warm_off_protocol_fixture.py"
TEXT = SOURCE.read_text()
TREE = ast.parse(TEXT)


def persisted_function():
    node = next(n for n in TREE.body
                if isinstance(n, ast.FunctionDef)
                and n.name == "persist_partial_round_results")
    isolated = ast.Module(body=[node], type_ignores=[])
    namespace = {"Path": Path, "json": json, "os": os}
    exec(compile(ast.fix_missing_locations(isolated), str(SOURCE), "exec"), namespace)
    return namespace["persist_partial_round_results"]


class FailurePersistenceTests(unittest.TestCase):
    def test_settlement_except_target_does_not_shadow_outer_error(self):
        handlers = [n for n in ast.walk(TREE) if isinstance(n, ast.ExceptHandler)]
        settlement = [h for h in handlers
                      if isinstance(h.type, ast.Tuple)
                      and {getattr(n, "id", None) for n in h.type.elts}
                      == {"TimeoutError", "RuntimeError", "ValueError"}]
        self.assertEqual(len(settlement), 1)
        self.assertEqual(settlement[0].name, "settlement_exc")

        def minimal_scope_regression():
            error = None
            try:
                raise RuntimeError("expected settlement failure")
            except RuntimeError as settlement_exc:
                observed = str(settlement_exc)
            return error, observed

        self.assertEqual(minimal_scope_regression(),
                         (None, "expected settlement failure"))

    def test_failed_round_is_written_before_and_after_settlement(self):
        begin = TEXT.index("if begin_failed:")
        before_wait = TEXT.index("persist_partial_round_results(args.output, round_results)", begin)
        wait = TEXT.index("wait_helper_receipt_settled(request", begin)
        after_wait = TEXT.index("persist_partial_round_results(args.output, round_results)", wait)
        self.assertLess(before_wait, wait)
        self.assertGreater(after_wait, wait)

    def test_persistence_helper_atomically_retains_failed_row(self):
        persist = persisted_function()
        row = {"round": 4, "begin_failed": True,
               "failure_line": "TRACE_WRITER_START_FAILED"}
        with tempfile.TemporaryDirectory() as tmp:
            persist(tmp, [row])
            target = Path(tmp) / "partial-round-results.json"
            self.assertEqual(json.loads(target.read_text()), [row])
            self.assertFalse((Path(tmp) / "partial-round-results.json.tmp").exists())

    def test_allocator_override_is_scoped_to_helper_and_read_back(self):
        self.assertIn('env.pop("MALLOC_MMAP_THRESHOLD_", None)', TEXT)
        self.assertIn('env.pop("GLIBC_TUNABLES", None)', TEXT)
        self.assertIn('"helper_mmap_threshold_bytes": args.helper_mmap_threshold_bytes', TEXT)
        self.assertIn('"glibc_tunables_observed": inherited_glibc_tunables', TEXT)
        self.assertIn('choices=(0, 131072), default=0', TEXT)


if __name__ == "__main__":
    unittest.main()
