from pathlib import Path
import importlib.util
import unittest
import tempfile
import json

HERE=Path(__file__).resolve().parent
SPEC=importlib.util.spec_from_file_location("serial_driver",HERE/"driver.py")
driver=importlib.util.module_from_spec(SPEC)
import sys
sys.modules[SPEC.name]=driver
SPEC.loader.exec_module(driver)

class FakeOps:
 def __init__(self,fail=None):self.fail=fail;self.calls=[]
 def record_step(self,stage,job):
  item=(job["scenario_id"],stage);self.calls.append(item)
  if self.fail==item:raise RuntimeError("injected fake step failure")
  return {"stage":stage}

class SerialDriverTests(unittest.TestCase):
 def test_serial_six_jobs_run_all_required_stages_in_order(self):
  ops=FakeOps();events=[]
  jobs=[{"scenario_id":name} for name in driver.JOBS]
  result=driver.execute_jobs(jobs,ops,events.append,stages=driver.LOCAL_CAPTURE_STEPS,
                             success_status="LOCAL_CAPTURE_PASSED_ARCHIVE_PENDING",
                             overall_status="LOCAL_CAPTURE_PASSED_ARCHIVE_PENDING",archive_complete=False)
  self.assertEqual(result["status"],"LOCAL_CAPTURE_PASSED_ARCHIVE_PENDING")
  self.assertFalse(result["archive_complete"])
  self.assertEqual([name for name,stage in ops.calls if stage=="preflight"],list(driver.JOBS))
  for job in driver.JOBS:
   self.assertEqual([stage for scenario,stage in ops.calls if scenario==job],list(driver.LOCAL_CAPTURE_STEPS))
  self.assertFalse(any(stage in {"archive","verify_archive","reclaim","verify_reclaim"} for _,stage in ops.calls))
  self.assertTrue(all(row["status"]=="LOCAL_CAPTURE_PASSED_ARCHIVE_PENDING" and not row["archive_complete"]
                      for row in result["results"]))
  self.assertFalse(result["retry"]);self.assertFalse(result["main_admission"])
  self.assertEqual(sum(e["event"]=="JOB_COMPLETED" for e in events),6)

 def test_first_error_stops_remaining_steps_and_jobs_without_retry(self):
  fail=("off-fresh1","assess");ops=FakeOps(fail=fail);events=[]
  result=driver.execute_jobs([{"scenario_id":name} for name in driver.JOBS],ops,events.append,
                             stages=driver.LOCAL_CAPTURE_STEPS,
                             success_status="LOCAL_CAPTURE_PASSED_ARCHIVE_PENDING",
                             overall_status="LOCAL_CAPTURE_PASSED_ARCHIVE_PENDING",archive_complete=False)
  self.assertEqual(result["status"],"STOPPED_FIRST_ERROR")
  self.assertEqual(len(result["results"]),3)
  self.assertEqual(ops.calls[-1],fail)
  self.assertFalse(any(name in driver.JOBS[3:] for name,stage in ops.calls))
  self.assertFalse(result["retry"]);self.assertTrue(result["remaining_jobs_not_started"])
  stop=[e for e in events if e["event"]=="JOB_STOPPED_FIRST_ERROR"]
  self.assertEqual(len(stop),1);self.assertFalse(stop[0]["retry"])

 def test_preflight_failure_stops_before_any_prepare_or_retry(self):
  ops=FakeOps(fail=("on-fresh1","preflight"));events=[]
  result=driver.execute_jobs([{"scenario_id":name} for name in driver.JOBS],ops,events.append,
                             stages=driver.LOCAL_CAPTURE_STEPS,
                             success_status="LOCAL_CAPTURE_PASSED_ARCHIVE_PENDING",
                             overall_status="LOCAL_CAPTURE_PASSED_ARCHIVE_PENDING",archive_complete=False)
  self.assertEqual(result["status"],"STOPPED_FIRST_ERROR")
  self.assertEqual(ops.calls,[("on-fresh1","preflight")])
  self.assertEqual(len(result["results"]),1)

 def test_all_six_scenarios_have_explicit_one_round_fresh_contracts(self):
  for scenario in driver.JOBS:
   contract=driver.scenario_contract(scenario)
   self.assertEqual(contract["expected_rounds"],1)
   self.assertEqual(contract["fresh_process"],not scenario.startswith("failure-"))
   self.assertEqual(contract["trace_mode"],"off" if scenario.startswith("off-") else "on")
   self.assertEqual(contract["fault_case"],
                    scenario.removeprefix("failure-") if scenario.startswith("failure-") else None)

 def test_terminal_receipts_require_success_and_matching_zero_exit_codes(self):
  copy={"results_copy_status":"COPIED","copy_exit_code":0,"guest_exit_code":0,"container_exit_code":0}
  guest={"status":"GUEST_RUN_SUCCEEDED","guest_exit_code":0,"container_exit_code":0,"main_admission":False}
  driver.verify_terminal_receipts(copy,guest,0,0)
  with self.assertRaisesRegex(driver.DriverError,"GUEST_TERMINAL_EXIT_CODE_MISMATCH"):
   driver.verify_terminal_receipts(copy,{**guest,"status":"GUEST_RUN_FAILED"},0,0)
  with self.assertRaisesRegex(driver.DriverError,"OUTPUT_COPY_EXIT_CODE_MISMATCH"):
   driver.verify_terminal_receipts({**copy,"container_exit_code":1},guest,0,0)

 def test_guard_receipts_pin_floor_poll_and_timeout(self):
  storage={"status":"PROCESS_EXITED","process_exit_code":0,"floor_bytes":driver.FLOOR_BYTES,
           "start_headroom_bytes":driver.START_HEADROOM_BYTES,"stop_headroom_bytes":driver.STOP_HEADROOM_BYTES,
           "poll_ms":driver.POLL_MS,"storage_cancelled":False}
  host={"status":"PROCESS_EXITED","process_exit_code":0,"process_reaped":True,
        "max_seconds":driver.VM_GUARD_SECONDS}
  driver.verify_guard_receipts(storage,host)
  with self.assertRaisesRegex(driver.DriverError,"STORAGE_GUARD_TERMINAL_OR_POLICY"):
   driver.verify_guard_receipts({**storage,"poll_ms":500},host)
  with self.assertRaisesRegex(driver.DriverError,"VM_GUARD_TERMINAL_OR_POLICY"):
   driver.verify_guard_receipts(storage,{**host,"max_seconds":1801})

 def test_root_approval_must_bind_plan_and_driver_before_real_ops(self):
  from unittest.mock import patch
  plan={"status":"SOURCE_ONLY_LOCAL_CAPTURE_PLAN_ROOT_REVIEW_REQUIRED",
        "execution_mode":driver.EXECUTION_MODE,"jobs":[{"scenario_id":x} for x in driver.JOBS]}
  with tempfile.TemporaryDirectory() as temp:
   approval=Path(temp)/"approval.json"
   approval.write_text(json.dumps({"status":"WRONG"}))
   with self.assertRaisesRegex(driver.DriverError,"ROOT_APPROVAL_BINDING"):
    driver.verify_root_approval(Path.cwd(),Path(__file__),plan,approval)

if __name__=="__main__":unittest.main()
