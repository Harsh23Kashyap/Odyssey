# Durable create-response recovery v4

STAGED, not executed. V3 remains preserved with its root-identified wrong CreateFunction ARN-shape assumption; its synthetic tests mirrored that assumption and were insufficient for this API boundary.

V4 explicitly distinguishes two boundaries, with no fallback: durable CreateFunction response must have exact UNQUALIFIED base function ARN and exact positive numeric returned Version; subsequent GetFunctionConfiguration for that exact Version must have exact QUALIFIED ARN. Name/config/CodeSHA/description remain required at both boundaries. Live Active/Successful status and exact expected intent/source/build tags remain mandatory. No ListVersions, inferred version or duplicateCreate is introduced. All other v3 logic is unchanged.

Six offline tests pass, now including actual durable1769 response bytes and actual original intent spec, plus a separately labelled synthetic qualified live response. Cross-use of either ARN shape is explicitly rejected. The fakeSDK now returns unqualified creation response and stores qualified live config. No AWS or actual live metadata read occurred. Root must separately confirm live qualified ARN semantics before operational apply.

V2 apply-r1 intent/response/approval/fresh/archiveproof SHA pins remain exact. New metadata and secondintent/response are exclusive writes; no old evidence overwritten. Original SDK1/dependencyclosure/fullGET/twofunction semantics and noInvoke are unchanged.

Root offline preflight: `PYTHONDONTWRITEBYTECODE=1 python3 evidence/qualification/output-role-deploy-executor-v4/deploy.py --approval evidence/qualification/output-role-deploy-executor-v2/root-approval-r1.json`.

Only after review and live calibration settled, root may separately use `--apply --output evidence/qualification/output-role-deploy-executor-v2/apply-r1`. This staging document is not operational admission.
