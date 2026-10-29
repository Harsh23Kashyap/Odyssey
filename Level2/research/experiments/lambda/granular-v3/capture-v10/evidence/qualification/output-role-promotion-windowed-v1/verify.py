from pathlib import Path
import json,hashlib,sys
r=Path.cwd();candidate=r/'evidence/qualification/auxiliary-controller-renewal-v3/candidate';sys.path.insert(0,str(candidate))
import worker_roles,layer_boundary
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(candidate/'worker_roles.py')=='daaf96a424ff1c98a1eaf1bf0ed32b58a86a1f240e31d70100a1398c2201f7ef'
assert sha(candidate/'layer_boundary.py')=='3cf50a3d1e822f626a74ba83729dfe61daf9a317a1d5840b7a8aa3ade2e14472'
manifest=Path('evidence/qualification/output-only-deployment-v2/qualification-packet-windowed-v5-r1/qualified-output-role-candidate.json')
assert sha(r/manifest)=='f541510611f6593ec7189268c34bc9dd17cc571a232dc3e6fa6e824e0fffd0a0'
identity={'source_freeze_sha256':'8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f','build_manifest_sha256':'223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8','worker_package_sha256':'8c5f42192fa57cb3315b9f027ca2a239bd6ae3eaf01c09c0f9ad3b2a2f6a20ea','telemetry_layer_sha256':'613d82e995075e5712363269d3f56a577908a34fa0ee6edb7a8dbbe7faa29db7','telemetry_layer_arn':'arn:aws:lambda:us-west-1:356764711652:layer:harsh-lambda-granular-v3-r10-g8e9c080bdedb-223b10ea-telemetry:1'}
cfg=json.loads((r/'config/campaign.json').read_bytes())
role=worker_roles.load_output_role(r,cfg,manifest,main_identity=identity)
value={'status':'STRICT_OUTPUT_ROLE_PACKET_VERIFIED_NOT_PROMOTED','manifest_path':str(manifest),'manifest_sha256':sha(r/manifest),'function_memories':sorted(role['functions']),'worker_invocations':0,'active_source_changed':False}
out=r/'evidence/qualification/output-role-promotion-windowed-v1/strict-verification.json'
with out.open('x') as f:json.dump(value,f,sort_keys=True,indent=2);f.write('\n')
print(json.dumps(value,sort_keys=True))
