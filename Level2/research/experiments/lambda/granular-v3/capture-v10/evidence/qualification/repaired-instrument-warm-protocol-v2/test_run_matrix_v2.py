import errno
import json
import importlib.util
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

ROOT=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("run_matrix_v2_under_test",ROOT/"run_matrix.py")
run_matrix=importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_matrix)

def stat_line(pid,comm,state="S",ppid=1,pgrp=None,session=None,starttime=100):
    pgrp=pid if pgrp is None else pgrp
    session=pgrp if session is None else session
    tail=[state,str(ppid),str(pgrp),str(session)]+["0"]*15+[str(starttime)]
    return f"{pid} ({comm}) "+" ".join(tail)+"\n"

def put_stat(root,pid,comm,state="S",ppid=1,pgrp=None,session=None,starttime=100):
    path=root/str(pid)
    path.mkdir(parents=True,exist_ok=True)
    (path/"stat").write_text(stat_line(pid,comm,state,ppid,pgrp,session,starttime))

class ProcGroupTests(unittest.TestCase):
    def proc_fixture(self):
        td=tempfile.TemporaryDirectory()
        root=Path(td.name)/"proc"
        root.mkdir()
        (root/"self").mkdir()
        (root/"self/stat").write_text(stat_line(900,"coordinator",pgrp=900,session=900))
        return td,root

    def test_proc_stat_parses_rightmost_parenthesis_and_fields(self):
        row=run_matrix._parse_proc_stat(stat_line(101,"child ) with spaces",pgrp=100,session=100),101)
        self.assertEqual((row["pid"],row["pgrp"],row["session"],row["state"]),(101,100,100,"S"))

    def test_live_group_includes_descendant_and_excludes_zombie_and_reused_group_id(self):
        td,root=self.proc_fixture()
        with td:
            put_stat(root,100,"leader",pgrp=100,session=100)
            put_stat(root,101,"descendant ) unusual",ppid=100,pgrp=100,session=100)
            put_stat(root,102,"zombie",state="Z",ppid=100,pgrp=100,session=100)
            put_stat(root,103,"reused-id-new-session",pgrp=100,session=200)
            put_stat(root,200,"unrelated",pgrp=200,session=200)
            self.assertEqual(run_matrix._live_group(100,root),["100","101"])

    def test_missing_proc_root_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaisesRegex(RuntimeError,"PROC_UNAVAILABLE"):
                run_matrix._live_group(100,Path(td)/"missing")

    def test_malformed_numeric_stat_fails_closed(self):
        td,root=self.proc_fixture()
        with td:
            put_stat(root,100,"leader",pgrp=100,session=100)
            (root/"101").mkdir()
            (root/"101/stat").write_text("not a proc stat\n")
            with self.assertRaisesRegex(RuntimeError,"PARSE_FAILED"):
                run_matrix._live_group(100,root)

    def test_disappearing_pid_is_ignored_as_procfs_enoent_race(self):
        td,root=self.proc_fixture()
        with td:
            put_stat(root,100,"leader",pgrp=100,session=100)
            path=root/"101/stat"
            original=os.open
            def vanishing(file,*args,**kwargs):
                if os.fspath(file)==str(path):
                    raise FileNotFoundError(errno.ENOENT,"process exited")
                return original(file,*args,**kwargs)
            from unittest.mock import patch
            with patch.object(os,"open",vanishing):
                self.assertEqual(run_matrix._live_group(100,root),["100"])

    def test_numeric_proc_capacity_is_bounded(self):
        td,root=self.proc_fixture()
        with td:
            for pid in range(10000,10000+run_matrix.MAX_PROC_ENTRIES+1):
                (root/str(pid)).mkdir()
            with self.assertRaisesRegex(RuntimeError,"ENTRY_LIMIT_EXCEEDED"):
                run_matrix._live_group(100,root)

    def test_oversized_proc_stat_fails_closed(self):
        td,root=self.proc_fixture()
        with td:
            p=root/"100";p.mkdir()
            (p/"stat").write_text("x"*(run_matrix.MAX_PROC_STAT_BYTES+1))
            with self.assertRaisesRegex(RuntimeError,"STAT_TOO_LARGE"):
                run_matrix._live_group(100,root)

    def test_execute_gives_fixture_empty_capture_dir_separate_from_coordinator_logs(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);dummy=root/"dummy_fixture.py";output=root/"scenario-output"
            dummy.write_text("""import argparse,json,pathlib,sys
p=argparse.ArgumentParser()
p.add_argument('--trace-mode');p.add_argument('--rounds',type=int);p.add_argument('--output')
p.add_argument('--fresh-process',action='store_true');p.add_argument('--fault-case')
a=p.parse_args();out=pathlib.Path(a.output)
if out.exists() and any(out.iterdir()):raise SystemExit('fixture output must begin empty')
out.mkdir(parents=True,exist_ok=True)
result={'complete':True,'trace_mode':a.trace_mode,'requested_rounds':a.rounds,
'fresh_process':a.fresh_process,'source_freeze_sha256':"""+repr(run_matrix.EXPECTED_FREEZE)+""",
'build_manifest_sha256':"""+repr(run_matrix.EXPECTED_BUILD)+""",
'helper_sha256':"""+repr(run_matrix.EXPECTED_HELPER)+""",
'launcher_sha256':"""+repr(run_matrix.EXPECTED_LAUNCHER)+"""}
(out/'report.json').write_text(json.dumps(result)+chr(10))
print('dummy stdout')
print('dummy stderr',file=sys.stderr)
""")
            with patch.object(run_matrix,"_live_group",return_value=[]):
                result=run_matrix.execute(base_command=[sys.executable,str(dummy)],
                    output_root=output,scenario_id="on-warm20",timeout=5)
            self.assertEqual(result["status"],"SCENARIO_COMPLETE")
            receipt=json.loads((output/"on-warm20/runner-receipt.json").read_text())
            capture=Path(receipt["capture_path"])
            self.assertEqual(capture,output/"on-warm20/capture")
            self.assertEqual(Path(receipt["command"][receipt["command"].index("--output")+1]),capture)
            self.assertTrue((capture/"report.json").is_file())
            self.assertTrue((output/"on-warm20/stdout.log").is_file())
            self.assertTrue((output/"on-warm20/stderr.log").is_file())
            self.assertEqual(receipt["result"]["trace_mode"],"on")
            self.assertEqual(receipt["result"]["requested_rounds"],20)
            self.assertTrue(receipt["passed"])

    def test_multi_character_state_is_rejected(self):
        raw=stat_line(101,"bad state").replace(" S "," ZZ ",1)
        with self.assertRaisesRegex(ValueError,"invalid /proc process stat"):
            run_matrix._parse_proc_stat(raw,101)

    def test_unreadable_numeric_stat_fails_closed(self):
        td,root=self.proc_fixture()
        with td:
            put_stat(root,100,"leader",pgrp=100,session=100)
            path=root/"101/stat"
            path.parent.mkdir()
            path.write_text(stat_line(101,"hidden",pgrp=100,session=100))
            original=os.open
            def denied(name,*args,**kwargs):
                if os.fspath(name)==str(path):raise PermissionError("fixture denied")
                return original(name,*args,**kwargs)
            from unittest.mock import patch
            with patch.object(os,"open",denied):
                with self.assertRaisesRegex(RuntimeError,"READ_FAILED"):
                    run_matrix._live_group(100,root)

if __name__=="__main__":unittest.main()
