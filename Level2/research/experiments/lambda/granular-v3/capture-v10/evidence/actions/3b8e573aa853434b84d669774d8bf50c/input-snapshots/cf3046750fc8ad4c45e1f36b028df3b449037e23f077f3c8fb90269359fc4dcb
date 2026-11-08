from pathlib import Path
import json,subprocess,time
r=Path(__file__).resolve().parents[1];repo=r.parents[5];q=r/'Q/completed-recovery-git-checkpoint-v1'
def out(*a):return subprocess.check_output(['git',*a],cwd=repo,text=True).strip()
head=out('rev-parse','HEAD');assert head=='99f81016d89654149bd5c54ca877e15311a87bce';remote=out('ls-remote','--heads','origin','refs/heads/codex/lambda-granular-v3-r10').split()[0];assert head==remote
x={'status':'REMOTE_BRANCH_HEAD_VERIFIED','verified_utc_ns':time.time_ns(),'head':head,'remote_head':remote,'ahead_behind':out('rev-list','--left-right','--count','HEAD...origin/codex/lambda-granular-v3-r10'),'push_command':['git','push','origin','codex/lambda-granular-v3-r10'],'push_timing_note':'Push already completed via tool; this receipt records subsequent remote verification, not a fabricated pre-push start.','query_invoked':False,'reserve_access':False}
with (q/'push-readback.json').open('x') as f:json.dump(x,f,indent=2);f.write('\n')
print(head,'remote verified')
