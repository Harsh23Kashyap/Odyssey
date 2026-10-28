# Fixed two inactive VM archives, resumable content-addressed chunks

Only output-03/04 exact local archive SHA/size constants; old single-PUT uploader remains unchanged. Default preflight hashes those files only and makes no AWS calls. Author ran only two synthetic tests; no actual hashing/upload/deletion.

Root command after review: PYTHONDONTWRITEBYTECODE=1 python3 evidence/qualification/local-vm-chunk-archive-v1/archive_chunks.py --execute

Explicit Edinburgh profile/account/user/region; S3 SDKtotalattempts1. Four workers,8MiB maximum perpart buffer, no multipart upload. Each part uses SHAcontentkey, ChecksumSHA256 and IfNoneMatch*. A412 or concrete connection/readtimeout ambiguity is reconciled by HEAD SHA256 FULL_OBJECT pluslength. Only verified404 absence permits second conditionalPUT; max2 perpart. DefinitePUTfailure fails, no blindoverwrite. Resume HEADverifies everypart rather thantrustinglocalreceipt. Perpart receipts atomic; priorreceiptbytes retained hash-namedhistory beforeoverwrite. Partialfailure preserved; no localdeletion.

Index records ordered contiguous offsets/lengths/SHAs/ETag/version for allparts. Its exact canonical localbytes are uploaded underSHAindexkey and HEADserviceFULLSHAverified. Typed CHUNKED_ARCHIVE_PARTS_AND_INDEX_SERVICE_SHA256_VERIFIED receipt explicitly says remote wholearchiveSHA NOTverified and independentdownloadfalse. OriginalwholelocalSHA/size pinnedbefore/after/indexreceipt. Reconstruct by downloadingeachpart, verifySHA/length, concatenateordered, verifyoriginalarchiveSHA/size beforedecompression. Neither HEADnorpartchecksumpretends tobe remote singlearchiveFULL_OBJECTproof.

Actual root outcome: action 9a492f3a2e1c40148a1a167de64a68ec succeeded for 71 and 69 parts. Its original local files were subsequently evicted only after mixed-proof preflight d83b37aa6c7b4140ab66b60a6f635ac9 and successful eviction fbb6ca764c8b4dcc9407cd75b7642743. Default uploader preflight now refuses because those redundant local files are absent; restore them from the preserved references before any intentional re-upload.
