#!/usr/bin/env python3
"""Synthetic offline tests for the bounded deterministic v10 packet builder."""
from __future__ import annotations
import importlib.util
import pathlib
import tempfile
import unittest

script=pathlib.Path(__file__).with_name("build_scope_packet_v10.py")
spec=importlib.util.spec_from_file_location("scope_packet_v10_builder",script)
builder=importlib.util.module_from_spec(spec)
assert spec is not None and spec.loader is not None
spec.loader.exec_module(builder)


class PacketBuilderTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=pathlib.Path(self.temp.name).resolve()
        (self.root/"fixture").mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def test_deterministic_archive_and_all_members_audit(self):
        (self.root/"fixture"/"a.txt").write_bytes(b"alpha\n")
        (self.root/"fixture"/"b.bin").write_bytes(b"\x00binary\xff")
        names=["fixture/a.txt","fixture/b.bin"]
        rows,stamps=builder.collect_rows(self.root,names,1024)
        manifest=builder.make_manifest(rows,"fixture")
        a=builder.make_archive(self.root,rows,stamps,manifest)
        b=builder.make_archive(self.root,rows,stamps,manifest)
        self.assertEqual(a,b)
        audit=builder.verify_archive(a,rows,manifest,1024)
        self.assertEqual(audit["status"],"ALL_MEMBERS_VERIFIED")
        self.assertEqual(audit["member_count"],3)

    def test_rejects_traversal_reserved_and_symlink_paths(self):
        for name in ("../escape","fixture/../../escape","fixture/reserve/file","fixture/sealed-reserve/file"):
            with self.subTest(name=name),self.assertRaises(ValueError):
                builder.safe_regular(self.root,name)
        link=self.root/"fixture"/"link"
        link.symlink_to(self.root/"fixture"/"target")
        with self.assertRaisesRegex(ValueError,"SYMLINK_MEMBER_PATH"):
            builder.safe_regular(self.root,"fixture/link")

    def test_rejects_raw_cap_and_duplicate_list(self):
        (self.root/"fixture"/"large").write_bytes(b"012345")
        with self.assertRaisesRegex(ValueError,"RAW_PACKET_CAP_EXCEEDED"):
            builder.collect_rows(self.root,["fixture/large"],5)
        with self.assertRaisesRegex(ValueError,"FIXED_MEMBER_LIST_ORDER_OR_DUPLICATE"):
            builder.collect_rows(self.root,["fixture/x","fixture/x"],100)

    def test_rejects_source_drift_after_inventory(self):
        path=self.root/"fixture"/"stable"
        path.write_bytes(b"before")
        rows,stamps=builder.collect_rows(self.root,["fixture/stable"],100)
        path.write_bytes(b"after!!")
        manifest=builder.make_manifest(rows,"fixture")
        with self.assertRaisesRegex(ValueError,"SOURCE_CHANGED_BEFORE_ARCHIVE"):
            builder.make_archive(self.root,rows,stamps,manifest)



class ScopeBindingTests(unittest.TestCase):
    def setUp(self):
        self.root=builder.ROOT
        self.plan=__import__("json").loads((builder.HERE/"packet-plan-v10.json").read_bytes())
    def test_actual_v5_acceptance_and_v9_readback_bind(self):
        result=builder.validate_scope_bindings(self.root,self.plan)
        self.assertEqual(result["status"],"V10_SCOPE_BINDINGS_VERIFIED")
        self.assertEqual(result["source_refs_verified"],7)
        self.assertTrue(result["v9_remote_packet_verified"])
    def test_tampered_v5_pin_refuses(self):
        plan=__import__("copy").deepcopy(self.plan)
        plan["scope_bindings"]["accepted_v5_files"]["meeting-example-v5.json"]["sha256"]="0"*64
        with self.assertRaisesRegex(ValueError,"ACCEPTED_V5_FILE:meeting-example-v5.json:PIN_MISMATCH"):
            builder.validate_scope_bindings(self.root,plan)
    def test_tampered_v9_full_readback_pin_refuses(self):
        plan=__import__("copy").deepcopy(self.plan)
        plan["scope_bindings"]["v9_full_readback"]["sha256"]="0"*64
        with self.assertRaisesRegex(ValueError,"V9_FULL_READBACK:PIN_MISMATCH"):
            builder.validate_scope_bindings(self.root,plan)


if __name__=="__main__": unittest.main()
