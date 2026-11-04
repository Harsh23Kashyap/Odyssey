import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

SCRIPT=Path(__file__).with_name("prepare_control_v4.py")
spec=importlib.util.spec_from_file_location("prepare_control_v4",SCRIPT)
prep=importlib.util.module_from_spec(spec);spec.loader.exec_module(prep)

class ControlV4GeneratorTests(unittest.TestCase):
    def test_final_part_union_normalizes_only_legacy_file_kind_alias(self):
        legacy={"path":"evidence/actions/x.json","bytes":3,"sha256":"a"*64,"dev":34,"inode":1,"mode":420,"mtime_ns":2,"ctime_ns":3,"nlink":1,"kind":"file"}
        current=dict(legacy,kind="regular")
        a={legacy["path"]:legacy};b={legacy["path"]:current}
        prep._merge_control_parts(a,b)
        self.assertEqual(a[legacy["path"]],legacy);self.assertEqual(b,{})
        changed=dict(current,sha256="b"*64);b={legacy["path"]:changed}
        with self.assertRaisesRegex(prep.Refusal,"CONTROL_PART_DUPLICATE_IDENTITY_CONFLICT"):
            prep._merge_control_parts(a,b)

    def test_index_uses_raw_manifest_hash_and_exact_part_totals(self):
        docs={};rows={}
        for letter,part_id,path in (("a","candidate-v2-control-metadata-part-a","a.json"),
                                   ("b","candidate-v2-control-metadata-part-b","b.json")):
            row={"path":path,"bytes":2,"sha256":letter*64,"dev":34,"inode":1,
                 "mode":420,"mtime_ns":2,"ctime_ns":3,"nlink":1,"kind":"regular"}
            rows[letter]=[row]
            docs[letter]={"shard_id":part_id,"row_count":1,"raw_bytes":2,
                          "rows_sha256":prep.rows_hash([row])}
        index=prep.build_index(docs,rows,"0"*32)
        self.assertEqual(index["total_file_count"],2)
        self.assertEqual(index["total_source_bytes"],4)
        projected=sorted([{"path":r["path"],"bytes":r["bytes"],"sha256":r["sha256"]} for r in rows["a"]+rows["b"]],key=lambda x:x["path"])
        self.assertEqual(index["total_rows_sha256"],prep.rows_hash(projected))
        for part in index["parts"]:
            letter="a" if part["part_id"].endswith("-a") else "b"
            raw=(json.dumps(docs[letter],sort_keys=True,indent=2,allow_nan=False)+"\n").encode()
            import hashlib
            self.assertEqual(part["manifest_sha256"],hashlib.sha256(raw).hexdigest())

    def test_predecessor_rows_preserve_legacy_file_kind_except_device(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);old_root=prep.ROOT
            try:
                prep.ROOT=root
                old_rows=[]
                for i in range(433):
                    rel=f"member-{i:03d}.bin"; (root/rel).write_bytes(bytes([i%256]))
                    row=prep.file_row(rel);row["kind"]="file";row["dev"]=16777231;old_rows.append(row)
                current=prep._verify_predecessor_rows({"rows":old_rows})
                self.assertEqual(len(current),433)
                self.assertTrue(all(row["kind"]=="file" and row["dev"]==16777234 for row in current))
            finally:
                prep.ROOT=old_root

    def test_archive_descriptor_refs_accept_native_q6_shape_and_stream_shape(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);old_root=prep.ROOT
            try:
                prep.ROOT=root
                refs={}
                names=("archive.bin","proof.json","receipt.json","inventory.json","review.json","restore.json","done.json","intent.json","reclaim-review.json")
                for name in names:
                    data=name.encode();(root/name).write_bytes(data)
                    refs[name]={"path":name,"bytes":len(data),"sha256":__import__("hashlib").sha256(data).hexdigest()}
                native={"archive_file":refs["archive.bin"],"remote_proof":refs["proof.json"],"receipt":refs["receipt.json"]}
                streamed={"source_inventory":refs["inventory.json"],"root_review":refs["review.json"],"remote_proof":refs["proof.json"],"restore_map":refs["restore.json"],"offload_receipt":refs["done.json"],"offload_intent":refs["intent.json"],"offload_review":refs["reclaim-review.json"]}
                rows={};prep._add_archive_descriptor_refs(rows,native);prep._add_archive_descriptor_refs(rows,streamed)
                self.assertEqual(set(rows),set(names))
            finally:
                prep.ROOT=old_root

    def test_actual_q6_and_onwarm_descriptors_have_all_references_in_rows(self):
        assembler=prep._load_module();descriptors=assembler._raw_archives(prep.ROOT)
        by_id={row["archive_id"]:row for row in descriptors}
        for archive_id in ("q6-actual-bootstrap-run003","on-warm20-run007"):
            descriptor=by_id[archive_id];rows={};prep._add_archive_descriptor_refs(rows,descriptor)
            for key,ref in descriptor.items():
                if isinstance(ref,dict) and isinstance(ref.get("path"),str) and isinstance(ref.get("bytes"),int) and isinstance(ref.get("sha256"),str):
                    self.assertIn(ref["path"],rows,key)
        on=by_id["on-warm20-run007"]
        for key in ("restore_map","offload_receipt","offload_intent","offload_review"):
            self.assertIn(key,on)

    def test_stable_private_file_row_and_reserved_or_symlink_refusal(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);prep.ROOT=root
            file=root/"item.bin";file.write_bytes(b"fixture")
            row=prep.file_row("item.bin")
            self.assertEqual((row["bytes"],row["dev"],row["nlink"]),(7,file.stat().st_dev,1))
            with self.assertRaises(prep.Refusal):prep.file_row("sealed-reserve/item.bin")
            outside=root/"outside";outside.write_bytes(b"x")
            (root/"linked").symlink_to(outside)
            with self.assertRaises(prep.Refusal):prep.file_row("linked")

    def test_output_directory_rejects_symlinked_ancestor_before_write(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            parent=root/"evidence/qualification";parent.mkdir(parents=True)
            outside=root/"outside";outside.mkdir()
            (parent/"filesystem-device-rebind-v1").symlink_to(outside,target_is_directory=True)
            with self.assertRaisesRegex(prep.Refusal,"OUTPUT_PARENT_SYMLINK_OR_ESCAPE"):
                prep.create_fixed_output_dir(root,"evidence/qualification/filesystem-device-rebind-v1/control-closure-v4")
            self.assertEqual(list(outside.iterdir()),[])

    def test_existing_private_staging_directory_reuse_requires_only_immutable_history(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);target=root/"evidence/qualification/filesystem-device-rebind-v1/control-closure-v4"
            (target/"draft-history").mkdir(parents=True);target.chmod(0o700);old_root=prep.ROOT
            try:
                prep.ROOT=root
                self.assertEqual(prep.create_fixed_output_dir(root,"evidence/qualification/filesystem-device-rebind-v1/control-closure-v4"),target.resolve())
                (target/"manifest-part-a.json").write_text("{}")
                with self.assertRaisesRegex(prep.Refusal,"CONTROL_DIRECTORY_ALREADY_EXISTS_OR_UNSAFE"):
                    prep.create_fixed_output_dir(root,"evidence/qualification/filesystem-device-rebind-v1/control-closure-v4")
            finally:
                prep.ROOT=old_root

    def test_existing_staging_directory_rejects_symlinked_history(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);target=root/"evidence/qualification/filesystem-device-rebind-v1/control-closure-v4"
            target.mkdir(parents=True);target.chmod(0o700);outside=root/"outside";outside.mkdir()
            (target/"draft-history").symlink_to(outside,target_is_directory=True)
            with self.assertRaisesRegex(prep.Refusal,"CONTROL_DIRECTORY_ALREADY_EXISTS_OR_UNSAFE"):
                prep.create_fixed_output_dir(root,"evidence/qualification/filesystem-device-rebind-v1/control-closure-v4")

    def test_duplicate_paths_require_identical_identity(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);old_root=prep.ROOT
            try:
                prep.ROOT=root
                file=root/"item.bin";file.write_bytes(b"fixture")
                rows={};prep._add(rows,"item.bin")
                prep._add(rows,"item.bin")
                self.assertEqual(len(rows),1)
                legacy=dict(rows["item.bin"],kind="file")
                rows["item.bin"]=legacy
                prep._add_ref(rows,{"path":"item.bin","bytes":legacy["bytes"],"sha256":legacy["sha256"]})
                self.assertEqual(rows["item.bin"],legacy)
                original=prep.file_row
                prep.file_row=lambda rel:{**original(rel),"sha256":"0"*64}
                try:
                    with self.assertRaises(prep.Refusal):prep._add(rows,"item.bin")
                finally:prep.file_row=original
            finally:prep.ROOT=old_root

if __name__=="__main__":unittest.main()
