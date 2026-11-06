"""Repair only issued evidence gate pin, preserve badstage and issued authority."""
import argparse,ast,copy,difflib,hashlib,importlib.util,json,shutil,sys
from pathlib import Path
H=Path(__file__).resolve().parent;s=importlib.util.spec_from_file_location('anchored_issuer_v2',H/'issue_inert_source_authority_v2.py');v=importlib.util.module_from_spec(s);s.loader.exec_module(v);i=v.i
AUTH='cbe4bbf876fe5bbd62673ed4db6fe3a2fa49848cb4f8de3b59c6fdeac46592b0'
GATE='python/current_native_qualification_transition.py'
def prepare(root,mref,sref):
 m=json.loads(i.bound(root,mref));summary=json.loads(i.bound(root,sref));authority=json.loads(i.bound(root,m['issued_authority_ref']));i.need(m['authority_sha256']==m['issued_authority_ref']['sha256']==AUTH,'SAME_ISSUED_AUTHORITY_REQUIRED');subjects={x['path']:x for x in summary['files']};raw={}
 for x in m['files']:
  name=x['path'];subject=subjects[name];unbound=i.safe(root,subject['staged_path']).read_bytes();i.need(len(unbound)==subject['bytes']and i.sha(unbound)==subject['sha256'],'REVIEWED_UNBOUND_DRIFT');bad=i.bound(root,x['after'])
  if name==GATE:
   fixed=v.bind_gate(unbound,AUTH);changes=[(a,b)for a,b in zip(unbound.splitlines(),fixed.splitlines())if a!=b];i.need(len(changes)==1 and changes[0][0]==b'AUTHORITY_SHA256=None','ONLY_BINDING_LINE_CHANGE');i.need(len(fixed)==len(unbound)+62,'EXACT_PLUS62');expected=authority['readiness_epoch_controller_patches'][GATE]['after'];i.need(expected=={'bytes':len(fixed),'normalized_sha256':i.sha(unbound)},'AUTHORITY_NORMALIZED_IDENTITY');raw[name]=fixed
  else:i.need(bad==unbound,'OTHER_TWELVE_CHANGED');raw[name]=bad
  if name.endswith('.py'):ast.parse(raw[name])
 i.need(len(raw)==13,'EXACT13');return m,raw,{'status':'ANCHORED_GATE_PIN_REPAIR_REVIEW_READY','bad_manifest':mref,'reviewed_summary':sref,'authority_unchanged':m['issued_authority_ref'],'files':13,'changed_source_lines':1,'normalizer_literal_unchanged':True,'all_python_ast_passed':True,'fixed_gate_bytes':len(raw[GATE]),'fixed_gate_sha256':i.sha(raw[GATE]),'repair_tool_sha256':i.sha(Path(__file__).read_bytes())}
def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--manifest-ref',required=True);p.add_argument('--summary-ref',required=True);p.add_argument('--output',required=True);p.add_argument('--repair',action='store_true');a=p.parse_args();root=a.root.resolve();i.need(shutil.disk_usage(root).free>=48*1024**3,'DISK_BELOW_FLOOR');m,raw,proof=prepare(root,json.loads(a.manifest_ref),json.loads(a.summary_ref));out=i.safe(root,a.output);i.need(out.is_relative_to(H)and not out.exists(),'NEW_EVIDENCE_OUTPUT_REQUIRED')
 if a.repair:
  sys.path.insert(0,str(root/'python'));from actions import atomic_create,atomic_create_json
  out.mkdir(parents=True);fixed=copy.deepcopy(m);fixed['pin_repair_provenance']=proof
  for x in fixed['files']:
   name=x['path'];dest=out/'staged'/name;dest.parent.mkdir(parents=True,exist_ok=True);atomic_create(dest,raw[name]);x['after']={'path':str(dest.relative_to(root)),'bytes':len(raw[name]),'sha256':i.sha(raw[name])}
  atomic_create_json(out/'patch-manifest.json',fixed);atomic_create_json(out/'repair-proof.json',proof);proof['fixed_manifest_path']=str((out/'patch-manifest.json').relative_to(root))
 print(json.dumps(proof,sort_keys=True))
if __name__=='__main__':main()
