from pathlib import Path
import hashlib,json,sys
r=Path.cwd();b=r/'evidence/qualification/output-role-sourcepin-boundary-v1';sys.path.insert(0,str(b));import worker_roles,layer_boundary
h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert h(b/'worker_roles.py')=='437e11131c8fdf3b32cc4a53912e7137e5a49744e7fe91581f3811396c614a32'
assert h(b/'layer_boundary.py')=='3cf50a3d1e822f626a74ba83729dfe61daf9a317a1d5840b7a8aa3ade2e14472'
view=r/'evidence/qualification/output-role-promotion-windowed-v2/rootview';rel=Path('evidence/qualification/output-role-promotion-windowed-v2/qualified-output-role-canonical-candidate.json');m=json.loads((view/rel).read_bytes());original=json.loads((r/'evidence/qualification/output-only-deployment-v2/qualification-packet-windowed-v5-r1/qualified-output-role-candidate.json').read_bytes());assert [k for k in m if m[k]!=original[k]]==['fixture_catalog_path'];assert m['fixture_catalog_path']=='config/output-fixture-catalog.json'
identity={'source_freeze_sha256':'8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f','build_manifest_sha256':'223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8','worker_package_sha256':'8c5f42192fa57cb3315b9f027ca2a239bd6ae3eaf01c09c0f9ad3b2a2f6a20ea','telemetry_layer_sha256':'613d82e995075e5712363269d3f56a577908a34fa0ee6edb7a8dbbe7faa29db7','telemetry_layer_arn':'arn:aws:lambda:us-west-1:356764711652:layer:harsh-lambda-granular-v3-r10-g8e9c080bdedb-223b10ea-telemetry:1'}
role=worker_roles.load_output_role(view,json.loads((view/'config/campaign.json').read_bytes()),rel,main_identity=identity)
assert len(role['catalog'])==12 and sorted(role['functions'])==[1769,10240]
v={'status':'ACTUAL_W_PACKET_ROOTVIEW_VERIFIED_WITH_EXPLICIT_SOURCEPIN_BOUNDARY','worker_roles_sha256':h(b/'worker_roles.py'),'canonical_manifest_sha256':h(view/rel),'fixture_catalog_sha256':h(view/'config/output-fixture-catalog.json'),'output_cells':12,'function_memories':sorted(role['functions']),'active_config_changed':False,'active_worker_roles_changed':False,'worker_invocations':0,'aws_calls':0,'scope':'Offline real saved AWS metadata and real archived fixture receipts; new staged verifier boundary, not active promotion or ordinary campaign admission.'}
with (b/'actual-verification.json').open('x') as f:json.dump(v,f,sort_keys=True,indent=2);f.write('\n')
print(json.dumps(v,sort_keys=True))
