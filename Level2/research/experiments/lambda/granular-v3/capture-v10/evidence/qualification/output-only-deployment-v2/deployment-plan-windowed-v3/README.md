# Exact outer Linux artifact-list renewal

Fresh v3; v2 issuer SHA7264611f remains unchanged historical candidate. Raw Linux result files are not modified.

The exact outer guest-output-r1/artifact-hashes.tsv SHA9bf4e528 is required. Every listed relative path is verified against guest-output-r1, preserving its ./result/... convention, symlink/path/hash checks and duplicate rejection. Both result/summary.json and result/run-plan-binding.json must appear. Exact safeids directory, summary and binding pins, 22 events, isolation and all v2/original proof requirements remain.

Root attestation producer command after review:

PYTHONDONTWRITEBYTECODE=1 python3 evidence/qualification/output-only-deployment-v2/deployment-plan-windowed-v3/output_role_deployment.py --root "$PWD" --prepare-linux-review --linux-evidence-dir "$PWD/evidence/qualification/output-linux-renewal-safeids-v1/guest-output-r1/result" --destination "$PWD/evidence/qualification/output-only-deployment-v2/deployment-plan-windowed-v3/root-linux-review-r1.json"

It validates source/package inputs and all actual listed Linux bytes before creating the fresh local-functional attestation. It does not deploy or issue role qualification. Final role issuance still requires a non-null root review and real captured Lambda metadata. Root independently reviews the produced attestation before using it.

Four synthetic tests passed using isolated small metadata. They exercise the outer list, actual Linux validator, exact pins, event/isolation checks, create-only attestation, changed evidence refusal and final issuance refusal without root review. The author did not execute the actual producer, verify all actual artifacts, hash the package or invoke AWS.
