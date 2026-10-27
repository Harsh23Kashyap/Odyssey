import unittest,json,pathlib
from parser_fixture import json_docs,exactly_one,StreamError
ROOT=pathlib.Path(__file__).resolve().parents[3]
ACTUAL=ROOT/'evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v7/runs/5d8a3e9b-82cf-4945-9811-468b4c7e19ec/batch-01/commands/auditor-auto-terminal-preflight/stdout.bin'
class ParserTests(unittest.TestCase):
 def test_original_preflight_bytes(self):
  docs=json_docs(ACTUAL.read_bytes());self.assertEqual(len(docs),2);self.assertEqual(docs[1]['action_id'],'2f302af40385411e8fd1d8182147d896');self.assertIsInstance(exactly_one(docs,'PREFLIGHT_ONLY_NO_NETWORK_NO_LEDGER_WRITES')['plan'],dict)
 def test_apply_shape_singleline_result_pretty_wrapper(self):
  wrapper=json_docs(ACTUAL.read_bytes())[1];result={'status':'AUTO_TERMINAL_SESSIONS_AUDITED','worker_invocations':0,'lambda_invocations':0,'ledger_writes_performed':0};raw=json.dumps(result).encode()+b'\n'+json.dumps(wrapper,indent=2).encode();self.assertEqual(exactly_one(json_docs(raw),result['status']),result)
 def test_duplicate_keys_trailing_truncated_nonobject_invalid_utf8(self):
  for raw in [b'{"a":1,"a":2}',b'{} garbage',b'{"a":',b'[]',b'42',b'{}\xff']:
   with self.subTest(raw=raw),self.assertRaises(StreamError):json_docs(raw)
 def test_missing_and_duplicate_audit_result(self):
  for ds in [[],[{'status':'X'},{'status':'X'}]]:
   with self.assertRaises(StreamError):exactly_one(ds,'X')
if __name__=='__main__':unittest.main()
