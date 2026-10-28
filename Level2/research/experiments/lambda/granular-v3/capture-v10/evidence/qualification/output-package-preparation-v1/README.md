# Offline output package preparation

Pending independent source review. No package has been prepared by this candidate, and no deployment, AWS call, Lambda invocation, active-file change or campaign admission occurs.

Actual read-only inventory found main worker.zip SHA8c5f42192fa57cb3315b9f027ca2a239bd6ae3eaf01c09c0f9ad3b2a2f6a20ea,29,785,729bytes, with exactly one member: bootstrap,86,285,416bytes,SHA b896ea8a8b5aa13edafb8b93de9e26ce07d8bad3373201e6ecd58b1f8fbb8159,Unix executable100755,deflate. The bootstrap member is the main worker ELF. It is not the telemetry launcher. No embedded metadata member exists.

The telemetry layer SHA613d82e995075e5712363269d3f56a577908a34fa0ee6edb7a8dbbe7faa29db7 contains extensions/granular-telemetry (launcher13b78ffc...),granular-telemetry/telemetry-extension(helper197369b9...) and musl-COPYRIGHT.txt(f9bc4423...). The candidate copies this whole zip byte-for-byte; all member names, hashes and Unix modes are checked.

The only worker replacement is bootstrap with the actual new x86_64 ELF86636472bytes SHAbb479bb7f7371d1d66f43f899026e89e4c2cfded760811515bc19c7e43fd822f. ELF class/endian/machine/type are checked. Original zip member metadata, permissions, timestamp, compression type, attributes, comments and extra fields are retained via the original ZipInfo. Contents necessarily change the new member CRC/size/compressed bytes. Main package and layer remain untouched. The new package receives its own SHA and is not assigned the old package identity.

The script verifies the archived-r3 source freeze SHA cc19b6fe4de1382a9128f1cbf022606fc3c707b6a5697b2c187f4e134b6b312f, exact4e7b92ec...source candidate, and the actual source tar bytes/hash b08bb08a... before packaging. Freeze status is preserved as recorded; this does not turn a source freeze into Linux qualification or deployment evidence. Linux qualification is a separate agent task.

After independent review, root may run the following exact offline sequence from the capture root with the pinned Python environment. First command is read-only. Second creates only a fresh directory and its worker.zip, unchanged telemetry-layer.zip and package-proof.json. Existing output is refused; symlink components and path escapes are refused. Both zip CRC/member/ELF bytes and all inputs are verified again before proof publication.

```text
python evidence/qualification/output-package-preparation-v1/prepare_package.py --root <absolute capture root> --output evidence/build/output-role-package-r3/prepared-r1
python evidence/qualification/output-package-preparation-v1/prepare_package.py --root <absolute capture root> --output evidence/build/output-role-package-r3/prepared-r1 --apply
```

Use an ordinary recorded engineering action for these local commands. This is packaging only, with no resource allocation or gate issuance. Root must review the resulting exact proof and separate Linux qualification before any output-role deployment decision.

Reviewed destination hardening restricts new output to a direct child of evidence/build/output-role-package-r3, before any source read or directory creation. Isolated zip fixtures passed2tests receipt3988ca5ddbe242829f47256cc14fd3e9: replacement bytes, executable mode, all member metadata/archive comment/layer bytes, repeat determinism, existing output refusal and active/nested/escape destinations refused. Actual root input preflight/application remain unexecuted by this author. Original1c97 source retained in hash-keyed history.
