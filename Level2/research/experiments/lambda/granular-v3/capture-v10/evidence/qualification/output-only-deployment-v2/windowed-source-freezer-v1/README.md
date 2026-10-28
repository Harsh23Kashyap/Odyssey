# Windowed source freeze recipe

Candidate only. Root must execute; author did not read/hash all24479sourcefiles, archive/build/upload source, or invokeAWS. Two synthetic tests pass (deterministic fullroundtrip/modes/schema/createonly; mutation/extra/symlink refusal).

Reuses exact prior archived-r3 freeze schema and historical action06fbbf58b6ff48f8887dfb0d9dce9a77 tar algorithm: sorted filepaths incl source manifest, gzip filenameempty/mtime0/level1, PAXtar, originalmode, uid/gid/mtime0 and emptyowner names. Fullsource before/add-time and finalhash verification; fullarchive eachmember SHA/length re-read; file-set exact24479+manifest. Preserve source_derivation/provenance through included manifest/files rather than mutable external links. Createonly fixed source-freezes/output-digest-windowed-r1, nooverwrite orcleanup afterfailedpartial. Frozen statusNOT_BUILT/NOT_QUALIFIED/NOT_DEPLOYED andcampaign_admissionfalse.

Read-only root preflight (enumeratesfiles/validatesmanifest, nofullsourcehash orarchive):
PYTHONDONTWRITEBYTECODE=1 python3 evidence/qualification/output-only-deployment-v2/windowed-source-freezer-v1/freeze_windowed_source.py --root "$PWD"

Root reviewed execution (fullverify+fresharchive, requires49GiBfree):
PYTHONDONTWRITEBYTECODE=1 python3 python/record_command.py --why 'Freeze and fully verify reviewed bounded source closure without build/deployment' -- python3 evidence/qualification/output-only-deployment-v2/windowed-source-freezer-v1/freeze_windowed_source.py --root "$PWD" --prepare

S3 remains a separate root-reviewed upload using existing remote_archive, conditionalPUT/fullGET receipts. NoAWS capability in this script. Mainsource/build/gates untouched.
