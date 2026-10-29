# Fresh v2 isolated archive dependency closure

Preserves v1 unchanged. isolated_remote loads exact pinned actions.py, archive.py and remote_archive.py bytes in dependency order, with lexical path/hash/origin checks. It temporarily replaces those module names, independent of cached foreign modules and PYTHONPATH, and restores the original module identities and sys.path in finally. Each existing full-byte archive operation executes inside that context. No qualified source file changes.

Five tests passed. A fresh Python -I subprocess traps all boto3/botocore imports, loads the actual executor and real archive dependency closure, verifies a complete synthetic object through the original remote verifier, confirms foreign-module/path restoration, and validates synthetic AWS-shaped metadata through the actual v5 issuer and pinned strict validator. This probe does not mock load or the verifier. It does not execute full prepare/make_plan against the actual package; root's independently reviewed actual offline preflight remains required.

The existing complete fake-SDK deployment workflow separately checks archive-before-create ordering, SDK attempts1, intents and no duplicate create. Its archive/prepare seams remain explicit mocks. No test claims actual S3 or Lambda execution. All v1 deployment bounds and explicit approval/preflight/apply requirements remain.

Root command after independent review uses this directory's deploy.py --approval EXACT_ROOT_REVIEWED_JSON for offline preflight. Only an explicit --apply --output FRESH_V2_CHILD may make the reviewed cloud calls. No activation or AWS by the author.
