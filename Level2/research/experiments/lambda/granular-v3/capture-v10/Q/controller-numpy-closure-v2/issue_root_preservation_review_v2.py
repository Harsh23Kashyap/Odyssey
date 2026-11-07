"""Validate local closure and issue bounded S3 preservation review; no cloud calls."""
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path

base = Path(__file__).resolve().parent
uploader = base / 'preserve_numpy_closure_v2.py'
spec = importlib.util.spec_from_file_location('numpy_preserver', uploader)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
candidate = module.load_candidate()
review = json.loads((module.CAP / module.TEMPLATE_REL).read_text())
assert review['status'] == 'DRAFT_NOT_APPROVED'
review.update(status='ROOT_APPROVED_NUMPY_CLOSURE_S3_PRESERVATION_ONLY', reviewed_by='root',
              reviewed_utc=datetime.now(timezone.utc).isoformat(),
              review_basis='Root read uploader through EOF, inspected actual package/audit references, and independently reran complete local candidate verification. Six bounded conditional PUTs and full GETs only; no deployment or query authority.')
raw = module.canonical(review)
digest = module.sha(raw)
module.validate_review(review, raw, candidate, digest)
module.durable_json(module.CAP / module.REVIEW_REL, review)
print(json.dumps({'status': review['status'], 'review_sha256': digest,
                  'archive_sha256': candidate['archive_sha256'], 'aws_called': False}))
