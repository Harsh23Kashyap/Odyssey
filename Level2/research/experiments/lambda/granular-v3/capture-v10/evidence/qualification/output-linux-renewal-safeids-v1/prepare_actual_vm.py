import json, subprocess
from pathlib import Path
root=Path.cwd()
old=root/'evidence/actions/45b23a870e934ed096f55e3096bd8499/command-started.json'
argv=json.loads(old.read_text())['argv']
argv=[s.replace('output-linux-renewal-local32-v1','output-linux-renewal-safeids-v1') for s in argv]
subprocess.run(['python3','-B','python/record_command.py','--why','Prepare fresh no-network Linux fixture with safe request IDs, unchanged exact worker/helper and limits','--',*argv],check=True)
