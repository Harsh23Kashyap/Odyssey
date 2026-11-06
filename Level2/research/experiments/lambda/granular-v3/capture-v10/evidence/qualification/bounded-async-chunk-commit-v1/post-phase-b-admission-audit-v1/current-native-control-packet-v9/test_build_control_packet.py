#!/usr/bin/env python3
"""Synthetic offline tests for the bounded deterministic v9 packet builder."""
from __future__ import annotations
import importlib.util
import pathlib
import tempfile
import unittest

script=pathlib.Path(__file__).with_name("build_control_packet.py")
spec=importlib.util.spec_from_file_location("control_packet_v9_builder",script)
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


if __name__=="__main__": unittest.main()
