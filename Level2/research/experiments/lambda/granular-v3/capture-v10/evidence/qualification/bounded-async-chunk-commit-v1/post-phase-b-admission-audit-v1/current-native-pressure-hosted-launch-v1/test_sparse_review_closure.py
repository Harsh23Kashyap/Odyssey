"""Exact reviewed source closure must be available after non-cone sparse checkout."""
import json,unittest
from pathlib import Path,PurePosixPath
HERE=Path(__file__).resolve().parent
def sparse_patterns(text):
 lines=text.splitlines();blocks=[]
 for n,line in enumerate(lines):
  if line.strip()!="sparse-checkout: |":continue
  indent=len(line)-len(line.lstrip())
  for item in lines[n+1:]:
   if not item.strip():continue
   if len(item)-len(item.lstrip())<=indent:break
   blocks.append(item.strip())
 if len(blocks)==0:raise ValueError("SPARSE_CHECKOUT_BLOCK_REQUIRED")
 return blocks
def covered(relative,patterns):
 q=PurePosixPath(relative)
 if q.is_absolute() or ".." in q.parts:return False
 for raw in patterns:
  # This workflow uses positive literal anchored paths only. Refuse permissive
  # glob inference; an exact file or explicitly slash-terminated directory wins.
  if not raw.startswith("/") or any(c in raw for c in "*?!["):
   raise ValueError("UNSUPPORTED_SPARSE_PATTERN")
  value=raw[1:]
  if raw.endswith("/"):
   if relative.startswith(value):return True
  elif relative==value:return True
 return False
class SparseClosureTests(unittest.TestCase):
 def test_every_actual_review_file_is_in_sparse_checkout(self):
  review=json.loads((HERE/"root-execution-review-v1.json").read_text())
  patterns=sparse_patterns((HERE/"workflow-candidate.yml").read_text())
  missing=[r["path"] for r in review["files"] if not covered("Level2/research/experiments/lambda/granular-v3/capture-v10/"+r["path"],patterns)]
  self.assertEqual(missing,[],"Reviewed files unavailable on hosted runner: "+repr(missing))
 def test_missing_setup_receipt_source_is_refused(self):
  rel="Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-bootstrap-hosted-launch-v1/setup_read_secrets.py"
  patterns=sparse_patterns((HERE/"workflow-candidate.yml").read_text())
  reduced=[p for p in patterns if not covered(rel,[p])]
  self.assertFalse(covered(rel,reduced))
 def test_exact_file_directory_and_sibling_distinction(self):
  self.assertTrue(covered("a/b.py",["/a/b.py"]))
  self.assertFalse(covered("a/b.py.extra",["/a/b.py"]))
  self.assertTrue(covered("a/dir/x.py",["/a/dir/"]))
  self.assertFalse(covered("a/directory/x.py",["/a/dir/"]))
  with self.assertRaises(ValueError):covered("a/x.py",["/a/*"])
if __name__=="__main__":unittest.main()
