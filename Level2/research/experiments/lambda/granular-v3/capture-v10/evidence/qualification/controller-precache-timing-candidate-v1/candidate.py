"""Source-only candidate for timing pre-dispatch cache and disk guards.

Not installed. The continuation is the existing post-guard controller body.
"""
import shutil
from pathlib import Path

from operations import ControllerTimings, timed_call


def execute_attempt_candidate(root, config, block, cell, state, client, s3, deployment,
                              auditor=None, worker_selection=None, *,
                              cache_guard, continue_attempt, disk_usage=shutil.disk_usage):
    """Measure predispatch guards, then hand off to unchanged post-guard logic.

    `continue_attempt` represents the existing body beginning at base/request
    construction. This boundary intentionally keeps admission, ledger fsync,
    DISPATCH, SDK invoke, response drain, and settlement in their original order.
    """
    if block == 'auxiliary':
        if not isinstance(worker_selection, dict) or worker_selection.get('role') not in ('output', 'auxiliary_t'):
            raise ValueError('AUXILIARY_ROLE_NOT_QUALIFIED')
    elif worker_selection is not None:
        raise ValueError('AUXILIARY_ROLE_OUTSIDE_AUXILIARY_BLOCK')
    root = Path(root)
    attempt_id = str(__import__('uuid').uuid4())
    base = root / ('evidence/sealed-reserve/attempts' if block == 'reserve' else 'evidence/attempts') / block / cell['cell_id'] / attempt_id
    timer = ControllerTimings(base, attempt_id, operation='invoke_including_cache_predispatch_v1')
    with timer.activate():
        timed_call('remote_cache_predispatch', cache_guard, root, config)
        # 16 GiB raw trace + bounded SQLite audit/index/temp work; stop before a billable dispatch.
        if disk_usage(root).free < 48 * 1024 ** 3:
            raise RuntimeError('LOCAL_ARCHIVE_DISK_GUARD: need 48 GiB free before invocation; remote evidence remains intact')
        return continue_attempt(root, config, block, cell, state, client, s3, deployment,
                                auditor=auditor, worker_selection=worker_selection,
                                attempt_id=attempt_id, base=base, timer=timer)
