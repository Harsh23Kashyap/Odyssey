"""Create a fresh local helper stress runner; never launch it."""
import hashlib,json,ast
from pathlib import Path
H=Path(__file__).resolve().parent;ROOT=H.parents[2]
BASE='evidence/qualification/output-linux-renewal-safeids-v1/prepared-r1/al2023_output_fixture_runner_r6.py'
BASE_SHA='649c21222722d5c36294ed972dcbab445c259a38b09a714482a11c9bb62a3a7f'
def render(text):
 if hashlib.sha256(text.encode()).hexdigest()!=BASE_SHA:raise ValueError('BASE_RUNNER_DRIFT')
 def change(old,new):
  nonlocal text
  if text.count(old)!=1:raise ValueError('EXACT_SEAM_DRIFT:'+old[:60])
  text=text.replace(old,new)
 change('    runtime_cases=cases+negatives', '''    expanded=[]
    for cycle in range(8):
        for index,case in enumerate(cases):
            item=copy.deepcopy(case);rid=f'warm-{cycle:02d}-{index:02d}'
            item['request_id']=rid;item['request']['attempt_id']=rid
            item['request']['artifact_prefix']=item['request']['artifact_prefix'].rsplit('/',1)[0]+'/'+rid
            expanded.append(item)
    cases=expanded;negatives=[];runtime_cases=cases
    observer=Observer(args.output)
''')
 change('class MultiRuntimeState:', 'from observer import Observer\n\nclass MultiRuntimeState:')
 change('        def do_GET(self):\n            b,k=self.identity_from_path();', '''        def do_PUT(self):
            b,k=self.identity_from_path()
            if k.endswith('.gtrace') and observer.pid is not None:
                owner=next((c for c in runtime_cases if k.startswith(c['request']['artifact_prefix'].rstrip('/')+'/')),None)
                if owner is None: raise ValueError('TRACE_PUT_PREFIX_NOT_OWNED')
                observer.trace_put(owner['request_id'])
            return super().do_PUT()
        def do_GET(self):
            b,k=self.identity_from_path();''')
 change('        worker_proc=subprocess.Popen([str(worker)]', '        observer.bind(extension.pid)\n        worker_proc=subprocess.Popen([str(worker)]')
 change("            ext_state.event_queue.put({'eventType':'INVOKE'", "            observer.snapshot('BEFORE_INVOKE_AND_BEGIN',rid)\n            ext_state.event_queue.put({'eventType':'INVOKE'")
 change("            trace=verify_trace_archive(s3,req,receipt,args.output,rid,args.source_root.resolve())", "            observer.snapshot('AFTER_COMPLETE_RECEIPT',rid)\n            trace=verify_trace_archive(s3,req,receipt,args.output,rid,args.source_root.resolve())")
 change("'scope':'ACTUAL_X86_64_AL2023_BOOTSTRAP_LOCAL_FUNCTIONAL_ONLY'", "'scope':'LOCAL_EXACT_HELPER_WARM_ALLOCATION_STRESS_NOT_MAIN_Q6_REPRODUCTION'")
 change("'frozen_catalog_preflight_rejections':4", "'frozen_catalog_preflight_rejections':0")
 change("'pre_decode_full_get_checksum_rejection':1", "'pre_decode_full_get_checksum_rejection':0")
 ast.parse(text);return text

def prepare(output):
 output=Path(output)
 if not output.is_absolute()or output.parent.resolve()!=H or output.exists()or output.is_symlink():raise ValueError('FRESH_DIRECT_CHILD_REQUIRED')
 text=render((ROOT/BASE).read_text());observer=(H/'observer.py').read_bytes();output.mkdir()
 for name,raw in [('warm_runner.py',text.encode()),('observer.py',observer)]:
  with (output/name).open('xb')as f:f.write(raw)
 result={'status':'PREPARED_NOT_EXECUTED','base_sha256':BASE_SHA,'cycles':8,'positive_invocations':48,'negative_invocations':0,'same_worker_and_helper':True,'main_Q6_reproduction':False,'source_or_resource_changes':False,'ready_phase':'FIRST_GTRACE_PUT_LATE_WITNESS_NOT_EXACT_BEGIN_READY','files':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in output.iterdir()}}
 (output/'manifest.json').write_text(json.dumps(result,indent=2)+'\n');return result
if __name__=='__main__':
 import argparse
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args();print(json.dumps(prepare(a.output)))
