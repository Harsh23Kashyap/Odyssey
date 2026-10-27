# V17 first-journal directory correction

This separate successor preserves V16's scoped sibling preload fix and the unchanged V15r2 campaign/native/source/build/canonical context, caps and policies. The sole wrapper logic delta creates log_path.parent before the first installed context or journal event. The existing main validation still restricts log paths to the adapter evidence directory and rejects symlink components; scope checks are not relaxed. No permanent search-path additions or other transport changes are made.

V16 remains intact. history/wrapper-v16-v17.diff retains the one-line operational delta. Eight other runtime modules are byte-identical; adapter paths and wrapper pins advance to V17. All templates remain pending. No new baseline, ACK or AWS operation is performed here.

51 tests passed c7b579e5878a4a05bda0a1e028fd914c. Fresh subprocess testing enters actual installed context, emits the first real journal event before any DNS activity, and verifies exact persisted JSON bytes under a previously absent nested directory. The identical fixture with actual unchanged V16 wrapper fails FileNotFoundError as expected. AWS imports are trapped and no sys.modules masking occurs in the subprocess.
