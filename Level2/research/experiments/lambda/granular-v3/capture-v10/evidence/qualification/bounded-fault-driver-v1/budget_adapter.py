"""Private pinned budget function: existing reserve ledger stops before any read."""
import hashlib,inspect,pathlib
from fault_contract import need
CONTROLLER_SHA='848ed0823887cc01799d8091b61b404d24ac5d997205b966bd12d3025a4af912'
OLD="""            if block=='reserve' and path.exists():
                if directory==root:assert_readable(path,root,integrity_only=True)
                else:append_jsonl(root/'evidence/access-audit/related-reserve-count-access.jsonl', {
                    'mode':'INTEGRITY_COUNTS_ONLY','source_root':str(directory),'source_path':str(path.relative_to(directory)),
                    'consumes_independence':False,'status':'ALLOWED_NO_OUTCOME_EXPORT'})
            count=_dispatch_count(path)"""
NEW="""            if block=='reserve':
                _fault_budget_need(not path.exists() and not path.is_symlink(), 'RESERVE_LEDGER_EXISTS_NO_READ_BUDGET_REVIEW_REQUIRED')
                count=0
            else:
                count=_dispatch_count(path)"""
def load(controller):
 p=pathlib.Path(controller.__file__);need(hashlib.sha256(p.read_bytes()).hexdigest()==CONTROLLER_SHA,'FAULT_BUDGET_CONTROLLER_CHANGED')
 source=inspect.getsource(controller.shared_budget_summary);need(source.count(OLD)==1,'FAULT_BUDGET_SEAM_CHANGED')
 namespace=dict(controller.__dict__);namespace['_fault_budget_need']=need
 exec(compile(source.replace(OLD,NEW,1),str(p)+'#fault-no-reserve-read-budget','exec'),namespace)
 return namespace['shared_budget_summary']
