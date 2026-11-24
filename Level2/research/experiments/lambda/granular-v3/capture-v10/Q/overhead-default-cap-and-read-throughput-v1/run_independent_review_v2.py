from pathlib import Path
import subprocess,concurrent.futures,json
case=Path(__file__).resolve().parent
def run(model):
 with (case/'independent-review-prompt-v2.txt').open('rb') as src,(case/f'independent-{model}-review-v2.jsonl').open('xb') as out,(case/f'independent-{model}-review-v2.stderr').open('xb') as err:
  command=['codex','exec','--ignore-user-config','--ephemeral','--json','--skip-git-repo-check','--sandbox','read-only','--cd','/tmp','-m','gpt-5.6-'+model,'-']
  process=subprocess.Popen(command,stdin=src,stdout=out,stderr=err)
  try:code=process.wait(timeout=420)
  except subprocess.TimeoutExpired:
   process.terminate()
   try:process.wait(timeout=5)
   except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)
   code=124
  return {'model':model,'returncode':code}
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
 print(json.dumps(list(executor.map(run,['sol','terra']))))
