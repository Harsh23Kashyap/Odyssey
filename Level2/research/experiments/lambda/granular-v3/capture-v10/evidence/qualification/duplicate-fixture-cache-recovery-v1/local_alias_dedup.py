"""Remove duplicate aliases only; every unique byte-and-mode body stays local."""
import json
from pathlib import Path
import sys
import dedup

ROOT, HERE = dedup.ROOT, dedup.HERE
PIN = "a18f08597ec16f35a9c85f3b86c949a0ffc6256a31f53ed823f69cf349fbb65c"


def main():
    if dedup.sha_file(HERE / "plan.json") != PIN:
        raise ValueError("PLAN_IDENTITY")
    plan = json.loads((HERE / "plan.json").read_text())
    review = json.loads((HERE / "local-root-review.json").read_text())
    if review != {"status": "ROOT_REVIEWED_LOCAL_DUPLICATE_ALIASES_ONLY", "source_plan_sha256": PIN,
                  "every_unique_body_and_mode_retained_locally": True, "remote_archive_status": "PENDING_AUTHENTICATION"}:
        raise ValueError("LOCAL_REVIEW_REQUIRED")
    if (HERE / "local-unlink-intent.json").exists() or (HERE / "local-result.json").exists():
        raise ValueError("EXPLICIT_RECONCILIATION_REQUIRED")
    with dedup.campaign_lock(ROOT):
        for group in plan["groups"]:
            for row in [group["retained"], *group["aliases"]]:
                if dedup.source_ref(ROOT / row["path"]) != row:
                    raise ValueError("SOURCE_DRIFT")
            if any((row["sha256"], row["mode"], row["bytes"]) !=
                   (group["retained"]["sha256"], group["retained"]["mode"], group["retained"]["bytes"])
                   for row in group["aliases"]):
                raise ValueError("NOT_EXACT_BYTE_AND_MODE_DUPLICATES")
        dedup.save_new(HERE / "local-unlink-intent.json", {
            "schema": "granular-v3-local-alias-dedup-intent-v1", "campaign_id": plan["campaign_id"],
            "status": "STARTED_BEFORE_UNLINK", "source_plan_sha256": PIN,
            "retained_source_refs": [group["retained"] for group in plan["groups"]],
            "remote_preservation": "PENDING_AUTHENTICATION_NOT_CLAIMED",
            "unique_bodies_evicted": False, "free_before_bytes": dedup.free_bytes()})
        removed = []
        for group in plan["groups"]:
            retained = ROOT / group["retained"]["path"]
            if dedup.source_ref(retained) != group["retained"]:
                raise ValueError("RETAINED_SOURCE_DRIFT")
            for row in group["aliases"]:
                target = ROOT / row["path"]
                if dedup.source_ref(target) != row:
                    raise ValueError("ALIAS_DRIFT")
                target.unlink()
                removed.append(row["path"])
            if dedup.source_ref(retained) != group["retained"]:
                raise ValueError("RETAINED_SOURCE_CHANGED_AFTER_DEDUP")
        result = {"schema": "granular-v3-local-alias-dedup-result-v1", "campaign_id": plan["campaign_id"],
                  "status": "EXACT_DUPLICATE_ALIASES_REMOVED_ALL_UNIQUE_BODIES_AND_MODES_RETAINED_LOCALLY",
                  "source_plan_sha256": PIN, "removed_paths": removed,
                  "retained_source_refs": [group["retained"] for group in plan["groups"]],
                  "remote_preservation": "PENDING_AUTHENTICATION_NOT_CLAIMED", "unique_bodies_evicted": False,
                  "free_after_bytes": dedup.free_bytes(), "free_floor_bytes": 48 * 1024**3,
                  "restoration": "Copy the matching retained file from plan.json to the requested alias, verify SHA256 and byte count, then restore mode and mtime. Do not hardlink mutable fixture destinations.",
                  "lambda_invoked": False, "reserve_access": False}
        dedup.save_new(HERE / "local-result.json", result)
        print(json.dumps({key: result[key] for key in ("status", "free_after_bytes", "free_floor_bytes", "unique_bodies_evicted")}))


if __name__ == "__main__":
    main()
