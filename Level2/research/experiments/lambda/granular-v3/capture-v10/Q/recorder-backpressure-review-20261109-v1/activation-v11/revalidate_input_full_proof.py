"""Revalidate retained full-input hash evidence; never claim a fresh download."""
from pathlib import Path
import sys,json
CAP=Path(__file__).resolve().parents[3];sys.path.insert(0,str(CAP/'python'))
from actions import run_action,campaign_lock
import campaign
from input_archive import verify_archived_remote_inputs_full
if __name__=='__main__':
 with campaign_lock(CAP):
  config=campaign.configuration(CAP)
  receipt=run_action(CAP,'inputs-offline-proof-revalidation',[sys.executable,str(Path(__file__).resolve())],lambda _:verify_archived_remote_inputs_full(CAP,config),inputs=[Path(__file__).resolve(),CAP/'python/input_archive.py',CAP/'config/campaign.json',CAP/'config/dataset-manifest.json',CAP/'evidence/inputs/remote-full.json'],why='Revalidate existing 32-object full-GET evidence against unchanged frozen input identities; not fresh S3 transfer. Every worker still hashes downloaded input bytes.')
  campaign.mark_gate(CAP,'inputs',receipt);assert campaign.gate_is_current(CAP,'inputs');print(json.dumps({'action_id':receipt['action_id'],'status':receipt['status'],'result':receipt['result']}))
