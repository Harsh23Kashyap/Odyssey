import json,tempfile,unittest,importlib.util,hashlib
from pathlib import Path
s=importlib.util.spec_from_file_location('c',Path(__file__).with_name('renewal_contract.py'));c=importlib.util.module_from_spec(s);s.loader.exec_module(c)
class Installation(unittest.TestCase):
 def fixture(self,root):
  def put(name,value):
   p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value));return {'path':name,'bytes':p.stat().st_size,'sha256':c.sha(p)}
  tools={k:put('evidence/qualification/prequalification-controller-repair-installation-tool-v2/'+n,{'synthetic':n}) for k,n in [('installer_ref','install.py'),('builder_ref','build_context.py'),('protocol_ref','protocol.py'),('transaction_core_ref','transaction_core.py')]}
  rows=[]
  for i in range(25):
   r=put('python/fixture'+str(i)+'.py',{'i':i});rows.append({'target':r['path'],'after_candidate_ref':r,'before_expected':None})
  context=dict(tools,purpose='PRE_QUALIFICATION_CONTROLLER_REPAIR',scientific_gate_waiver=False,all_query_attempts_settled=True,source_authority={'fixture_source_ref':put('evidence/qualification/source.json',{})},operations=rows)
  cr=put('evidence/qualification/context.json',context)
  review=dict(tools,context_ref=cr,**context['source_authority'],status='ROOT_APPROVED_EXACT_PRE_QUALIFICATION_CONTROLLER_REPAIR_CONTEXT')
  rr=put('evidence/qualification/root-review.json',review)
  auth=dict(tools,context_ref=cr,**context['source_authority'],actual_install_review_ref=rr)
  tx='evidence/qualification/calibration-source-installations/'+'b'*32
  final={'status':'INSTALLED_SOURCE_BYTES_ONLY_NOT_GATE_ADMISSION','operations':25,'invariants_unchanged':True,'authorization':auth}
  put(tx+'/intent.json',{'authorization':auth,'operations':rows});put(tx+'/terminal.json',final)
  base='evidence/actions/'+'a'*32
  out=put(base+'/command.stdout.log',dict(final,transaction=tx));err=put(base+'/command.stderr.log',{})
  argv=['python',tools['installer_ref']['path'],'--apply','--context',cr['path'],'--context-sha256',cr['sha256'],'--review',rr['path'],'--review-sha256',rr['sha256']]
  put(base+'/command-started.json',{'argv':argv});put(base+'/command-exit.json',{'argv':argv,'exit_code':0,'stdout_sha256':out['sha256'],'stderr_sha256':err['sha256']})
  action=put(base+'/terminal.json',{'schema_version':3,'status':'SUCCEEDED','exit_code':0,'argv':argv})
  return put,action,base,tx
 def test_genuine_format_roundtrip(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);_,r,_,_=self.fixture(root);self.assertEqual(c.verify_installation(root,r)['action_ref'],r)
 def test_noop_dryrun_failed_context_terminal(self):
  for case in ('noop','dryrun','failed','context','transaction','target'):
   with self.subTest(case=case),tempfile.TemporaryDirectory() as t:
    root=Path(t);put,r,base,tx=self.fixture(root)
    if case in ('noop','dryrun','failed'):
     v=json.loads((root/r['path']).read_bytes())
     if case=='noop':v['argv']=['true']
     elif case=='dryrun':v['argv'].remove('--apply')
     else:v['status']='FAILED'
     r=put(r['path'],v)
    elif case=='context':put('evidence/qualification/context.json',{})
    elif case=='transaction':put(tx+'/terminal.json',{'status':'ROLLED_BACK'})
    else:put('python/fixture0.py',{'foreign':True})
    with self.assertRaises(ValueError):c.verify_installation(root,r)
if __name__=='__main__':unittest.main()
