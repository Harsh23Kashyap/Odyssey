"""Install an exact reviewed source delta while dispatch remains closed."""
from pathlib import Path
import datetime
import hashlib
import json
import os
import shutil
import sys
import tempfile

Q = Path(__file__).resolve().parent
CAP = Q.parents[1]
sys.path.insert(0, str(CAP / 'python'))
import actions
import campaign
import controller

REVIEW = CAP / 'Q/auxiliary-v12-prefreeze-root-review-20261110-v1/prefreeze-source-root-review-v1.json'
COMBINED = CAP / 'Q/auxiliary-source-transition-v12-combined-20261110-v2/result.json'
PUBLICATION = CAP / 'Q/recorder-backpressure-review-20261109-v1/activation-v12/source-transition/prefreeze-source-root-review-v1.json'
AID = '4bef18e4-c007-484a-85ad-da8efa6cdf27'

def sha(path):
    return actions.digest(path)

def bound(ref):
    rel = Path(ref['path'])
    assert not rel.is_absolute() and '..' not in rel.parts
    assert not any('reserve' in part.lower() for part in rel.parts)
    path = CAP / rel
    assert path.resolve().is_relative_to(CAP) and path.is_file() and not path.is_symlink()
    assert sha(path) == ref['sha256']
    if 'bytes' in ref:
        assert path.stat().st_size == ref['bytes']
    return path

def check_refs(value):
    if isinstance(value, dict):
        if {'path', 'sha256'} <= value.keys():
            bound(value)
        else:
            for item in value.values():
                check_refs(item)
    elif isinstance(value, list):
        for item in value:
            check_refs(item)

def checks():
    assert sha(REVIEW) == 'acf786dcf80e93f67ee3b424a99b9f411674af6fd01017cd4988e9c836a75f35'
    assert sha(COMBINED) == '7fbac4dd7ee451bfd1b326d97417e7bd4311e48869beb9a61c04215169fdf5f5'
    review = json.loads(REVIEW.read_bytes())
    assert review['status'] == 'ROOT_REVIEWED_RUNTIME99_CONTROLLER_PREFREEZE_SOURCE_PLAN'
    assert not any(review[k] for k in ('campaign_admission', 'deployment_authorized', 'dispatch_authorized'))
    check_refs(review)
    rows = json.loads(COMBINED.read_bytes())['source_patch']
    assert len(rows) == 7 and len({row['path'] for row in rows}) == 7
    for row in rows:
        bound(row['before'])
        bound(row['candidate'])
    assert not PUBLICATION.exists()
    assert sha(CAP / 'evidence/source/freeze.json') == 'b53adbfc06d7b44fa97d4477780b3cd346eaddecca44ec6c8fd9ed843ab6bbd5'
    assert sha(CAP / 'evidence/build/manifest.json') == 'ac9375302948882f61b84f4f32bfc9639458b0b9bf626f2a8a56d4f605e0228c'
    terminal = json.loads((CAP / 'evidence/actions/0ec2bb2652a948b584f2216f56b5c9a4/terminal.json').read_bytes())
    assert terminal['status'] == 'SUCCEEDED'
    config = json.loads((CAP / 'config/campaign.json').read_bytes())
    controller.require_no_unresolved_query_dispatches(CAP, config)
    outcome = json.loads((CAP / 'Q/settled-recorder-loss-4bef18e4-v1/outcome.raw.json').read_bytes())
    assert controller.reviewed_recorder_capacity_loss(CAP, config, 'overhead', outcome, [])
    return rows, review

if __name__ == '__main__':
    if sys.flags.optimize:
        raise RuntimeError('OPTIMIZED_ASSERTIONS_FORBIDDEN')
    with actions.campaign_lock(CAP):
        rows, review = checks()
        freeze_before = sha(CAP / 'evidence/source/freeze.json')
        build_before = sha(CAP / 'evidence/build/manifest.json')
        def body(directory):
            checked_rows, checked_review = checks()
            preserved = []
            paths = [CAP / r['path'] for r in checked_rows]
            paths += [CAP / 'evidence/source/freeze.json', CAP / 'evidence/build/manifest.json']
            metadata_parent = CAP / 'Q/auxiliary-source-transition-v12-preparation-20261110-v1/v11-metadata-preimages'
            assert metadata_parent.is_dir()
            paths += sorted(metadata_parent.rglob('*.json'))
            for source in paths:
                target = Q / 'preimages-v2' / source.relative_to(CAP)
                target.parent.mkdir(parents=True, exist_ok=True)
                assert not target.exists()
                shutil.copy2(source, target)
                assert sha(source) == sha(target)
                preserved.append({'path': str(target.relative_to(CAP)), 'sha256': sha(target),
                                  'bytes': target.stat().st_size})
            for row in checked_rows:
                target, source = CAP / row['path'], CAP / row['candidate']['path']
                mode = target.stat().st_mode & 0o777
                fd, temporary = tempfile.mkstemp(prefix='.v12-install-', dir=target.parent)
                try:
                    with os.fdopen(fd, 'wb') as stream:
                        stream.write(source.read_bytes()); stream.flush(); os.fsync(stream.fileno())
                    os.chmod(temporary, mode)
                    os.replace(temporary, target)
                finally:
                    if os.path.exists(temporary): os.unlink(temporary)
                assert sha(target) == row['candidate']['sha256']
            actions.atomic_create(PUBLICATION, REVIEW.read_bytes())
            assert sha(PUBLICATION) == sha(REVIEW)
            assert sha(CAP / 'evidence/source/freeze.json') == freeze_before
            assert sha(CAP / 'evidence/build/manifest.json') == build_before
            result = {'schema_version': 1, 'campaign_id': 'lambda-granular-v3-capture-r10',
                      'status': 'SEVEN_REVIEWED_SOURCES_INSTALLED_PREFREEZE_REVIEW_PUBLISHED_NOT_ADMITTED',
                      'completed_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                      'installed': [r['path'] for r in checked_rows], 'preimages': preserved,
                      'review_path': str(PUBLICATION.relative_to(CAP)), 'review_sha256': sha(PUBLICATION),
                      'canonical_freeze_unchanged': True, 'canonical_build_unchanged': True,
                      'query_invoked': False, 'deployment_authorized': False,
                      'next': 'Actual installed bridge replay, full local verification, source freeze, qualified-runtime99 controller build, final source/bridge/cap verifiers and ordinary gates before any dispatch'}
            output = Q / 'result.json'; actions.atomic_create_json(output, result)
            return {**result, 'artifact_paths': [output, PUBLICATION, *[CAP / r['path'] for r in checked_rows]]}
        result = actions.run_action(CAP, 'install-reviewed-v12-controller-source', [sys.executable, str(Path(__file__).resolve())], body,
            inputs=[Path(__file__).resolve(), REVIEW, COMBINED, *[CAP / r['path'] for r in rows],
                    *[CAP / r['candidate']['path'] for r in rows]],
            why='Install only the previously reviewed exact controller/test delta after terminal settled-loss preservation and review; do not deploy or dispatch')
        print(json.dumps({'action_id': result['action_id'], 'status': result['status'], 'result': result['result']}))
