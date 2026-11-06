cat > 'Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/current-output-w-hosted-v5/provenance-recovery-v1/recover_executed_tool_inputs.py' <<'PY'
"""Recover exact local tool inputs; never relabel logical action argv as an executed command."""
from pathlib import Path
import json,re,hashlib,ast
HERE=Path(__file__).resolve().parent
SOURCE=Path('/Users/harshkashyap/.codex/sessions/2026/11/05/rollout-2026-11-05T13-52-38-01a1aacd-87b1-7bd0-97d0-e65deb57d69b.jsonl')
def sha(b):return hashlib.sha256(b).hexdigest()
rows=[];started=False
for number,line in enumerate(SOURCE.open(),1):
 record=json.loads(line);p=record.get('payload',{})
 if p.get('type')!='function_call' or p.get('name')!='functions.exec':continue
 tool=p.get('arguments','')
 match=re.search(r'cmd\s*:\s*("(?:\\.|[^"\\])*")',tool)
 if not match:continue
 command=json.loads(match.group(1))
 if '/tmp/prepare_complete_w_qual.py' in command:started=True
 if not started or 'actions.run_action'not in command:continue
 ordinal=len(rows)+1;dest=HERE/f'executed-{ordinal:02d}';dest.mkdir(exist_ok=False)
 js=tool.encode();shell=command.encode();(dest/'actual-executed-tool-input.js').write_bytes(js);(dest/'actual-executed-shell-command.sh').write_bytes(shell)
 scripts=[]
 # The body is extracted from the actual executed heredoc, with original final newline.
 pattern=r"(?:python3 -B - <<'PY'|cat\s*>\s*[^\n]+<<'PY')\n(.*?)\nPY(?:\n|$)"
 for i,match in enumerate(re.finditer(pattern,command,re.S),1):
  body=(match.group(1)+'\n').encode();path=dest/f'actual-inline-script-{i}.py';path.write_bytes(body);scripts.append({'name':path.name,'bytes':len(body),'sha256':sha(body)})
 actual_gh=[]
 for script in scripts:
  try:tree=ast.parse((dest/script['name']).read_bytes())
  except SyntaxError:continue
  for node in ast.walk(tree):
   if isinstance(node,ast.List):
    try:value=ast.literal_eval(node)
    except (ValueError,TypeError):continue
    if value and value[0]=='gh':actual_gh.append(value)
 rows.append({'source_record_line':number,'source_record_timestamp':record.get('timestamp'),'source_call_id':p.get('call_id'),'source_record_sha256':sha(line.encode()),'recovery_directory':dest.name,'tool_input_sha256':sha(js),'shell_command_sha256':sha(shell),'inline_scripts':scripts,'literal_actual_gh_argv':actual_gh,'limitation':'Historical actions.run_action STARTED argv was a logical operation label in some records, not the exact OS command. Preserve it unchanged. Exact executed shell/tool input and embedded subprocess argv are recovered here; no prior command, timestamp, or STARTED record is fabricated.'})
assert rows,'NO_ACTUAL_TOOL_INPUTS_FOUND'
manifest={'schema':'executed-tool-input-recovery-for-logical-action-argv-v1','status':'EXACT_LOCAL_TOOL_INPUTS_RECOVERED_LATER_HISTORICAL_LOGICAL_ARGV_NOT_RELABELED','source_session_path':str(SOURCE),'records':rows,'reexecution_performed':False,'historical_STARTED_modified':False,'recovery_time_is_not_original_execution_time':True}
(HERE/'recovery-manifest.json').write_text(json.dumps(manifest,indent=2,sort_keys=True)+'\n')
print(json.dumps({'recovered_tool_calls':len(rows),'manifest':str(HERE/'recovery-manifest.json'),'historical_STARTED_modified':False}))
PY
cd 'Level2/research/experiments/lambda/granular-v3/capture-v10'
PYTHONDONTWRITEBYTECODE=1 python3 -B python/record_command.py --why 'Recover exact executed local tool inputs and scripts for earlier logical action labels; preserve original STARTED records and disclose limitation, no reexecution' -- python3 -B evidence/qualification/current-output-w-hosted-v5/provenance-recovery-v1/recover_executed_tool_inputs.py