```diff
 root = Path(root); attempt_id = str(uuid.uuid4())
 from remote_archive import enforce_cache
-timed_call('remote_cache_predispatch', enforce_cache, root, config)
 # 16 GiB raw trace + bounded SQLite audit/index/temp work; stop before a billable dispatch.
-if shutil.disk_usage(root).free < 48 * 1024 ** 3:
-    raise RuntimeError('LOCAL_ARCHIVE_DISK_GUARD: need 48 GiB free before invocation; remote evidence remains intact')
 base = root / ('evidence/sealed-reserve/attempts' if block == 'reserve' else 'evidence/attempts') / block / cell['cell_id'] / attempt_id
-timer = ControllerTimings(base, attempt_id)
+timer = ControllerTimings(base, attempt_id, operation='invoke_including_cache_predispatch_v1')
 with timer.activate():
+    timed_call('remote_cache_predispatch', enforce_cache, root, config)
+    # Existing 48 GiB refusal remains before request creation and dispatch.
+    if shutil.disk_usage(root).free < 48 * 1024 ** 3:
+        raise RuntimeError('LOCAL_ARCHIVE_DISK_GUARD: need 48 GiB free before invocation; remote evidence remains intact')
     request = timed_call('request_prepare', build_request, root, config, block, cell, attempt_id,
                          worker_selection)
```

This is the proposed localized integration diff, not a patch applied to
`python/controller.py`. See `candidate.py` for the executable seam.
