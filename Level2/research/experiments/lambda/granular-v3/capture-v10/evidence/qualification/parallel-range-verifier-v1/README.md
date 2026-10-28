# Parallel ranged full-byte verifier

Read-only S3 candidate. Eight workers,8MiBranges,1MiBstreamtodisk, SDKtotalattempts1; eachrange requestedonce(noInvoke). HEADpinsETag andgenuineVersionIdwhenavailable; everyGETIfMatch plusVersionId,206exactContentRange/length/ETag/version. Orderedcontiguouscompletecoverage andwholeSHA/lengthmustmatchlocalexpected. Reports RANGE_ASSEMBLED_FULL_OBJECT, explicitlynot singleGET. Noexistinguploadprocessinterruption.

Per-rangeexclusivebytes/proofs remain onfailure; failurejson coversrange/assemblyfailures. HEADfailuresalsoemitfailurejson; absenceofproof.jsonalwaysmeansnotverified. Noautomaticcleanup/deletion. Three synthetictestsPASS; noAWS/actualdownload byauthor. Noreserve/confirmation key/path, lexicalsymlinkancestors/traversal rejectedbeforelocalread/clientcreation. Localartifactmustqualification/build; outputfreshdirectchildofthispackage.

Rootcommandafterreview:
PYTHONDONTWRITEBYTECODE=1 python3 evidence/qualification/parallel-range-verifier-v1/verify_ranges.py --root "$PWD" --key EXACT_EXISTING_OBJECT_KEY --local EXACT_LOCAL_ARTIFACT --output "$PWD/evidence/qualification/parallel-range-verifier-v1/fresh-run"

Use --version-id onlygenuineVersionId. WithoutitHEADgenuineversionispinnedautomatically; unversionedobjectsuseIfMatch+fullSHAwithoutclaimingimmutableversion. LocalwholeSHAderivedbeforeSDK; filesnotdeleted. Rootdecidesoldprocesscancellationonlyafterpositiveproof.
