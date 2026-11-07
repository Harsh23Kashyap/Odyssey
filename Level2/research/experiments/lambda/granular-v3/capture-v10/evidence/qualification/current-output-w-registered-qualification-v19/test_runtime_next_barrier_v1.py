from __future__ import annotations
import ast
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest

HERE=Path(__file__).resolve().parent
CAP=HERE.parents[2]
spec=importlib.util.spec_from_file_location('w_qualification_driver_v11_barrier',HERE/'qualification_driver_v1.py')
driver=importlib.util.module_from_spec(spec);sys.modules[spec.name]=driver;spec.loader.exec_module(driver)

class PollState:
    def __init__(self,count=0):
        self.lock=threading.Lock()
        self.next_count=count
        self.next_calls=count


def injected_wait_function():
    contract=json.loads((HERE/'qualification-inputs-v1.json').read_bytes())
    base=driver.pin(CAP,contract['fixture_runner_base_ref']).read_text()
    helper_path=HERE/'tls_fixture_v1.py'
    helper_ref={'path':helper_path.relative_to(CAP).as_posix(),'bytes':helper_path.stat().st_size,'sha256':driver.digest(helper_path)}
    tls=driver.load(CAP,helper_ref,'w_v11_tls_for_barrier_test')
    source=driver.patch_fixture_runner_next_barrier(tls.patch_fixture_runner(base))
    tree=ast.parse(source)
    definitions=[node for node in tree.body if isinstance(node,ast.FunctionDef)
                 and node.name=='wait_for_invocation_next_barrier']
    if len(definitions)!=1:raise AssertionError('injected barrier function is not unique')
    module=ast.Module(body=definitions,type_ignores=[])
    namespace={'time':time}
    exec(compile(module,'fixture_runner-v7.py','exec'),namespace)
    return namespace['wait_for_invocation_next_barrier'],source


class RuntimeNextBarrierTests(unittest.TestCase):
    def test_delayed_extension_next_poll_prevents_early_release(self):
        runtime=PollState(2);extension=PollState(1)
        def delayed_poll():
            time.sleep(.06)
            with extension.lock:extension.next_calls=2
        thread=threading.Thread(target=delayed_poll);thread.start()
        start=time.monotonic()
        wait,_=injected_wait_function()
        result=wait(runtime,extension,2,.5)
        elapsed=time.monotonic()-start;thread.join(timeout=1)
        self.assertGreaterEqual(elapsed,.04)
        self.assertEqual(result['status'],'BOTH_RUNTIME_AND_EXTENSION_NEXT_POLLED')
        self.assertEqual(result['expected_poll_count'],2)
        self.assertEqual((result['runtime_next_count'],result['extension_next_calls']),(2,2))

    def test_barrier_proceeds_once_both_protocol_polls_exist(self):
        wait,_=injected_wait_function()
        result=wait(PollState(4),PollState(3),3,.05)
        self.assertEqual(result['expected_poll_count'],3)
        self.assertGreaterEqual(result['runtime_next_count'],3)
        self.assertGreaterEqual(result['extension_next_calls'],3)

    def test_missing_extension_poll_fails_at_bounded_deadline(self):
        wait,_=injected_wait_function()
        with self.assertRaisesRegex(RuntimeError,'INVOCATION_NEXT_BARRIER_TIMEOUT:2'):
            wait(PollState(2),PollState(1),2,.03)

    def test_missing_runtime_poll_fails_at_bounded_deadline(self):
        wait,_=injected_wait_function()
        with self.assertRaisesRegex(RuntimeError,'INVOCATION_NEXT_BARRIER_TIMEOUT:2'):
            wait(PollState(1),PollState(2),2,.03)

    def test_pinned_runner_patch_places_barrier_before_queue_and_release(self):
        _,source=injected_wait_function()
        compile(source,'fixture_runner-v7.py','exec')
        loop=source.split('        for case_index,case in enumerate(runtime_cases):',1)[1]
        ordered=('barrier=wait_for_invocation_next_barrier(rt_state,ext_state,case_index+1,args.timeout_seconds)',
                 "ext_state.event_queue.put({'eventType':'INVOKE'",
                 'rt_state.release_events[rid].set()')
        positions=[loop.index(token) for token in ordered]
        self.assertEqual(positions,sorted(positions))
        self.assertEqual(source.count("'negative_case':name"),1)
        self.assertEqual(source.count('"runtime_next_count":runtime_next_count'),1)
        self.assertIn('"extension_next_calls":extension_next_calls',source)

    def test_barrier_receipts_bind_every_case_in_order(self):
        cases=[{'request_id':f'request-{i}'} for i in range(11)]
        rows=[]
        for i,case in enumerate(cases):
            ordinal=i+1
            rows.append({'request_id':case['request_id'],'case_index':i,'release_ordinal':ordinal,
                         'status':'BOTH_RUNTIME_AND_EXTENSION_NEXT_POLLED','expected_poll_count':ordinal,
                         'runtime_next_count':ordinal,'extension_next_calls':ordinal,
                         'observed_monotonic_ns':1000+ordinal})
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'barriers.jsonl'
            path.write_text(''.join(json.dumps(row,sort_keys=True)+'\n' for row in rows))
            self.assertEqual(len(driver.validate_next_barrier_receipts(path,cases)),11)
            rows[1]['extension_next_calls']=1
            path.write_text(''.join(json.dumps(row,sort_keys=True)+'\n' for row in rows))
            with self.assertRaisesRegex(driver.Refused,'INVOCATION_NEXT_BARRIER_NOT_PROVEN'):
                driver.validate_next_barrier_receipts(path,cases)

if __name__=='__main__':
    unittest.main()
