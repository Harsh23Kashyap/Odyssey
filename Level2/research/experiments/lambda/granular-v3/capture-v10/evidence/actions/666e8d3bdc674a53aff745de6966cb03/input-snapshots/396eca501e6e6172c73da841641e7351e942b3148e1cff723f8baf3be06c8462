"""Exercise actual Lambda runtime response serialization against loopback only."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
import uuid


SUCCESS_REQUEST_ID = 'local-runtime-response-success-0001'
ERROR_REQUEST_ID = 'local-runtime-response-error-0002'
SUCCESS_BYTES = 64 * 1024
ERROR_BYTES = 256 * 1024


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def identity(path):
    digest = hashlib.sha256()
    with path.open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(block)
    return {'bytes': path.stat().st_size, 'sha256': digest.hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--source-root', type=Path,
                        default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()

    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    source_root = args.source_root.resolve(strict=True)
    binary_source = args.binary.resolve(strict=True)

    inputs = output / 'input'
    inputs.mkdir()
    binary = inputs / 'runtime-response-probe'
    shutil.copyfile(binary_source, binary)
    binary.chmod(0o755)

    source_files = [
        'Cargo.toml',
        'Cargo.lock',
        'src/bin/runtime_response_probe.rs',
        'vendor/lambda_runtime-0.14.4/Cargo.toml',
        'vendor/lambda_runtime-0.14.4/src/requests.rs',
        'vendor/lambda_runtime-0.14.4/src/layers/panic.rs',
        'crates/telemetry-fixed-heap/src/lib.rs',
        'python/runtime_response_fixture.py',
    ]
    sources = output / 'sources'
    source_manifest = {}
    for relative in source_files:
        original = source_root / relative
        original.resolve(strict=True).relative_to(source_root)
        copy = sources / relative
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(original, copy)
        source_manifest[relative] = identity(copy)
    (output / 'source-manifest.json').write_text(
        json.dumps({'files': source_manifest}, indent=2) + '\n')
    binary_identity = identity(binary)

    state = {'polls': 0, 'requests': []}

    class RuntimeApiHandler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def log_message(self, _format, *_args):
            return

        def send_bytes(self, status, body, content_type='application/json'):
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Connection', 'close')
            self.end_headers()
            self.wfile.write(body)
            self.close_connection = True

        def do_GET(self):
            state['requests'].append({'method': 'GET', 'path': self.path})
            if self.path != '/2018-06-01/runtime/invocation/next':
                self.send_bytes(404, b'{"error":"unknown fixture route"}')
                return
            state['polls'] += 1
            if state['polls'] == 1:
                request_id, mode = SUCCESS_REQUEST_ID, 'success'
            elif state['polls'] == 2:
                request_id, mode = ERROR_REQUEST_ID, 'error'
            else:
                # A 500 response omitting the request-ID header triggers a
                # panic in lambda_runtime's release path before it can return
                # an error. Instead advertise one byte, send none, and close:
                # Hyper reports a finite body-read error before Context::new.
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Lambda-Runtime-Aws-Request-Id', 'fixture-stop-sentinel')
                self.send_header('Lambda-Runtime-Deadline-Ms',
                                 str(int(time.time() * 1000) + 60_000))
                self.send_header('Content-Length', '1')
                self.send_header('Connection', 'close')
                self.end_headers()
                self.close_connection = True
                return
            body = json.dumps({'mode': mode}, separators=(',', ':')).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Lambda-Runtime-Aws-Request-Id', request_id)
            self.send_header('Lambda-Runtime-Deadline-Ms', str(int(time.time() * 1000) + 60_000))
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Connection', 'close')
            self.end_headers()
            self.wfile.write(body)
            self.close_connection = True

        def do_POST(self):
            content_length = int(self.headers.get('Content-Length', '0'))
            body = self.rfile.read(content_length)
            state['requests'].append({
                'method': 'POST', 'path': self.path, 'bytes': len(body),
                'sha256': hashlib.sha256(body).hexdigest(),
                'error_type': self.headers.get('Lambda-Runtime-Function-Error-Type'),
            })
            self.send_bytes(202, b'')
            try:
                decoded = json.loads(body)
                if self.path.endswith('/response') and self.path.endswith(
                        f'/invocation/{SUCCESS_REQUEST_ID}/response'):
                    state['success_body'] = decoded
                elif self.path.endswith(f'/invocation/{ERROR_REQUEST_ID}/error'):
                    state['error_body'] = decoded
            except Exception as error:  # retain parse failure as fixture evidence
                state['body_parse_error'] = repr(error)

    server = HTTPServer(('127.0.0.1', 0), RuntimeApiHandler)
    server_thread = threading.Thread(target=server.serve_forever, name='loopback-runtime-api')
    server_thread.start()
    endpoint = f'127.0.0.1:{server.server_port}'
    command = [str(binary), endpoint]
    started = utc_now()
    try:
        completed = subprocess.run(
            command,
            cwd=output,
            env={
                'PATH': os.environ.get('PATH', '/usr/bin:/bin'),
                'AWS_LAMBDA_FUNCTION_NAME': 'runtime-response-scope-probe',
            },
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=35,
            check=False,
        )
        ended = utc_now()
        stdout = completed.stdout.decode('utf-8', errors='replace')
        stderr = completed.stderr.decode('utf-8', errors='replace')
        (output / 'stdout.log').write_text(stdout)
        (output / 'stderr.log').write_text(stderr)
        (output / 'command.json').write_text(json.dumps({
            'argv': command,
            'endpoint': endpoint,
            'started_at_utc': started,
            'ended_at_utc': ended,
            'timeout_seconds': 35,
            'exit_code': completed.returncode,
            'stdout': stdout,
            'stderr': stderr,
            'binary': binary_identity,
            'network_scope': '127.0.0.1 only; fake Lambda Runtime API; no credentials or AWS service client',
            'stop_mechanism': 'third poll advertises Content-Length 1 and closes without a body; runtime exits on body collection error before request-context parsing',
        }, indent=2) + '\n')

        result_line = next((line[len('RUNTIME_RESPONSE_PROBE '):]
                            for line in stdout.splitlines()
                            if line.startswith('RUNTIME_RESPONSE_PROBE ')), None)
        result = json.loads(result_line) if result_line else None
        success = state.get('success_body')
        error = state.get('error_body')
        errors = []
        if completed.returncode != 0:
            errors.append(f'probe exited {completed.returncode}')
        if result is None:
            errors.append('probe result line missing')
        if state['polls'] != 3:
            errors.append(f'expected 3 runtime polls, observed {state["polls"]}')
        if success != {'kind': 'success', 'payload': 'S' * SUCCESS_BYTES}:
            errors.append('success response JSON did not match exact expected content')
        if not isinstance(error, dict) or set(error) != {'errorType', 'errorMessage'}:
            errors.append('error response JSON fields were invalid')
        elif error.get('errorMessage') != 'E' * ERROR_BYTES:
            errors.append('error response message did not match exact expected content')
        if result is not None:
            if result.get('success_calls') != 1 or result.get('error_calls') != 1:
                errors.append('probe did not invoke exactly one success and one error handler')
            if result.get('error_format_calls', 0) < 1:
                errors.append('error diagnostic formatter witness was not invoked')
            if result.get('error_format_allocator_owns_witness') is not True:
                errors.append('error diagnostic formatting allocation was not owned by the fixed heap')
            if result['heap'].get('capacity_bytes') != 16 * 1024 * 1024:
                errors.append('worker fixed heap capacity was not 16 MiB')
            if result['heap'].get('denied_allocations') != 0:
                errors.append('fixed heap denied an allocation')
            entry_delta = (result['success_serialize_entry_requested_live_bytes']
                           - result['success_handler_requested_live_bytes'])
            body_delta = (result['success_serialize_end_requested_live_bytes']
                          - result['success_serialize_entry_requested_live_bytes'])
            if not 128 <= entry_delta <= 512:
                errors.append(f'success initial response Vec was not charged as expected ({entry_delta})')
            if body_delta < SUCCESS_BYTES:
                errors.append(f'success body growth was not charged to the fixed heap ({body_delta})')
            error_peak_delta = (result['heap']['charged_peak_bytes']
                                - result['error_handler_charged_peak_bytes'])
            if error_peak_delta < 200 * 1024:
                errors.append(f'error body allocation was not evidenced in heap peak ({error_peak_delta})')

        receipt = {
            'schema_version': 1,
            'status': 'SUCCEEDED' if not errors else 'FAILED',
            'started_at_utc': started,
            'ended_at_utc': ended,
            'binary': binary_identity,
            'source_files': source_manifest,
            'runtime_requests': state['requests'],
            'poll_count': state['polls'],
            'success_response': success,
            'error_response': error,
            'probe': result,
            'errors': errors,
            'scope': 'Serialization ownership fixture for the actual vendored Lambda runtime on loopback. It does not qualify total worker/helper memory or AWS behavior.',
        }
        (output / 'receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')
        print(receipt['status'], output / 'receipt.json')
        return 0 if not errors else 1
    except subprocess.TimeoutExpired as error:
        ended = utc_now()
        stdout = error.stdout or b''
        stderr = error.stderr or b''
        (output / 'stdout.log').write_bytes(stdout)
        (output / 'stderr.log').write_bytes(stderr)
        (output / 'command.json').write_text(json.dumps({
            'argv': command,
            'endpoint': endpoint,
            'started_at_utc': started,
            'ended_at_utc': ended,
            'timeout_seconds': 35,
            'status': 'TIMEOUT',
            'stdout': stdout.decode('utf-8', errors='replace'),
            'stderr': stderr.decode('utf-8', errors='replace'),
            'binary': binary_identity,
            'network_scope': '127.0.0.1 only; fake Lambda Runtime API; no credentials or AWS service client',
            'stop_mechanism': 'third poll advertises Content-Length 1 and closes without a body; runtime exits on body collection error before request-context parsing',
        }, indent=2) + '\n')
        (output / 'receipt.json').write_text(json.dumps({
            'schema_version': 1, 'status': 'FAILED', 'timeout_seconds': 35,
            'started_at_utc': started, 'failed_at_utc': ended,
            'error': repr(error), 'runtime_requests': state['requests'],
        }, indent=2) + '\n')
        print('FAILED', output / 'receipt.json')
        return 1
    finally:
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=5)


if __name__ == '__main__':
    raise SystemExit(main())
