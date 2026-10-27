"""Only saved-response verification receives additional transport retries."""
import contextlib
import hashlib
import json
import pathlib
import time
from retry_verifier import Journal, explicit_backend, need, wrap

BLOCKS = ('auxiliary', 'discovery', 'confirmation')

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def protected(key, allow_confirmation=False):
    return any('reserve' in part.lower() or ('confirmation' in part.lower() and not allow_confirmation)
               for part in pathlib.PurePosixPath(key).parts)

def regular(root, relative, allow_confirmation=False):
    path = pathlib.Path(relative)
    need(not path.is_absolute() and '..' not in path.parts and not protected(str(path),allow_confirmation), 'TRANSPORT_PATH_SCOPE')
    current = root
    for part in path.parts:
        current = current / part
        need(not current.is_symlink(), 'TRANSPORT_PATH_SYMLINK')
    need(current.is_file(), 'TRANSPORT_FILE_MISSING:' + str(relative))
    return current

def documents(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()] if path.exists() else []

def selection(args, root):
    # Parse only the unchanged, finite supervised CLI shapes. No generic argv scan.
    need(len(args) >= 3 and args[:2] == ['--root', str(root)], 'TRANSPORT_CLI_ROOT')
    command = args[2]
    if command in BLOCKS:
        need(len(args) == 5 and args[3] == '--limit' and args[4].isdigit()
             and 1 <= int(args[4]) <= 8, 'TRANSPORT_CLI_LIMIT')
        return command, int(args[4])
    need(command == 'reconcile' and len(args) == 9 and args[3] == '--block'
         and args[4] in BLOCKS and args[5] == '--attempt-id' and args[7] == '--proof', 'TRANSPORT_CLI_SCOPE')
    regular(root, args[8])
    return args[4], args[6]

class PostResponseVerifier:
    def __init__(self, root, block, selection_value, original, journal, backend_factory=explicit_backend):
        self.root = pathlib.Path(root)
        self.block = block
        self.selection = selection_value
        self.original = original
        self.journal = journal
        self.config_path = regular(self.root, 'config/campaign.json')
        self.config_sha = digest(self.config_path)
        self.config = json.loads(self.config_path.read_bytes())
        self.ledger = self.root / 'evidence/raw' / (block + '.jsonl')
        need(not self.ledger.is_symlink(), 'TRANSPORT_LEDGER_SYMLINK')
        self.initial_bytes = self.ledger.read_bytes() if self.ledger.exists() else b''
        self.initial_ids = {r['attempt_id'] for r in documents(self.ledger) if r.get('record_type') == 'DISPATCH'}
        self.expected_proof = None
        self.contexts = {}
        self.backend = None
        self.backend_factory = backend_factory

    def context(self, key):
        need(digest(self.config_path) == self.config_sha, 'TRANSPORT_CONFIG_CHANGED')
        if self.ledger.exists():
            regular(self.root, str(self.ledger.relative_to(self.root)),self.block=='confirmation')
        current = self.ledger.read_bytes() if self.ledger.exists() else b''
        need(current.startswith(self.initial_bytes), 'TRANSPORT_LEDGER_PREFIX_CHANGED')
        rows = [json.loads(line) for line in current.splitlines()]
        dispatches = [r for r in rows if r.get('record_type') == 'DISPATCH']
        if isinstance(self.selection, int):
            dispatches = [r for r in dispatches if r['attempt_id'] not in self.initial_ids]
            need(len(dispatches) <= self.selection, 'TRANSPORT_DISPATCH_LIMIT')
        else:
            dispatches = [r for r in dispatches if r.get('attempt_id') == self.selection]
        matches = []
        for d in dispatches:
            need(d.get('block') == self.block, 'TRANSPORT_DISPATCH_BLOCK')
            aid, cell = d['attempt_id'], d['cell_id']
            need(all(isinstance(v, str) and '/' not in v and v not in ('.', '..') for v in (aid, cell)), 'TRANSPORT_ENTITY_ID')
            base = pathlib.Path('evidence/attempts') / self.block / cell / aid
            need(d.get('request_path') == str(base / 'request.json'), 'TRANSPORT_DISPATCH_PATH')
            reqpath = regular(self.root, d['request_path'],self.block=='confirmation')
            need(digest(reqpath) == d.get('request_sha256'), 'TRANSPORT_REQUEST_HASH')
            request = json.loads(reqpath.read_bytes())
            for field, value in (('block', self.block), ('attempt_id', aid), ('cell_id', cell), ('campaign_id', self.config['campaign_id'])):
                need(request.get(field) == value, 'TRANSPORT_REQUEST_IDENTITY:' + field)
            prefix = self.config['aws']['artifact_prefix'].rstrip('/') + '/' + self.block + '/' + cell + '/' + aid
            need(request.get('artifact_prefix') == prefix and request.get('artifact_bucket') == self.config['aws']['bucket'], 'TRANSPORT_REQUEST_ARTIFACT_SCOPE')
            if key.startswith(prefix + '/'):
                matches.append((d, request, base))
        need(len(matches) == 1, 'TRANSPORT_REFERENCE_NO_UNIQUE_DISPATCH')
        dispatch, request, base = matches[0]
        response = regular(self.root, str(base / 'invoke-response.bin'),self.block=='confirmation')
        metadata = regular(self.root, str(base / 'invoke-metadata.json'),self.block=='confirmation')
        payload = json.loads(response.read_bytes())
        meta = json.loads(metadata.read_bytes())
        need(meta.get('StatusCode') == 200, 'TRANSPORT_SAVED_RESPONSE_STATUS')
        # Expected query failures are still valid saved responses. Do not require success flags.
        for field in ('attempt_id', 'block', 'cell_id', 'campaign_id'):
            need(payload.get(field) == request[field], 'TRANSPORT_RESPONSE_IDENTITY:' + field)
        identity = {'attempt_id': request['attempt_id'], 'block': self.block,
                    'request_sha256': digest(self.root / dispatch['request_path']),
                    'response_sha256': digest(response), 'metadata_sha256': digest(metadata),
                    'dispatch_sha256': hashlib.sha256(json.dumps(dispatch, sort_keys=True, separators=(',', ':')).encode()).hexdigest()}
        if self.expected_proof is not None:
            need(self.expected_proof == {'attempt_id': request['attempt_id'], 'kind': 'FINAL_INVOKE_RESPONSE',
                 'metadata_sha256': identity['metadata_sha256'], 'response_sha256': identity['response_sha256']}, 'TRANSPORT_RECONCILE_PROOF')
        previous = self.contexts.setdefault(request['attempt_id'], identity)
        need(identity == previous, 'TRANSPORT_SAVED_IDENTITY_CHANGED')
        return request, identity

    def __call__(self, caller, reference, destination=None):
        need(isinstance(reference, dict) and isinstance(reference.get('key'), str), 'TRANSPORT_REFERENCE_SHAPE')
        if destination is not None:
            need(not protected(str(destination),self.block=='confirmation'), 'TRANSPORT_PROTECTED_DESTINATION')
        key = reference['key']
        need(not protected(key,self.block=='confirmation'), 'TRANSPORT_PROTECTED_KEY')
        need(reference.get('bucket') == self.config['aws']['bucket'], 'TRANSPORT_BUCKET_SCOPE')
        cache_prefix = self.config['aws']['artifact_prefix'].rstrip('/') + '/local-cache/objects/'
        if key.startswith(cache_prefix):
            self.journal({'event': 'ORIGINAL_SINGLE_VERIFY_CACHE', 'key_sha256': hashlib.sha256(key.encode()).hexdigest()})
            return self.original(caller, reference, destination)
        request, identity = self.context(key)
        if self.backend is None:
            self.backend = self.backend_factory(self.config)
        started = time.monotonic_ns()
        self.journal({'event': 'POSTRESPONSE_VERIFY_CONTEXT', **identity,
                      'connect_timeout_seconds': 10, 'read_timeout_seconds': 30,
                      'sdk_total_attempts': 1, 'max_full_verifications': 3,
                      'hard_wall_deadline': False})
        def log(event):
            self.journal({**identity, **event, 'elapsed_ns': time.monotonic_ns() - started})
        try:
            # Same whole-object verifier and retry bounds; confirmation adds only an explicit scoped-key permit.
            def guarded_original(backend, ref, dest=None):
                _, now = self.context(ref["key"])
                need(now == identity, "TRANSPORT_RETRY_IDENTITY_CHANGED")
                return self.original(backend, ref, dest)
            return wrap(guarded_original, self.backend, request['artifact_bucket'], request['artifact_prefix'], log, allow_confirmation=self.block=='confirmation')(caller, reference, destination)
        finally:
            self.journal({'event': 'POSTRESPONSE_VERIFY_FINISHED', **identity,
                          'elapsed_ns': time.monotonic_ns() - started, 'hard_wall_deadline': False})

@contextlib.contextmanager
def installed(root, args, log_path):
    import remote_archive
    import controller
    import campaign
    import archive_auditor_session
    from session_s3_proxy import SessionS3Proxy
    from lambda_metadata import installed_metadata_clients
    from phase_contract import no_reserve_budget,guard_phase_access,freeze_identity
    block, selected = selection(args, root)
    original = remote_archive.verify_remote_reference
    journal = Journal(log_path)
    normalized_config = campaign.configuration(root)
    guard_phase_access(root,block,normalized_config)
    freeze_identity(root,block,campaign)
    verifier = PostResponseVerifier(root, block, selected, original, journal)
    if args[2] == 'reconcile':
        verifier.expected_proof = json.loads(regular(root, args[8]).read_bytes())
        rows = documents(verifier.ledger)
        need(sum(r.get('record_type') == 'DISPATCH' and r.get('attempt_id') == selected for r in rows) == 1
             and not any(r.get('record_type') in ('OUTCOME', 'RESOLUTION') and r.get('attempt_id') == selected for r in rows), 'TRANSPORT_RECONCILE_NOT_PENDING')
    original_budget = controller.shared_budget_summary
    private_budget = no_reserve_budget(root,controller,block)
    controller.shared_budget_summary = private_budget
    original_factory = controller.create_archive_auditor_client
    auditors = []
    def factory(factory_root, config, session, factory_block):
        need(pathlib.Path(factory_root).resolve() == pathlib.Path(root).resolve()
             and factory_block == block and config == normalized_config, 'SESSION_TRANSPORT_FACTORY_SCOPE')
        auditor = original_factory(factory_root, config, session, factory_block)
        if auditor is not None:
            proxy = SessionS3Proxy(auditor, journal, archive_auditor_session.canonical_bytes,
                                   archive_auditor_session.MAX_JOB_BYTES)
            auditors.append((auditor, auditor.s3))
            auditor.s3 = proxy
        return auditor
    remote_archive.verify_remote_reference = verifier
    controller.create_archive_auditor_client = factory
    try:
        with installed_metadata_clients(controller, normalized_config, journal):
            yield
    finally:
        remote_archive.verify_remote_reference = original
        controller.create_archive_auditor_client = original_factory
        controller.shared_budget_summary = original_budget
        for auditor, client in auditors:
            auditor.s3 = client
