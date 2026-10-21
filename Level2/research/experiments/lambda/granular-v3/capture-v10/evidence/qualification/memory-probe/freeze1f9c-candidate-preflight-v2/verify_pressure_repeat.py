from pathlib import Path
import runpy,json
root=Path.cwd();ns=runpy.run_path(str(root/'evidence/qualification/memory-probe/freeze1f9c-candidate-preflight-v2/verify_prepared_inputs.py'))
sha=ns['digest'];read=ns['read_json'];f=root/'evidence/source/freeze.json';b=root/'evidence/build/manifest.json';p=root/'evidence/qualification/memory-probe/remote-protocol-x86-v8/build-output-002/x86-v8-binary-identity.json'
assert sha(f)==ns['EXPECTED_FREEZE'] and sha(b)==ns['EXPECTED_BUILD']
c=root/'evidence/qualification/memory-probe/simultaneous-pressure-x86-v6/candidate-v1';w=root/'evidence/qualification/memory-probe/simultaneous-pressure-x86-v6/run-002-prepared'
assert sha(c/'candidate-manifest.json')=='923ee460150dcf3802d1260478e0e1753123f838e0869d389ad883db7ab5f796'
assert sha(w/'preparation-receipt.json')=='fb789697cbbd624292e4859d0fdee1a13f36d82b03aa4bbd079f6065943fbbfa'
rows={x['path']:x for x in read(f)['artifacts']}
result=ns['check_pressure'](c,w,rows,sha(f),sha(b),sha(p),read(b),read(p))
print(json.dumps({'status':'ROOT_REPEAT_PREFLIGHT_PASS','scope':'unchanged pressure candidate only; prior run failure remains','pressure':result,'runtime_qualification':False}))
