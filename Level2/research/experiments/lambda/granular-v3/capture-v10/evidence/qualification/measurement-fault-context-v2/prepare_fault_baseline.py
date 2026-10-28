"""Prepare PENDING fault metadata only; no approval, dispatch, ACK or network."""
from pathlib import Path
import argparse,json,sys
import prepare_measurement_baseline as b
HERE=Path(__file__).resolve().parent

def prepare(root):
 root=b.verify_context(root);raw=json.loads(b.source(root,'config/campaign.json').read_bytes());b.reserve_absent(root,raw)
 old=sys.path[:]
 try:
  sys.path.insert(0,str(root/'python'));import campaign,controller
  b.need(Path(campaign.__file__).resolve()==root/'python/campaign.py' and Path(controller.__file__).resolve()==root/'python/controller.py','PRODUCTION_MODULE_ORIGIN_CHANGED')
  from context_contract import budget
  counter=budget(controller);from fault_supervisor import Supervisor,REQUIRED_GATES
  from helper_adapter import load
  helper=load(root);owner=object.__new__(helper.SupervisedReadinessDriver);owner.root=root;owner.controller=controller;owner.campaign=campaign;owner._verify_code_pins()
  with campaign.campaign_lock(root),controller.shared_budget_lock(root,campaign.configuration(root)):
   cfg=campaign.configuration(root);b.reserve_absent(root,cfg);b.need(not (root/'evidence/control/stop-resumed.json').exists(),'UNOWNED_ACK_PRESENT')
   for gate in REQUIRED_GATES:campaign.require_gate(root,gate);b.need(campaign.gate_is_current(root,gate),'PREDECESSOR_GATE_NOT_CURRENT')
   summary=counter(root,cfg);rows=controller.read_records(controller.ledger_path(root,'faults'));analysis=controller.read_records(root/controller.ARCHIVE_AUDITOR_SESSION_LEDGER)
   value=json.loads((HERE/'baseline.pending.json').read_bytes());from fault_case_protocol import POLICY;value['allowed_qualification_errors']=POLICY;b.need(value['status']=='PENDING_ROOT_REVIEW' and value['reviewer'] is None,'TEMPLATE_NOT_PENDING')
   value['required_gates']=sorted(REQUIRED_GATES);value['counters']={'global_dispatches':summary['total_dispatches'],'shared_fault_dispatches':summary['blocks']['faults']['dispatches'],'fault_dispatches':len(b.unique(rows,'DISPATCH')),'fault_outcomes':len(b.unique(rows,'OUTCOME'))+len(b.unique(rows,'RESOLUTION')),'analysis_dispatches':len(b.unique(analysis,'DISPATCH')),'analysis_outcomes':len(b.unique(analysis,'OUTCOME'))}
   paths=['config/campaign.json','python/controller.py','python/campaign.py','python/qualification.py','python/archive_auditor_session.py','python/archive_auditor_binding.json','evidence/source/freeze.json','evidence/build/manifest.json','evidence/qualification/telemetry-allocation-x86.json','evidence/orders/faults.json','evidence/control/stop-request.json',*['evidence/gates/'+name+'.json' for name in REQUIRED_GATES]]
   paths += [str(f.relative_to(root)) for f in HERE.iterdir() if f.is_file() and f.suffix in ('.py','.json')];value['pins']={rel:b.sha(b.source(root,rel)) for rel in sorted(set(paths))}
   view=object.__new__(Supervisor);view.root=root;view.path=Path(__file__);view.baseline_sha=b.sha(Path(__file__));view.base=value;view.controller=controller;view.campaign=campaign;view.budget=counter;checked=view.snapshot()
   value['preparation']={'status':'PENDING_FAULT_BASELINE_NO_ADMISSION','planned_cell':checked['planned'],'allowed_qualification_errors':'REQUIRES_SEPARATE_EXPLICIT_CASE_PROTOCOL_REVIEW','aws_calls':0,'worker_invocations':0,'ack_created':False}
   return value
 finally:sys.path[:]=old

def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();value=prepare(a.root);root=a.root.resolve();output=a.output if a.output.is_absolute() else root/a.output;b.need(output.parent.resolve()==HERE and not output.exists() and not output.is_symlink(),'FRESH_BASELINE_OUTPUT_INSIDE_PACKAGE_REQUIRED');b.need(value['status']=='PENDING_ROOT_REVIEW' and value['reviewer'] is None,'BUILDER_CANNOT_APPROVE');data=(json.dumps(value,sort_keys=True,indent=2)+'\n').encode();f=output.open('xb');f.write(data);f.flush();__import__('os').fsync(f.fileno());f.close();print(json.dumps({'status':value['status'],'path':str(output.relative_to(root)),'sha256':b.sha(output),'counters':value['counters'],'aws_calls':0,'ack_created':False},sort_keys=True))
if __name__=='__main__':main()
