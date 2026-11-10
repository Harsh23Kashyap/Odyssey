"""Publish only an inert pending-review cap candidate through existing bootstrap path."""
from pathlib import Path
import copy
import datetime
import hashlib
import importlib.util
import json
import sys

Q = Path(__file__).resolve().parent
CAP = Q.parents[1]
sys.path.insert(0, str(CAP / 'python'))
from actions import atomic_create, atomic_create_json, campaign_lock
import readiness_cell_cap_extension as cap

sha = lambda data: hashlib.sha256(data).hexdigest()
with campaign_lock(CAP):
    parent = CAP / 'Q/auxiliary-source-transition-v12-preparation-20261110-v1/v11-metadata-preimages/cap/candidate-v11.json'
    original = parent.read_bytes()
    assert sha(original) == '5519ecf2250e391cb54c4a710fde517c96deadbd57daba561e523645dcf259a8'
    source = json.loads(original)
    proposal = copy.deepcopy(source)
    # The exact already-reviewed source delta changes this one expected module pin.
    changed_pins = [k for k in source['source_pins'] if source['source_pins'][k] != cap.TRI_EXPECTED_SOURCE_PINS[k]]
    assert changed_pins == ['python/runtime99_controller_bridge.py'], changed_pins
    proposal['source_pins'] = copy.deepcopy(cap.TRI_EXPECTED_SOURCE_PINS)
    assert not (CAP / cap.TRI_REVIEW_REL).exists()
    assert not (CAP / cap.TRI_ACTIVATION_REL).exists()
    target = CAP / cap.TRI_BOOTSTRAP_CANDIDATE_REL
    assert not target.exists()
    raw = (json.dumps(proposal, indent=2, sort_keys=True) + '\n').encode()
    staged = Q / 'bootstrap-cap-candidate-v12.json'
    atomic_create(staged, raw)
    read, present = cap._read, cap._present
    def overlay_read(root, rel, limit):
        if rel == cap.TRI_BOOTSTRAP_CANDIDATE_REL:
            assert len(raw) <= limit
            return raw
        return read(root, rel, limit)
    def overlay_present(root, rel):
        return True if rel == cap.TRI_BOOTSTRAP_CANDIDATE_REL else present(root, rel)
    cap._read, cap._present = overlay_read, overlay_present
    try:
        checked_raw, checked, proposed_caps = cap._tri_validate_candidate(CAP, proposal['current_absolute_cell_caps'])
        assert checked_raw == raw and checked == proposal
    finally:
        cap._read, cap._present = read, present
    # No review/activation is synthesized. Existing pending-review logic returns
    # the unchanged base map after validating the existing historical owner consent.
    config = json.loads((CAP / 'config/campaign.json').read_bytes())
    atomic_create(target, raw)
    supplied = proposal['current_absolute_cell_caps']
    returned = cap._apply_three_cell_extension(CAP, config, supplied, cap.EXPECTED_AMENDMENT)
    assert returned == supplied
    assert returned != proposed_caps
    assert not (CAP / cap.TRI_REVIEW_REL).exists() and not (CAP / cap.TRI_ACTIVATION_REL).exists()
    result = {'schema_version': 1, 'campaign_id': 'lambda-granular-v3-capture-r10',
              'status': 'INERT_BOOTSTRAP_CAP_VALIDATED_AND_PUBLISHED_NO_EXTENSION_ACTIVATED',
              'completed_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
              'parent_ref': {'path': str(parent.relative_to(CAP)), 'sha256': sha(original)},
              'bootstrap_ref': {'path': str(target.relative_to(CAP)), 'bytes': len(raw), 'sha256': sha(raw)},
              'changed_top_level_fields': ['source_pins'], 'changed_source_pins': changed_pins,
              'existing_owner_consent_verified': True, 'returned_cap_map_equals_current_base': True,
              'new_three_cell_caps_activated': False, 'review_issued': False, 'activation_issued': False,
              'dispatch_authorized': False, 'query_invoked': False,
              'next': 'Ordinary references/local verification/freeze/build; future final v12 cap candidate, independent review and activation still required before dispatch'}
    atomic_create_json(Q / 'bootstrap-cap-result.json', result)
    print(json.dumps(result))
