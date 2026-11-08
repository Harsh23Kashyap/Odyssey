from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("v9_input_proposal", HERE / "prepare_v9_package_input_proposal.py")
assert spec and spec.loader
proposal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(proposal)


class V9InputProposalTests(unittest.TestCase):
    def test_invalid_publication_action_id_refused_before_reads(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(proposal.ProposalError, "ACTION_ID_FORMAT"):
                proposal.collect(Path(temp), "not-an-action-id")
            self.assertFalse((Path(temp) / proposal.OUTPUT_REL).exists())

    def test_missing_source_or_publication_refs_refuse_without_writing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with self.assertRaises(FileNotFoundError):
                proposal.collect(root, "a" * 32)
            self.assertFalse((root / proposal.OUTPUT_REL).exists())


if __name__ == "__main__":
    unittest.main()
