from pathlib import Path
import json,sys,copy,tempfile,importlib.util
from unittest.mock import patch
R=Path.cwd();H=R/'evidence/qualification/auxiliary-two-manifest-promotion-candidate-v2'
sys.path.insert(0,str(R/'python'));import worker_roles
s=importlib.util.spec_from_file_location('fixture',H/'test_readback_v2.py');f=importlib.util.module_from_spec(s);s.loader.exec_module(f);m=f.m
manifest=json.loads((R/'evidence/qualification/auxiliary-archived-role-pair-v1/output-role.candidate.json').read_bytes());index=json.loads((R/manifest['index_path']).read_bytes());real={'manifest':manifest,'functions':{v['memory_mb']:v for v in index['functions']}}
results=[]
for attack in (None,'foreign_arn','stale_request','missing_started','changed_producer','changed_context'):
 with tempfile.TemporaryDirectory()as t:
  root=Path(t).resolve();proof,out,context,local=f.Readbacks().run_producer(root);terminal_path=root/proof['action_terminal_ref']['path'];terminal=json.loads(terminal_path.read_bytes())
  for row in proof['rows']:
   n=row['memory_mb'];dep=real['functions'][n];request={'operation':'GetFunctionConfiguration','account':manifest['account'],'region':manifest['region'],'FunctionName':dep['function_name'],'Qualifier':dep['version']};row['request']=request
   for kind in ('request_started_ref','response_ref'):
    old=row[kind];p=root/old['path']
    if kind=='request_started_ref':v=json.loads(p.read_bytes());v['request']=request
    else:
     v=copy.deepcopy(dep['configuration']);v['Layers']=[{'Arn':x if isinstance(x,str)else x['Arn']}for x in v['Layers']];v['FunctionArn']=f"arn:aws:lambda:{manifest['region']}:{manifest['account']}:function:{dep['function_name']}:{dep['version']}";v['ResponseMetadata']={'HTTPStatusCode':200,'RequestId':'synthetic-probe'}
    if attack=='foreign_arn'and kind=='response_ref':v['FunctionArn']='arn:aws:lambda:eu-north-1:000000000000:function:FOREIGN:999'
    if attack=='stale_request'and kind=='request_started_ref':v['started_utc_ns']=1
    p.write_bytes(m.encoded(v));new=m.ref(root,old['path']);row[kind]=new;terminal['outputs']=[new if x==old else x for x in terminal['outputs']]
  qold=proof['qualification_ref'];qp=root/qold['path'];q=json.loads(qp.read_bytes());q['parent_identity']=manifest['main_identity'];qp.write_bytes(m.encoded(q));proof['qualification_ref']=m.ref(root,qold['path']);terminal['outputs']=[proof['qualification_ref']if x==qold else x for x in terminal['outputs']]
  terminal_path.write_bytes(m.encoded(terminal));proof['action_terminal_ref']=m.ref(root,str(terminal_path.relative_to(root)))
  if attack=='missing_started':(terminal_path.parent/'started.json').unlink()
  if attack=='changed_producer':(local/'readback.py').write_bytes(b'changed')
  if attack=='changed_context':(root/'config.json').write_bytes(b'changed');context=[m.ref(root,x['path'])for x in context]
  try:
   with patch.object(m,'HERE',local),patch.object(m,'readback_context',return_value=context):m.verify_readbacks(root,proof,real,worker_roles.verify_output_runtime_configuration)
   accepted=True;error=None
  except (ValueError,FileNotFoundError)as e:accepted=False;error=str(e)
  assert accepted==(attack is None),(attack,error)
  results.append({'attack':attack,'accepted':accepted,'error':error})
print(json.dumps({'real_native_configuration_verifier':True,'strict_root_loaders_called':False,'SDK':'fake temporary fixture only','results':results},indent=2))
