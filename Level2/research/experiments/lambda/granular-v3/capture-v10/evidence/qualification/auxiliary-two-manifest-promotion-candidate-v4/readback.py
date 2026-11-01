"""Root-only read-only qualified GetConfig producer; default help/inspect, no invoke."""
import argparse,importlib.util,json,sys,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('exact_pair_promotion',HERE/'promote.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
def produce(root):
 root=Path(root).resolve();sys.path.insert(0,str(root/'python'))
 from actions import run_action,atomic_create_json,campaign_lock
 # Genuine lock owns all qualification and readbacks. No caller boolean authority.
 with campaign_lock(root):
  context=m.readback_context(root);producer=m.ref(root,str(Path(__file__).resolve().relative_to(root)));rows=[];qualification_ref=None
  def callback(directory):
   nonlocal qualification_ref
   output,role,identity,bridge,index_ref=m.load_pair(root)
   qualification={'context_refs':context,'producer_ref':producer,'parent_identity':identity,'w_cells':len(output['catalog']),'t_cells':len(role['cells']),'runtime_index_ref':index_ref,'completed_utc_ns':time.time_ns()}
   q=directory/'strict-qualification.json';atomic_create_json(q,qualification);qualification_ref=m.ref(root,str(q.relative_to(root)));artifacts=[q]
   import boto3
   client=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1').client('lambda')
   for memory in (1769,10240):
    deployment=output['functions'][memory];request={'operation':'GetFunctionConfiguration','account':output['manifest']['account'],'region':output['manifest']['region'],'FunctionName':deployment['function_name'],'Qualifier':deployment['version']}
    m.need(request['account']=='356764711652'and request['region']=='us-west-1','EXACT_READBACK_ACCOUNT_REGION')
    request_path=directory/f'request-{memory}.json';atomic_create_json(request_path,{'request':request,'started_utc_ns':time.time_ns()})
    actual=client.get_function_configuration(FunctionName=request['FunctionName'],Qualifier=request['Qualifier'])
    response=directory/f'response-{memory}.json';atomic_create_json(response,actual)
    rows.append({'memory_mb':memory,'request':request,'request_started_ref':m.ref(root,str(request_path.relative_to(root))),'response_ref':m.ref(root,str(response.relative_to(root)))})
    artifacts.extend([request_path,response])
   for reference in context:m.checked(root,reference)
   return {'artifact_paths':artifacts,'requests':2,'query_invocations':0,'producer_ref':producer}
  receipt=run_action(root,'auxiliary-qualified-config-readbacks-v2',[str(Path(__file__).resolve()),'--root',str(root),'--execute-readback'],callback,inputs=[root/r['path']for r in context+[producer]],why='Strict current W/T qualification then exact two qualified GetConfig readbacks; no invocation')
  m.need(receipt['status']=='SUCCEEDED','READBACK_ACTION_FAILED')
  proof={'status':'ACTUAL_QUALIFIED_OUTPUT_CONFIG_READBACKS_V2','producer_ref':producer,'context_refs':context,'qualification_ref':qualification_ref,'action_terminal_ref':m.ref(root,'evidence/actions/'+receipt['action_id']+'/terminal.json'),'rows':rows}
  output=root/'evidence/actions'/receipt['action_id']/'readbacks-descriptor.json';m.core().create(output,m.encoded(proof));return m.ref(root,str(output.relative_to(root)))
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',required=True,type=Path);p.add_argument('--execute-readback',action='store_true');a=p.parse_args();m.need(a.execute_readback,'EXPLICIT_ROOT_READBACK_REQUIRED');print(json.dumps(produce(a.root),sort_keys=True,indent=2))
