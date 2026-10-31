"""Root may inspect the SAME real-main thin resolver without heavy proof or lock."""
import json
from pathlib import Path
from subjects import load_bound,resolve_candidate_subject
ROOT=Path(__file__).resolve().parents[3]
def inspect(root):
 plan=load_bound(root);resolved=resolve_candidate_subject(root,plan)
 return {'status':'THIN_CANDIDATE_INPUTS_RESOLVED_NOT_NATIVE_PROOF','composition_inventory_ref':plan['bundle_inventory_ref'],'sources':{name:str(path.relative_to(root))for name,path in resolved.items()},'native_scan':False,'native_lock':False,'sdk':False}
if __name__=='__main__':print(json.dumps(inspect(ROOT),sort_keys=True,indent=2))
