"""Execute the extracted full candidate function with isolated dependency seams."""
import ast
import contextlib
import importlib.util
import json
import shutil
import sys
import tempfile
import types
import unittest
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
PYTHON = HERE.parents[2] / 'python'
sys.path.insert(0, str(PYTHON))
from actions import append_jsonl, atomic_create, atomic_create_json, digest
from operations import ControllerTimings, timed_call

SOURCE = (HERE / 'candidate.py').read_text()
TREE = ast.parse(SOURCE)
FUNCTION = next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == 'execute_attempt')
REMOTE = types.ModuleType('remote_archive')
sys.modules['remote_archive'] = REMOTE


class State:
    def __init__(self, trace):
        self.trace=trace
        self.pending = set()
        self.eligible_attempt_ids = set()
        self.dispatches = []
    def consume(self, row):
        self.trace.append('dispatch')
        self.dispatches.append(row)
        self.pending.add(row['attempt_id'])


class Client:
    def __init__(self, trace, fail=False): self.calls=[]; self.fail=fail; self.trace=trace
    def invoke(self, **kwargs):
        self.trace.append('sdk')
        self.calls.append(kwargs)
        if self.fail: raise RuntimeError('sdk failed')
        return {'StatusCode': 200, 'Payload': types.SimpleNamespace(read=lambda: b'ok')}


def fresh_function(cache, free, trace):
    REMOTE.enforce_cache = cache
    tree = ast.Module(body=[FUNCTION], type_ignores=[])
    def build_request(*a): trace.append('request'); return {'trace_enabled': False}
    def budget(*a): trace.append('budget')
    def settle(*a, **k): trace.append('settlement'); return 'settled'
    ns = {'Path': Path, 'uuid': uuid, 'shutil': shutil, 'ControllerTimings': ControllerTimings,
          'timed_call': timed_call, 'build_request': build_request,
          'atomic_create_json': atomic_create_json, 'shared_budget_summary': lambda *a: {},
          'json': json, 'append_jsonl': append_jsonl, 'digest': digest, 'time': __import__('time'),
          'ledger_path': lambda root, block: Path(root)/'evidence'/f'{block}.jsonl',
          'shared_budget_lock': lambda *a: contextlib.nullcontext(),
          'calibration_epoch_requested': lambda *a: False,
          'assert_dispatch_budget': budget, 'atomic_create': atomic_create,
          'settle_response': settle}
    exec(compile(tree, str(HERE/'candidate.py'), 'exec'), ns)
    ns['shutil'].disk_usage = lambda _: types.SimpleNamespace(free=free)
    return ns['execute_attempt']


class FullCandidateTests(unittest.TestCase):
    def invoke(self, cache, free=64*1024**3, client=None):
        td = tempfile.TemporaryDirectory(); root=Path(td.name)
        trace=[]; state=State(trace); client=client or Client(trace)
        fn=fresh_function(cache, free, trace)
        try:
            result=fn(root, {}, 'readiness', {'cell_id':'cell'}, state, client, None,
                      {'function_name':'fn','version':'1','package_sha256':'pkg'})
            error=None
        except BaseException as e:
            result=None; error=e
        attempts=list((root/'evidence/attempts/readiness/cell').glob('*'))
        base=attempts[0] if attempts else None
        timer_dirs=list(base.glob('controller-timings/*')) if base else []
        rows=[json.loads(x) for x in (timer_dirs[0]/'events.jsonl').read_text().splitlines()] if timer_dirs else []
        return td,root,state,client,result,error,base,rows,timer_dirs,trace

    def test_cache_failure(self):
        def cache(*a): raise RuntimeError('cache refused')
        out=self.invoke(cache); td,root,state,client,result,error,base,rows,timers,trace=out
        try:
            self.assertIsInstance(error, RuntimeError); self.assertEqual(state.dispatches,[]); self.assertEqual(client.calls,[])
            self.assertFalse((base/'request.json').exists())
            terminals={r['name']:r['status'] for r in rows if r['event']=='TERMINAL'}
            self.assertEqual(terminals['remote_cache_predispatch'],'FAILED'); self.assertEqual(terminals['controller_operation_total'],'FAILED')
            self.assertTrue((timers[0]/'sealed.json').exists())
        finally: td.cleanup()

    def test_low_free_refuses_before_request_and_dispatch(self):
        out=self.invoke(lambda *a:None,free=0); td,root,state,client,result,error,base,rows,timers,trace=out
        try:
            self.assertRegex(str(error),'LOCAL_ARCHIVE_DISK_GUARD'); self.assertEqual(state.dispatches,[]); self.assertEqual(client.calls,[])
            self.assertFalse((base/'request.json').exists())
            terminals={r['name']:r['status'] for r in rows if r['event']=='TERMINAL'}
            self.assertEqual(terminals['remote_cache_predispatch'],'SUCCEEDED'); self.assertEqual(terminals['controller_operation_total'],'FAILED')
            self.assertTrue((timers[0]/'sealed.json').exists())
        finally: td.cleanup()

    def test_success_preserves_dispatch_sdk_settlement_sequence(self):
        out=self.invoke(lambda *a:None); td,root,state,client,result,error,base,rows,timers,trace=out
        try:
            self.assertIsNone(error); self.assertEqual(result,'settled'); self.assertEqual(len(state.dispatches),1); self.assertEqual(len(client.calls),1)
            self.assertTrue((base/'request.json').exists())
            names=[r['name'] for r in rows if r['event']=='STARTED']
            self.assertLess(names.index('remote_cache_predispatch'),names.index('request_prepare'))
            self.assertLess(names.index('request_prepare'),names.index('request_persist'))
            self.assertLess(names.index('request_persist'),names.index('shared_budget_validation'))
            self.assertLess(names.index('shared_budget_validation'),names.index('dispatch_ledger_fsync'))
            self.assertLess(names.index('dispatch_ledger_fsync'),names.index('sdk_invoke'))
            self.assertLess(names.index('sdk_invoke'),names.index('response_payload_drain'))
            self.assertLess(names.index('response_payload_drain'),names.index('invoke_response_persist'))
            self.assertEqual(trace,['request','budget','dispatch','sdk','settlement'])
        finally: td.cleanup()

    def test_sdk_exception_leaves_durable_pending_dispatch_without_retry(self):
        out=self.invoke(lambda *a:None,client=Client([],fail=True)); td,root,state,client,result,error,base,rows,timers,trace=out
        try:
            self.assertIsInstance(error,RuntimeError); self.assertEqual(len(client.calls),1); self.assertEqual(len(state.dispatches),1)
            ledger=root/'evidence/readiness.jsonl'; self.assertEqual(json.loads(ledger.read_text())['record_type'],'DISPATCH')
            self.assertTrue(state.dispatches[0]['attempt_id'] in state.pending)
            self.assertTrue((base/'controller-error.json').exists())
            self.assertTrue((timers[0]/'sealed.json').exists())
        finally: td.cleanup()


if __name__ == '__main__': unittest.main()
