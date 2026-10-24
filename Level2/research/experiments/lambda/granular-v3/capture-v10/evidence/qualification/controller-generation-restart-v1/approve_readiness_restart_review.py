"""Apply the exact readiness-prefix candidate reviewed by the root engineer."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / 'python'))
from actions import atomic_create_json, digest
from controller import deployment_generation_cohort, ledger_path, read_records

candidate_path = HERE / 'readiness-restart-review-candidate.json'
assert digest(candidate_path) == '28f882e70b831ed40b0f4695ef8f5163ebc3d93c3518554a68326969774a6249'
review = json.loads(candidate_path.read_text())
assert review['status'] == 'CANDIDATE_PENDING_ROOT_ENGINEERING_REVIEW'
assert review['candidate_sha256'] == 'de766d8e47a544fcccfe4318eb130f1314984aeaee4b264f599721590dce694b'
review.update(status='ENGINEERING_REVIEWED_RESTART_APPROVED',
              reviewed_utc=datetime.now(timezone.utc).isoformat(),
              canonical_receipt_written=True,
              root_approval_candidate_file_sha256=digest(candidate_path))
path = ROOT / review['canonical_destination']
assert path == ROOT / 'evidence/reviews/deployment-generation-restarts/readiness.json'
atomic_create_json(path, review)
config = json.loads((ROOT / 'config/campaign.json').read_text())
order = json.loads((ROOT / 'evidence/orders/readiness.json').read_text())
records = read_records(ledger_path(ROOT, 'readiness'))
cohort = deployment_generation_cohort(ROOT, config, 'readiness', order, records, True)
assert cohort['historical_attempt_ids'] == ['9f80c58e-9b83-4dd6-8a16-6368ea23e671']
assert not cohort['current_attempt_ids']
print(json.dumps({'status': 'REVIEWED_READINESS_PREFIX_ACCEPTED',
                  'review_sha256': digest(path), 'historical_attempts_charged': 1,
                  'current_attempts': 0, 'invoked': False}))
