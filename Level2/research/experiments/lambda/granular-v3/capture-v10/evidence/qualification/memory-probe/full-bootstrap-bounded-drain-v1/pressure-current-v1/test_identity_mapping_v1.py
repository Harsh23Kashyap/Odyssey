"""Focused synthetic checks for strict guest-to-outer-VM process mapping."""
import unittest

from audit_pressure_current_v1_independent import (
    EXPECTED_HELPER,
    EXPECTED_HELPER_BYTES,
    derive_host_identity,
)


GUEST = {
    "namespace_pid": 11,
    "host_pid": 11,
    "start_ticks": 6537,
    "nspid_hierarchy": [11],
    "exe": "/opt/granular-telemetry/telemetry-extension",
}


def rows(identity=(1336, 6537, "1336\t11", "/opt/granular-telemetry/telemetry-extension",
                   EXPECTED_HELPER, EXPECTED_HELPER_BYTES)):
    pid, start, nspid, exe, digest, size = identity
    return [
        {
            "sample": index,
            "monotonic_ns": 100 + index,
            "helper": {
                "pid": pid,
                "start_ticks": start,
                "nspid": nspid,
                "exe": exe,
                "exe_sha256": digest,
                "exe_sha256_matches_expected": digest == EXPECTED_HELPER,
                "exe_hash_bytes": size,
                "exe_hash_error": None,
                "status_values": {"VmSize": "39100 kB"},
                "maps_snapshot": {"path": f"pid-{pid}-sample-{index}.maps", "bytes": 32, "truncated": False},
            },
        }
        for index in range(4)
    ]


class IdentityMappingTests(unittest.TestCase):
    def test_stable_host_identity_maps_guest_leaf_and_overlap(self):
        mapped, proof = derive_host_identity(
            rows(), GUEST, EXPECTED_HELPER, EXPECTED_HELPER_BYTES, [100, 101, 102, 103]
        )
        self.assertEqual(proof["status"], "MAPPED_UNIQUE_OUTER_PROCESS")
        self.assertEqual(mapped["host_pid"], 1336)
        self.assertEqual(mapped["nspid_hierarchy"], [1336, 11])
        self.assertEqual(proof["distinct_outer_samples_during_held_put"], 4)

    def test_ambiguous_or_reused_namespace_pid_fails(self):
        mixed = rows()
        mixed[-1]["helper"].update({"pid": 1444, "nspid": "1444\t11"})
        mapped, proof = derive_host_identity(
            mixed, GUEST, EXPECTED_HELPER, EXPECTED_HELPER_BYTES, [100, 101, 102]
        )
        self.assertIsNone(mapped)
        self.assertIn("ambiguous_or_reused_namespace_pid", proof["reason"])

    def test_start_tick_mismatch_fails(self):
        reused = rows()
        reused[2]["helper"]["start_ticks"] = 9999
        mapped, proof = derive_host_identity(
            reused, GUEST, EXPECTED_HELPER, EXPECTED_HELPER_BYTES, [100, 101, 102]
        )
        self.assertIsNone(mapped)
        self.assertIn("host_identity_or_guest_start_tick_mismatch", proof["reason"])

    def test_executable_hash_mismatch_fails(self):
        changed = rows()
        changed[1]["helper"]["exe_sha256"] = "0" * 64
        changed[1]["helper"]["exe_sha256_matches_expected"] = False
        mapped, proof = derive_host_identity(
            changed, GUEST, EXPECTED_HELPER, EXPECTED_HELPER_BYTES, [100, 101, 102]
        )
        self.assertIsNone(mapped)
        self.assertIn("live_executable_identity_mismatch", proof["reason"])

    def test_missing_held_put_sampler_overlap_fails(self):
        mapped, proof = derive_host_identity(
            rows(), GUEST, EXPECTED_HELPER, EXPECTED_HELPER_BYTES, [500, 501, 502]
        )
        self.assertIsNone(mapped)
        self.assertIn("too_few_outer_sampler_rows_during_held_put", proof["reason"])


    def test_over_cap_address_space_fails(self):
        over = rows()
        over[0]["helper"]["status_values"]["VmSize"] = "40961 kB"
        mapped, proof = derive_host_identity(
            over, GUEST, EXPECTED_HELPER, EXPECTED_HELPER_BYTES, [100, 101, 102]
        )
        self.assertIsNone(mapped)
        self.assertIn("missing_or_over_cap_vmsize", proof["reason"])

    def test_missing_maps_witness_fails(self):
        missing = rows()
        for row in missing:
            row["helper"].pop("maps_snapshot")
        mapped, proof = derive_host_identity(
            missing, GUEST, EXPECTED_HELPER, EXPECTED_HELPER_BYTES, [100, 101, 102]
        )
        self.assertIsNone(mapped)
        self.assertIn("no_maps_snapshot_for_target", proof["reason"])


if __name__ == "__main__":
    unittest.main()
