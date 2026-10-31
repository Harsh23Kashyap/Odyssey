"""Durable action receipts. Execution evidence precedes human-readable prose."""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import shlex
from datetime import datetime, timezone
import time
import uuid


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def json_bytes(value):
    return (json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + '\n').encode()


def atomic_create(path, data):
    """Publish immutable bytes without an overwrite race; identical replay is safe."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError(f'SYMLINK_OUTPUT: {path}')
    temporary = path.with_name('.' + path.name + '.' + uuid.uuid4().hex + '.tmp')
    with temporary.open('xb') as output:
        output.write(data)
        output.flush()
        os.fsync(output.fileno())
    try:
        try:
            os.link(temporary, path)
        except FileExistsError:
            if path.is_symlink() or path.read_bytes() != data:
                raise ValueError(f'IMMUTABLE_OUTPUT_CONFLICT: {path}')
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def atomic_create_json(path, value):
    return atomic_create(path, json_bytes(value))


def supersede_json(path, value, history_dir):
    """Replace a mutable gate pointer while retaining its exact prior bytes."""
    path = Path(path)
    encoded = json_bytes(value)
    if not path.exists():
        return atomic_create(path, encoded)
    old = path.read_bytes()
    if old == encoded:
        return path
    history = Path(history_dir) / (path.name + '.' + hashlib.sha256(old).hexdigest() + '.json')
    atomic_create(history, old)
    temporary = path.with_name('.' + path.name + '.' + uuid.uuid4().hex + '.tmp')
    with temporary.open('xb') as output:
        output.write(encoded); output.flush(); os.fsync(output.fileno())
    try:
        os.replace(temporary, path)
        fd = os.open(path.parent, os.O_RDONLY)
        try: os.fsync(fd)
        finally: os.close(fd)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def append_jsonl(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise ValueError('SYMLINK_LEDGER')
    with path.open('a') as out:
        fcntl.flock(out, fcntl.LOCK_EX)
        out.write(json.dumps(value, separators=(',', ':'), allow_nan=False) + '\n')
        out.flush()
        os.fsync(out.fileno())


@contextlib.contextmanager
def campaign_lock(root, name='campaign'):
    path = Path(root) / 'evidence' / 'locks' / (name + '.lock')
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError('ANOTHER_OPERATION_IS_ACTIVE') from error
        yield


def artifact(path, root):
    path, root = Path(path).resolve(), Path(root).resolve()
    return {'path': str(path.relative_to(root)), 'bytes': path.stat().st_size,
            'sha256': digest(path)}


SEALED_SCOPE_ENV = 'GRANULAR_EVIDENCE_SENSITIVITY'

def reserve_scope(operation, argv, explicit=False):
    inherited = os.environ.get(SEALED_SCOPE_ENV)
    if inherited not in (None, 'SEALED_RESERVE'):
        raise ValueError('INVALID_EVIDENCE_SENSITIVITY')
    args = list(map(str, argv))
    campaign_command = any(Path(x).name == 'campaign.py' for x in args)
    known = operation == 'reserve' or campaign_command and 'reserve' in args
    # Known entrypoints can use argparse equals or abbreviated options.
    # Opaque wrappers must opt in; filenames merely containing reserve do not.
    for i, arg in enumerate(args):
        if arg.startswith('--'):
            key, equal, value = arg.partition('=')
            selected = value if equal else (args[i+1] if i+1 < len(args) else None)
            relevant = key == '--block' or campaign_command and any(option.startswith(key) for option in ('--block', '--until'))
            if relevant and selected == 'reserve': known = True
    return bool(explicit or inherited == 'SEALED_RESERVE' or known)

def private_directory(root, directory):
    root = Path(root).resolve()
    directory = Path(directory)
    if not directory.is_absolute(): directory = root / directory
    if '..' in directory.parts: raise ValueError('SEALED_DIRECTORY_TRAVERSAL')
    private = root / 'evidence/sealed-reserve'
    # A similarly named component in ordinary actions is never private.
    selected = directory if directory.is_relative_to(private) else private / 'subprocess' / uuid.uuid4().hex
    for path in (selected, *selected.parents):
        if path.is_symlink(): raise ValueError('SEALED_DIRECTORY_SYMLINK')
    return selected

def public_reserve_result(result, status):
    safe = {'integrity_only': True, 'status': status}
    if not isinstance(result, dict): return safe
    if result.get('block') == 'reserve': safe['block'] = 'reserve'
    states = {'CAPTURE_COMPLETE', 'PARTIAL', 'STOP_REQUESTED', 'PAUSED_RECORDER_FAILURE',
              'PAUSED_REMOTE_CACHE', 'PAUSED_CACHE_HOLD', 'EXPECTED_FAILURE_VALIDATION_INCOMPLETE'}
    if isinstance(result.get('state'), str) and result['state'] in states: safe['state'] = result['state']
    for name in ('collection_complete', 'platform_complete', 'platform_gate_eligible'):
        if type(result.get(name)) is bool: safe[name] = result[name]
    return safe

@contextlib.contextmanager
def inherited_reserve_scope(sensitive):
    previous = os.environ.get(SEALED_SCOPE_ENV)
    if sensitive: os.environ[SEALED_SCOPE_ENV] = 'SEALED_RESERVE'
    try: yield
    finally:
        if previous is None: os.environ.pop(SEALED_SCOPE_ENV, None)
        else: os.environ[SEALED_SCOPE_ENV] = previous

def run_action(root, operation, argv, function, inputs=(), why='', *, sealed_reserve=False):
    sensitive = reserve_scope(operation, argv, sealed_reserve)
    with inherited_reserve_scope(sensitive):
        return _run_action(root, operation, argv, function, inputs, why, sensitive=sensitive)

def _run_action(root, operation, argv, function, inputs=(), why='', *, sensitive=False):
    """Write STARTED first, then a separate immutable terminal receipt.

    A crash leaves STARTED without terminal evidence. It never implies success.
    The callable returns a dict with optional artifact_paths (files under root).
    """
    root = Path(root).resolve()
    action_id = uuid.uuid4().hex
    public_directory = root / 'evidence' / 'actions' / action_id
    directory = private_directory(root, root / 'evidence/sealed-reserve/actions' / action_id) if sensitive else public_directory
    started = {'schema_version': 3, 'action_id': action_id, 'operation': operation,
               'status': 'STARTED', 'started_utc_ns': time.time_ns(),
               'argv': [str(arg) for arg in argv], 'cwd': str(root), 'why': why,
               'inputs': [{'path': str(Path(p).resolve()), 'sha256': digest(p)} for p in inputs]}
    if sensitive:
        atomic_create_json(public_directory / 'started.json', {'schema_version': 3, 'action_id': action_id, 'operation': operation, 'status': 'STARTED', 'sensitivity': 'SEALED_RESERVE'})
    atomic_create_json(directory / 'started.json', started)
    snapshots = []
    for item in started['inputs']:
        path = Path(item['path'])
        # Only explicitly supplied project source/config files; never credentials or environment.
        if (path.is_relative_to(root) and path.suffix in ('.py', '.rs', '.toml', '.json', '.sql')
                and path.stat().st_size <= 32 * 1024 * 1024
                and not any(part.startswith('.') for part in path.relative_to(root).parts)):
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != item['sha256']:
                raise ValueError('ACTION_INPUT_CHANGED_DURING_START')
            snapshot = directory / 'input-snapshots' / item['sha256']
            atomic_create(snapshot, data)
            snapshots.append(dict(item, archived_path=str(snapshot.relative_to(root))))
    atomic_create_json(directory / 'input-snapshots.json', snapshots)
    begin = time.monotonic_ns()
    def publish_terminal(receipt):
        if not sensitive:
            atomic_create_json(directory / 'terminal.json', receipt)
            return receipt
        sealed = root / 'evidence/sealed-reserve/actions' / action_id / 'terminal.json'
        atomic_create_json(sealed, receipt)
        # Ordinary action index exposes integrity/status only, including on failure.
        public = {k: receipt[k] for k in ('schema_version', 'action_id', 'operation', 'status')}
        public['sensitivity'] = 'SEALED_RESERVE'
        safe_result = public_reserve_result(receipt.get('result', {}), receipt['status'])
        public.update(outputs=[], result=safe_result,
                      sealed_receipt={'path': str(sealed.relative_to(root)), 'sha256': digest(sealed)})
        atomic_create_json(public_directory / 'terminal.json', public)
        return public
    try:
        result = function(directory) or {}
        paths = result.pop('artifact_paths', [])
        receipt = dict(started, status='SUCCEEDED', completed_utc_ns=time.time_ns(),
                       elapsed_ns=time.monotonic_ns() - begin, exit_code=0,
                       outputs=[artifact(p, root) for p in paths], result=result)
    except BaseException as error:
        receipt = dict(started, status='FAILED' if isinstance(error, Exception) else 'INTERRUPTED',
                       completed_utc_ns=time.time_ns(), elapsed_ns=time.monotonic_ns() - begin,
                       exit_code=getattr(error, 'returncode', None),
                       error={'type': type(error).__name__, 'message': str(error)})
        publish_terminal(receipt)
        if sensitive:
            raise RuntimeError('SEALED_RESERVE_ACTION_FAILED_DETAILS_SEALED') from None
        raise
    return publish_terminal(receipt)


def subprocess_checked(argv, root, receipt_dir, name='command', env=None):
    """Record actual argv and exit; never accept an output file as exit proof."""
    directory = Path(receipt_dir)
    if env is not None and env.get(SEALED_SCOPE_ENV) not in (None, 'SEALED_RESERVE'):
        raise ValueError('INVALID_EVIDENCE_SENSITIVITY')
    sensitive = reserve_scope('subprocess', argv, env is not None and env.get(SEALED_SCOPE_ENV) == 'SEALED_RESERVE')
    root = Path(root).resolve()
    if sensitive:
        directory = private_directory(root, directory)
    if sensitive:
        env = dict(os.environ if env is None else env, **{SEALED_SCOPE_ENV: 'SEALED_RESERVE'})
    atomic_create_json(directory / f'{name}-started.json', {
        'argv': list(map(str, argv)), 'cwd': str(Path(root).resolve()),
        'started_utc_ns': time.time_ns(), 'status': 'STARTED'})
    with (directory / f'{name}.stdout.log').open('xb') as stdout, (directory / f'{name}.stderr.log').open('xb') as stderr:
        completed = subprocess.run(list(map(str, argv)), cwd=root, env=env,
                                   stdout=stdout, stderr=stderr, check=False)
    atomic_create_json(directory / f'{name}-exit.json', {
        'argv': list(map(str, argv)), 'exit_code': completed.returncode,
        'completed_utc_ns': time.time_ns(),
        'stdout_sha256': digest(directory / f'{name}.stdout.log'),
        'stderr_sha256': digest(directory / f'{name}.stderr.log')})
    if completed.returncode:
        if sensitive:
            raise RuntimeError('SEALED_RESERVE_SUBPROCESS_FAILED_DETAILS_SEALED') from None
        raise subprocess.CalledProcessError(completed.returncode, argv)
    return completed


def render_journal(root):
    """Refresh only our marked section; preserve the engineer's narrative."""
    root = Path(root)
    path = root / 'ENGINEERING-JOURNAL.md'
    start, end = '<!-- ACTION-RECEIPTS:BEGIN -->', '<!-- ACTION-RECEIPTS:END -->'
    prefix = ''
    config_path = root / 'config/campaign.json'
    documentation = json.loads(config_path.read_text()).get('documentation', {}) if config_path.exists() else {}
    if documentation.get('canonical_journal'):
        path = (root / documentation['canonical_journal']).resolve()
        if path != root.parent.resolve() / 'ENGINEERING-JOURNAL.md':
            raise ValueError('CANONICAL_JOURNAL_MUST_BE_PARENT_PHASE_JOURNAL')
        namespace = documentation.get('receipt_namespace')
        if namespace not in ('CLOUDWATCH-V1', 'CLOUDWATCH-V2', 'CAPTURE-V3', 'CAPTURE-V4', 'CAPTURE-V5', 'CAPTURE-V6', 'CAPTURE-V7', 'CAPTURE-V8', 'CAPTURE-V9', 'CAPTURE-R10'):
            raise ValueError('UNKNOWN_RECEIPT_NAMESPACE')
        start, end = f'<!-- {namespace}:BEGIN -->', f'<!-- {namespace}:END -->'
        prefix = root.name + '/'
    def link(target):
        return prefix + str(target.relative_to(root))
    existing = path.read_text() if path.exists() else '# Engineering journal\n'
    rows = [f'## {root.name} execution receipts' if prefix else '## Execution receipt index', '',
            'STARTED without a terminal receipt means interrupted or still running; it is not success.', '',
            '| Action | Operation | Status | Evidence |', '|---|---|---|---|']
    sources = sorted((root / 'evidence' / 'actions').glob('*/started.json'),
                     key=lambda p: json.loads(p.read_text()).get('started_utc_ns', 0))
    details = []
    for source in sources:
        data = json.loads(source.read_text())
        terminal = source.with_name('terminal.json')
        receipt = json.loads(terminal.read_text()) if terminal.exists() else data
        status = receipt['status'] if terminal.exists() else 'STARTED / NO TERMINAL RECEIPT'
        target = terminal if terminal.exists() else source
        operation = data.get('operation', data.get('action', 'legacy-action'))
        action_id = data.get('action_id', 'unknown')
        rows.append(f"| {action_id} | {operation} | {status} | [receipt]({link(target)}) |")
        sealed = bool(receipt.get('sealed_receipt')) or receipt.get('sensitivity') == 'SEALED_RESERVE' or operation == 'reserve'
        def timestamp(key):
            value = receipt.get(key)
            if isinstance(value, (int, float)):
                return datetime.fromtimestamp(value / 1e9, timezone.utc).isoformat()
            return value if isinstance(value, str) else 'not recorded'
        argv = data.get('argv', [data.get('command', '(legacy command unavailable)')])
        details += ['', f"<details><summary>{operation} · {status} · {action_id}</summary>", '',
                    f"**Why:** {data.get('why') or 'No narrative reason recorded.'}", '',
                    '**Command:**', '', '~~~sh', shlex.join(argv), '~~~', '',
                    f"**Working directory:** {data.get('cwd', 'not recorded')}", '',
                    '**Timing:** reserve details sealed.' if sealed else f"**UTC start:** {timestamp('started_utc_ns')} · **UTC completion:** {timestamp('completed_utc_ns')}", '',
                    f"**Actual status:** {status}; **exit code:** {receipt.get('exit_code', 'not recorded')}", '']
        result = receipt.get('result', receipt.get('outcome', {}))
        if not isinstance(result, dict):
            result = {'legacy_outcome': result}
        compact = {k: v for k, v in result.items() if isinstance(v, (str, bool, int, float, type(None)))}
        details += ['**Outcome:**', '', '```json', json.dumps(compact, indent=2, sort_keys=True), '```', '']
        if receipt.get('error') and not sealed:
            details += ['**Recorded failure:** ' + json.dumps(receipt['error'], ensure_ascii=False), '']
        for item in receipt.get('outputs', []):
            if isinstance(item, dict) and 'path' in item and 'sha256' in item:
                details.append(f"- [Artifact: {item['path']}]({prefix}{item['path']}) · SHA-256 `{item['sha256']}`")
            else:
                details.append('- Legacy output record: ' + json.dumps(item, ensure_ascii=False))
        details += ['', f"[Machine receipt]({link(target)})", '', '</details>']
    section = start + '\n' + '\n'.join(rows + details) + '\n' + end
    if start in existing:
        if end not in existing or existing.count(start) != 1 or existing.count(end) != 1:
            raise ValueError('JOURNAL_MARKERS_INVALID')
        before, after = existing.split(start, 1)[0], existing.split(end, 1)[1]
        updated = before + section + after
    else:
        updated = existing.rstrip() + '\n\n' + section + '\n'
    temporary = path.with_name('.journal-' + uuid.uuid4().hex + '.tmp')
    temporary.write_text(updated)
    os.replace(temporary, path)
    if prefix:
        return atomic_create_json(root / 'evidence/receipts/canonical-journal-pointer.json', {
            'canonical_journal': documentation['canonical_journal'],
            'receipt_namespace': documentation['receipt_namespace'],
            'scope': 'One human-facing engineering journal; this file is a machine-readable pointer.'})
    return path
