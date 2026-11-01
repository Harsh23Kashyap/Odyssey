"""Finite hash-bound admission/export/binding/closure action; no fit/evaluation/SDK."""
import argparse,importlib.util,json,os,sys
from pathlib import Path
import issuer as a
import automatic

def inventory(reader,ref):
 doc=reader.doc(ref);parent=Path(ref['path']).parent;rows=doc['files'];need=a.need;need(isinstance(rows,list)and len(rows)<=128,'INVENTORY_BOUND');names=set();refs=[]
 for row in rows:
  p=Path(row['path']);need(not p.is_absolute()and '..'not in p.parts and p.parts,'INVENTORY_MEMBER_SCOPE');need(str(p)not in names,'DUPLICATE_MEMBER');names.add(str(p));r={'path':str(parent/p),'bytes':row['bytes'],'sha256':row['sha256']};reader.read(r);refs.append(r)
 actual={str(p.relative_to(reader.root/parent))for p in(reader.root/parent).rglob('*.py')};need(actual=={x for x in names if x.endswith('.py')},'ALL_EXECUTABLE_MEMBERS_REQUIRED');return refs

def checked_inputs(root,context_ref,resolver_ref,own_inventory_ref,bridge_inventory_ref):
 reader=a.Reader(root);sources=inventory(reader,own_inventory_ref);bridge_sources=inventory(reader,bridge_inventory_ref);context=reader.doc(context_ref);resolver=reader.doc(resolver_ref)if resolver_ref else None
 own={r['path']:r for r in sources};here=Path(__file__).resolve().parent
 for name in ('cli.py','issuer.py','automatic.py'):a.need(str((here/name).relative_to(reader.root))in own,'EXACT_EXECUTING_SOURCE_INVENTORY')
 bridge=[r for r in bridge_sources if Path(r['path']).name=='bridge.py'];a.need(len(bridge)==1,'EXACT_BRIDGE_MEMBER');return reader,context,resolver,sources+bridge_sources,bridge[0]

def execute(root,context_ref,resolver_ref,own_inventory_ref,bridge_inventory_ref,output,prepare_and_close):
 reader,context,resolver,sources,bridge_ref=checked_inputs(root,context_ref,resolver_ref,own_inventory_ref,bridge_inventory_ref);root=reader.root;out=reader.path(output);a.need(Path(output).is_relative_to('evidence/qualification/confirmation-input-preparation')and not out.exists(),'EXCLUSIVE_OUTPUT')
 a.need(context.get('evidence_mode')=='NATIVE_CAPTURE','NATIVE_CONTEXT_ONLY');a.need(not prepare_and_close or resolver is not None,'RESOLVER_REQUIRED');sys.dont_write_bytecode=True;sys.path.insert(0,str(root/'python'));from actions import campaign_lock,run_action,atomic_create_json
 import controller
 def callback(directory):
  # Two distinct genuine lock scopes, never nested. Recheck exact refs at both.
  with campaign_lock(root):
   reader.recheck();actual=dict(context)
   if prepare_and_close:
    g=automatic.generator(reader);ds,ts,order=g.pairs(reader.read(context['artifacts']['ledger']),'confirmation');actual['predictions']={aid:reader.ref(str(Path(ds[aid][2]['request_path']).parent/'prediction.json'))for aid in order}
   admission=a.derive(root,actual,a.Native(root));reader.recheck();out.mkdir(parents=True,exist_ok=False);ap=out/'admission.json';admission.update(producer_action_id=Path(directory).name,producer_context_ref=context_ref,producer_resolver_ref=resolver_ref,producer_source_refs=sources);atomic_create_json(ap,admission)
   result={'status':'CONFIRMATION_ADMISSION_DERIVED_NOT_EVALUATED','admission_ref':reader.ref(str(ap.relative_to(root)))}
   if prepare_and_close:
    records=out/'records.jsonl';controller.export_block(root,'confirmation',records);exports={k:reader.ref(str(p.relative_to(root)))for k,p in [('records',records),('feasibility',records.with_suffix('.cells.json')),('export_provenance',records.with_suffix('.provenance.json'))]};result=automatic.bind(reader,actual,resolver,result['admission_ref'],exports);atomic_create_json(out/'preparation-result.json',result)
   reader.recheck()
  if prepare_and_close and result['closure_spec']is not None:
   spec_path=out/'closure-spec.json';atomic_create_json(spec_path,result['closure_spec']);spec_ref=reader.ref(str(spec_path.relative_to(root)));reader.recheck();reader.read(bridge_ref);s=importlib.util.spec_from_file_location('exact_confirmation_closure_bridge',reader.path(bridge_ref['path']));bridge=importlib.util.module_from_spec(s);s.loader.exec_module(bridge);closure=bridge.publish(root,reader.doc(spec_ref),str((out/'closure').relative_to(root)));reader.recheck();atomic_create_json(out/'closure-result.json',closure);result.update(closure=closure,closure_spec_ref=spec_ref)
  reader.recheck();return {'artifact_paths':[p for p in out.rglob('*')if p.is_file()],'preparation':result,'worker_invocations':0,'auditor_invocations':0}
 command=[sys.executable,str(Path(__file__).resolve()),*sys.argv[1:]];input_refs=[context_ref,own_inventory_ref,bridge_inventory_ref,*sources]+([resolver_ref]if resolver_ref else[])
 return run_action(root,'prepare-confirmation-analysis-closure',command,callback,inputs=[reader.path(r['path'])for r in input_refs],why='Exact source/context-bound derived confirmation admission and optional native export/automatic complete closure. No fit/evaluation/SDK.')

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--context-ref',required=True);p.add_argument('--resolver-ref');p.add_argument('--inventory-ref',required=True);p.add_argument('--bridge-inventory-ref',required=True);p.add_argument('--output');p.add_argument('--inspect',action='store_true');p.add_argument('--prepare-and-close',action='store_true');args=p.parse_args();values=[json.loads(x)if x else None for x in (args.context_ref,args.resolver_ref,args.inventory_ref,args.bridge_inventory_ref)]
 if args.inspect:
  reader,context,resolver,sources,bridge=checked_inputs(args.root,*values);reader.recheck();print(json.dumps({'status':'EXACT_CONTEXT_RESOLVER_SOURCE_BINDINGS_CHECKED_NOT_ADMISSION','source_members':len(sources),'bridge_ref':bridge}));return
 a.need(args.output is not None,'OUTPUT_REQUIRED');print(json.dumps(execute(args.root,*values,args.output,args.prepare_and_close),sort_keys=True))
if __name__=='__main__':main()
