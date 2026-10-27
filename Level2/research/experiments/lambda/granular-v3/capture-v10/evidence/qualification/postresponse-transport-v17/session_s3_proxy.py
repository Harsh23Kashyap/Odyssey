"""Transport-only retry proxy for the current newly charged auditor session."""
import copy
import hashlib
import io
import json
import re
import time
import uuid
from retry_verifier import TRANSPORT, need

DELAYS = (0.5, 1.0)

def no_protected(value):
    return not any('reserve' in part.lower() or 'confirmation' in part.lower()
                   for part in str(value).split('/'))

class SessionS3Proxy:
    def __init__(self, auditor, journal, canonical_bytes, max_bytes, sleep=time.sleep):
        self.owner = auditor
        self.backend = auditor.s3
        self.binding = copy.deepcopy(auditor.binding)
        self.journal = journal
        self.canonical_bytes = canonical_bytes
        self.max_bytes = max_bytes
        self.sleep = sleep
        need(not auditor.sealed_mode and no_protected(self.binding['session_prefix']), 'SESSION_TRANSPORT_PROTECTED_BINDING')
        need(type(max_bytes) is int and 1 <= max_bytes <= 4 * 1024 * 1024, 'SESSION_TRANSPORT_NATIVE_CAP')
        self.initial_ids = {row.get('attempt_id') for row in self._rows() if row.get('record_type') == 'DISPATCH'}

    def _rows(self):
        path = self.owner.budget_path
        need(no_protected(path), 'SESSION_TRANSPORT_PROTECTED_BUDGET')
        # This is the already selected nonreserve analysis ledger, never a worker
        # block/reserve ledger. Reject every symlink component before reading.
        for part in [path, *path.parents]:
            need(not part.is_symlink(), 'SESSION_TRANSPORT_BUDGET_SYMLINK')
        return [json.loads(line) for line in path.read_bytes().splitlines()] if path.exists() else []

    def _scope(self, kwargs, operation):
        need(self.owner.binding == self.binding and not self.owner.sealed_mode, 'SESSION_TRANSPORT_BINDING_CHANGED')
        need(kwargs.get('Bucket') == self.binding['bucket'], 'SESSION_TRANSPORT_BUCKET')
        key = kwargs.get('Key')
        need(isinstance(key, str) and no_protected(key) and '..' not in key.split('/'), 'SESSION_TRANSPORT_KEY')
        prefix = self.binding['session_prefix'].rstrip('/') + '/'
        need(key.startswith(prefix), 'SESSION_TRANSPORT_PREFIX')
        suffix = key[len(prefix):].split('/')
        need(len(suffix) in (2, 3), 'SESSION_TRANSPORT_KEY_SHAPE')
        sid = suffix[0]
        try: need(str(uuid.UUID(sid)) == sid, 'SESSION_TRANSPORT_SESSION_UUID')
        except (ValueError, AttributeError): raise RuntimeError('SESSION_TRANSPORT_SESSION_UUID') from None
        tail = '/'.join(suffix[1:])
        allowed_get = tail in ('START.json', 'END.json', 'CLOSE.json') or re.fullmatch(r'(jobs|results)/job-[0-9]{8}\.json', tail)
        allowed_put = tail == 'CLOSE.json' or re.fullmatch(r'jobs/job-[0-9]{8}\.json', tail)
        need(bool(allowed_get if operation == 'GET' else allowed_put), 'SESSION_TRANSPORT_CONTROL_KEY')
        need(sid == self.owner._session_id and sid not in self.initial_ids, 'SESSION_TRANSPORT_NOT_CURRENT_OWNED_SESSION')
        rows = [row for row in self._rows() if row.get('record_type') == 'DISPATCH' and row.get('attempt_id') == sid]
        need(len(rows) == 1, 'SESSION_TRANSPORT_CHARGE_NOT_UNIQUE')
        row = rows[0]
        expected = {'block': 'analysis', 'dispatch_kind': 'ARCHIVE_AUDITOR_SESSION',
                    'campaign_id': self.binding['campaign_id'], 'function_arn': self.binding['function_arn'],
                    'published_function_version': str(self.binding['version']),
                    'package_sha256': self.binding['code_sha256'], 'source_manifest_sha256': self.binding['source_sha256'],
                    'charge': 'CONSUMED_NO_REFUND'}
        need(all(row.get(k) == v for k, v in expected.items()), 'SESSION_TRANSPORT_CHARGE_BINDING')
        return {'session_id': sid, 'key_sha256': hashlib.sha256(key.encode()).hexdigest(),
                'charge_sha256': hashlib.sha256(self.canonical_bytes(row)).hexdigest()}

    def _call(self, operation, kwargs, execute, payload=None):
        frozen = copy.deepcopy(kwargs)
        identity = self._scope(kwargs, operation)
        call = uuid.uuid4().hex
        started = time.monotonic_ns()
        cfg = getattr(getattr(self.backend, 'meta', None), 'config', None)
        socket_controls = {'connect_timeout_seconds': getattr(cfg, 'connect_timeout', None),
                           'read_timeout_seconds': getattr(cfg, 'read_timeout', None),
                           'sdk_retries': getattr(cfg, 'retries', None), 'hard_wall_deadline': False}
        for attempt in range(1, 4):
            need(kwargs == frozen and self._scope(kwargs, operation) == identity, 'SESSION_TRANSPORT_IDENTITY_CHANGED')
            event = {'operation': operation, 'call_id': call, 'attempt': attempt, 'max_attempts': 3,
                     **identity, **socket_controls}
            if payload is not None:
                event.update(payload_sha256=hashlib.sha256(payload).hexdigest(), payload_bytes=len(payload))
            self.journal({'event': 'SESSION_S3_ATTEMPT_STARTED', **event})
            try:
                result = execute(event)
            except BaseException as error:
                retry = isinstance(error, TRANSPORT) and attempt < 3
                self.journal({'event': 'SESSION_S3_ATTEMPT_FAILED', **event,
                              'elapsed_ns': time.monotonic_ns() - started,
                              'exception_type': type(error).__name__, 'retry_allowed': retry})
                if not retry:
                    raise
                self.sleep(DELAYS[attempt-1])
            else:
                self.journal({'event': 'SESSION_S3_ATTEMPT_SUCCEEDED', **event,
                              'elapsed_ns': time.monotonic_ns() - started})
                return result
        raise AssertionError('unreachable')

    def put_object(self, **kwargs):
        need(set(kwargs) == {'Bucket', 'Key', 'Body', 'ContentType', 'IfNoneMatch'}, 'SESSION_TRANSPORT_PUT_ARGUMENTS')
        data = kwargs['Body']
        need(type(data) is bytes and len(data) <= self.max_bytes and kwargs['ContentType'] == 'application/json'
             and kwargs['IfNoneMatch'] == '*', 'SESSION_TRANSPORT_CONDITIONAL_JSON_PUT')
        try: value = json.loads(data)
        except (ValueError, UnicodeDecodeError): raise RuntimeError('SESSION_TRANSPORT_JSON_INVALID') from None
        need(isinstance(value, dict) and self.canonical_bytes(value) == data, 'SESSION_TRANSPORT_NONCANONICAL_JSON')
        return self._call('PUT', kwargs, lambda event: self.backend.put_object(**kwargs), data)

    def get_object(self, **kwargs):
        need(set(kwargs) == {'Bucket', 'Key'}, 'SESSION_TRANSPORT_GET_ARGUMENTS')
        def complete_get(event):
            response = self.backend.get_object(**kwargs)
            body = response.get('Body')
            need(body is not None, 'SESSION_TRANSPORT_BODY_MISSING')
            data = bytearray()
            try:
                length = response.get('ContentLength')
                need(type(length) is int and 0 <= length <= self.max_bytes, 'SESSION_TRANSPORT_LENGTH_CAP')
                status = response.get('ResponseMetadata', {}).get('HTTPStatusCode')
                need(type(status) is int and status == 200 and 'ContentRange' not in response, 'SESSION_TRANSPORT_GET_HTTP_STATUS_OR_RANGE')
                while True:
                    chunk = body.read(min(64 * 1024, self.max_bytes + 1 - len(data)))
                    if not chunk:
                        break
                    data.extend(chunk)
                    need(len(data) <= self.max_bytes, 'SESSION_TRANSPORT_BODY_SIZE_CAP')
                need(len(data) == length, 'SESSION_TRANSPORT_LENGTH_MISMATCH')
            except BaseException as error:
                self.journal({'event': 'SESSION_S3_BODY_FAILED', **event,
                              'partial_bytes': len(data), 'partial_sha256': hashlib.sha256(data).hexdigest(),
                              'exception_type': type(error).__name__})
                raise
            finally:
                body.close()
            result = dict(response)
            result['Body'] = io.BytesIO(data)
            self.journal({'event': 'SESSION_S3_COMPLETE_BODY', **event, 'bytes': len(data),
                          'sha256': hashlib.sha256(data).hexdigest(), 'etag': response.get('ETag'),
                          'version_id': response.get('VersionId'), 'hard_wall_deadline': False})
            return result
        return self._call('GET', kwargs, complete_get)
