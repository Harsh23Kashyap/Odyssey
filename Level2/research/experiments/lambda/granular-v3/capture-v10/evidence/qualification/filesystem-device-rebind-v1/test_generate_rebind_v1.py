import hashlib, importlib.util, os, pathlib, stat, tempfile, unittest
HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("device_rebind", HERE / "generate_rebind_v1.py")
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)

class DeviceRebindTests(unittest.TestCase):
    def row_for(self, root, rel):
        p = root / rel
        s = p.stat()
        return {"path": rel, "bytes": s.st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                "mode": stat.S_IMODE(s.st_mode), "dev": mod.OLD_DEV, "inode": s.st_ino,
                "mtime_ns": s.st_mtime_ns, "ctime_ns": s.st_ctime_ns, "nlink": s.st_nlink, "kind": "regular"}

    def test_only_device_field_is_rederived(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp); p = root / "a"; p.write_bytes(b"fixed")
            before = self.row_for(root, "a")
            after = mod.rebind_row(before, root, p.stat().st_dev)
            self.assertEqual(after["dev"], p.stat().st_dev)
            self.assertEqual({k:v for k,v in after.items() if k!="dev"}, {k:v for k,v in before.items() if k!="dev"})

    def test_rejects_hash_or_stat_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp); p=root/"a"; p.write_bytes(b"before")
            row=self.row_for(root,"a"); p.write_bytes(b"changed")
            with self.assertRaisesRegex(mod.RebindError,"ROW_NONDEVICE_CHANGED|ROW_SHA_OR_LENGTH_CHANGED"):
                mod.rebind_row(row,root,p.stat().st_dev)

    def test_rejects_symlink_ancestor(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp); outside=root/"outside"; outside.mkdir(); (outside/"a").write_bytes(b"x")
            (root/"link").symlink_to(outside, target_is_directory=True)
            row={"path":"link/a","bytes":1,"sha256":hashlib.sha256(b"x").hexdigest(),"mode":0o644,
                 "dev":mod.OLD_DEV,"inode":(outside/"a").stat().st_ino,"mtime_ns":(outside/"a").stat().st_mtime_ns}
            with self.assertRaisesRegex(mod.RebindError,"SYMLINK_ANCESTOR"):
                mod.rebind_row(row,root,(outside/"a").stat().st_dev)

    def test_rejects_hardlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp); p=root/"a"; p.write_bytes(b"x"); os.link(p,root/"b")
            row=self.row_for(root,"a")
            with self.assertRaisesRegex(mod.RebindError,"ROW_HARDLINK"):
                mod.rebind_row(row,root,p.stat().st_dev)


    def test_rejects_symlink_output_ancestor(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp); real = base / "real"; real.mkdir()
            link = base / "link"; link.symlink_to(real, target_is_directory=True)
            prior = mod.OUT; mod.OUT = base
            try:
                with self.assertRaisesRegex(mod.RebindError, "OUTPUT_PARENT_SYMLINK_OR_NOT_DIRECTORY"):
                    mod.ensure_output_parent(base / "link" / "candidate.json")
            finally:
                mod.OUT = prior

    def test_rejects_reserved_output_component(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp); prior = mod.OUT; mod.OUT = base
            try:
                with self.assertRaisesRegex(mod.RebindError, "OUTPUT_RESERVED_COMPONENT"):
                    mod.ensure_output_parent(base / "sealed-reserve" / "candidate.json")
            finally:
                mod.OUT = prior

    def test_root_rebind_keeps_nondevice_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp); s=root.stat()
            old={"path":".","dev":mod.OLD_DEV,"inode":s.st_ino,"mode":stat.S_IMODE(s.st_mode),"mtime_ns":s.st_mtime_ns}
            now=mod.root_identity(root,old,s.st_dev)
            self.assertEqual({k:v for k,v in now.items() if k!="dev"},{k:v for k,v in old.items() if k!="dev"})

if __name__=="__main__": unittest.main()
