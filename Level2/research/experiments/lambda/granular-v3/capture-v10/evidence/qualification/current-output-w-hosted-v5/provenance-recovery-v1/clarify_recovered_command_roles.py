"""Distinguish literal subprocess arguments from historical logical action labels."""
from pathlib import Path
import json,ast,hashlib
HERE=Path(__file__).resolve().parent;p=HERE/'recovery-manifest.json';raw=p.read_bytes();(HERE/'recovery-manifest-before-command-role-clarification.json').write_bytes(raw);d=json.loads(raw)
for row in d['records']:
 row['literal_gh_lists_not_all_executed']=row.pop('literal_actual_gh_argv');row['actual_literal_subprocess_argv']=[];row['historical_custom_action_labels']=[]
 for script in row['inline_scripts']:
  source=(HERE/row['recovery_directory']/script['name']).read_text()
  try:tree=ast.parse(source)
  except SyntaxError:continue
  for node in ast.walk(tree):
   if not isinstance(node,ast.Call)or not isinstance(node.func,ast.Attribute):continue
   if node.func.attr=='run_action'and len(node.args)>=3:
    try:operation=ast.literal_eval(node.args[1])
    except (ValueError,TypeError):operation=None
    row['historical_custom_action_labels'].append({'operation':operation,'argv_expression':ast.get_source_segment(source,node.args[2]),'argv_is_not_asserted_exact_OS_command':True})
   if node.func.attr in ('Popen','run','check_output','subprocess_checked')and node.args:
    try:value=ast.literal_eval(node.args[0])
    except (ValueError,TypeError):continue
    if isinstance(value,list)and value and value[0]=='gh':row['actual_literal_subprocess_argv'].append(value)
d['limitation']='Historical STARTED action argv may be a logical label. Only actual_literal_subprocess_argv denotes literal subprocess arguments; other dynamic argv are recoverable from the exact scripts. No original STARTED is edited or backdated.'
p.write_text(json.dumps(d,indent=2,sort_keys=True)+'\n');print(json.dumps({'records':len(d['records']),'manifest_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'manifest_bytes':p.stat().st_size,'reexecution_performed':False}))
