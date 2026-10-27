import importlib.util,json,sys,tempfile,unittest,copy
from unittest.mock import patch
from pathlib import Path
S=importlib.util.spec_from_file_location("attr_driver",Path(__file__).with_name("run_bounded_readiness.py")); d=importlib.util.module_from_spec(S); S.loader.exec_module(d)
class AttributionTests(unittest.TestCase):
 def fixture(self, root, operation="readiness"):
  target="python/campaign.py"; args=[operation,"--limit","2"]; log="evidence/dns/test.jsonl"
  for rel in (target,d.DNS_ADAPTER):
   p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text("fixture")
  docs=[]
  for aid,op,argv in [("a"*32,operation,[sys.executable,str(root/target),*args]),("b"*32,"run-local-entrypoint-with-bounded-dns-retries",[str(root/d.DNS_ADAPTER),"--root",str(root),"--log",str(root/log),"--",str(root/target),*args])]:
   started={"action_id":aid,"operation":op,"argv":argv,"cwd":str(root),"status":"STARTED","started_utc_ns":10,"inputs":[{"path":str(root/target),"sha256":d.sha256(root/target)},{"path":str(root/d.DNS_ADAPTER),"sha256":d.sha256(root/d.DNS_ADAPTER)}]}
   result={"completed":28} if aid.startswith("a") else {"target_path":target,"target_sha256":d.sha256(root/target),"dns_event_log_path":log}
   terminal={**started,"status":"SUCCEEDED","completed_utc_ns":20,"result":result}
   folder=root/"evidence/actions"/aid;folder.mkdir(parents=True);(folder/"started.json").write_text(json.dumps(started));(folder/"terminal.json").write_text(json.dumps(terminal));docs.append(terminal)
  return target,args,log,docs
 def invoke(self,root,f,docs=None,before=None,after=None):
  target,args,log,original=f
  return d.attribute_command_actions(root,("\n".join(json.dumps(x) for x in (docs or original))).encode(),target,args,log,before or set(),after or {"a"*32,"b"*32,"c"*32})
 def test_concurrent_failure_or_missing_terminal_is_not_child(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();f=self.fixture(root); rows,concurrent=self.invoke(root,f)
   self.assertEqual({x["action_id"] for x in rows},{"a"*32,"b"*32});self.assertEqual(concurrent,["c"*32])
 def test_forged_result_and_duplicate_ids_and_replay(self):
  for change in ("result","duplicate","replay","operation","argv","missing"):
   with self.subTest(change=change),tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp).resolve();f=self.fixture(root);docs=copy.deepcopy(f[3]);before=set()
    if change=="result":docs[0]["result"]={"completed":99}
    if change=="duplicate":docs.append(docs[0])
    if change=="replay":before={"a"*32}
    if change in ("operation","argv"):
     path=root/"evidence/actions"/("a"*32)/"started.json";obj=json.loads(path.read_text());obj[change]="wrong";path.write_text(json.dumps(obj))
    if change=="missing":(root/"evidence/actions"/("a"*32)/"terminal.json").unlink()
    with self.assertRaises(Exception):self.invoke(root,f,docs,before)
 def test_duplicate_json_keys_and_trailing_text_fail(self):
  for raw in (b'{"a":1,"a":2}',b'{} trailing'):
   with self.assertRaises(Exception):d._strict_stdout_documents(raw)
 def test_wrapper_mismatch_hash_and_time_fail_closed(self):
  for change in ("wrapper","hash","interval","exit"):
   with self.subTest(change=change),tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp).resolve();f=self.fixture(root);docs=copy.deepcopy(f[3])
    if change=="wrapper":docs[1]["extra"]="forged"
    if change=="hash":(root/f[0]).write_text("changed")
    if change=="exit":
     p=root/"evidence/actions"/("b"*32)/"terminal.json";obj=json.loads(p.read_text());obj["exit_code"]=1;p.write_text(json.dumps(obj));docs[1]=obj
    with self.assertRaises(Exception):
     if change=="interval":d.attribute_command_actions(root,json.dumps(docs[0]).encode()+b"\n"+json.dumps(docs[1]).encode(),*f[:3],set(),{"a"*32,"b"*32},command_started_ns=11,command_completed_ns=30)
     else:self.invoke(root,f,docs)
 def test_render_journal_exact_no_child_exception(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();f=self.fixture(root,"render-journal")
   rows,_=self.invoke(root,f,[f[3][1]])
   self.assertEqual(len(rows),1)
   with self.assertRaises(Exception):self.invoke(root,f)
 def test_actual_historical_success_ignores_unrelated_failed_action(self):
  root=next(p for p in Path(__file__).resolve().parents if (p/"python/controller.py").is_file())
  folder=root/"evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v5/runs/ea09523e-4515-4d83-8f09-76bb4e90c684/batch-01/commands/readiness-cli"
  terminal=json.loads((folder/"terminal.json").read_text())
  self.assertEqual(terminal["exit_code"],0)
  # Exact archived stdout is the source of attribution, never the broad directory delta.
  raw=(folder/"stdout.bin").read_bytes()
  docs=d._strict_stdout_documents(raw);wrapper=next(x for x in docs if x.get("operation")=="run-local-entrypoint-with-bounded-dns-retries")
  args=wrapper["argv"];target=args[args.index("--")+1];target_rel=str(Path(target).relative_to(root));targetargs=args[args.index("--")+2:];log=str(Path(args[args.index("--log")+1]).relative_to(root))
  ids={x["action_id"] for x in terminal["actions"]}
  with patch.object(d.sys,"executable",json.loads((root/"evidence/actions/e298342dfa54451abd94fcb9be0fb6a9/started.json").read_text())["argv"][0]):
   rows,concurrent=d.attribute_command_actions(root,raw,target_rel,targetargs,log,set(),ids)
  self.assertEqual({x["action_id"] for x in rows},{"e298342dfa54451abd94fcb9be0fb6a9","9aaaa0030d4a4b5bbce931211de3a535"});self.assertIn("82879933c2af422781f552d4b7765fb7",concurrent)
if __name__=="__main__":unittest.main()
