import importlib.util
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen


RUNNER = Path(__file__).with_name("al2023_output_fixture_runner.py")
SPEC = importlib.util.spec_from_file_location("output_fixture_runner", RUNNER)
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)


class RuntimeNextGateTests(unittest.TestCase):
    def test_each_runtime_next_waits_for_matching_invoke_release(self):
        cases = [
            {"request_id": "r1", "request": {"attempt_id": "a1"}},
            {"request_id": "r2", "request": {"attempt_id": "a2"}},
        ]
        state = runner.MultiRuntimeState(cases)
        server = ThreadingHTTPServer(("127.0.0.1", 0), runner.runtime_handler(state, None))
        server.daemon_threads = True
        serving = threading.Thread(target=server.serve_forever, daemon=True)
        serving.start()
        results = {}

        def poll(label):
            with urlopen(f"http://127.0.0.1:{server.server_port}/2018-06-01/runtime/invocation/next", timeout=5) as r:
                results[label] = (r.status, r.headers["Lambda-Runtime-Aws-Request-Id"], r.read())

        try:
            first = threading.Thread(target=poll, args=("first",), daemon=True)
            first.start()
            deadline = time.monotonic() + 2
            while state.next_count != 1 and time.monotonic() < deadline:
                time.sleep(0.005)
            self.assertEqual(state.next_count, 1)
            time.sleep(0.05)
            self.assertTrue(first.is_alive(), "runtime poll escaped before matching invoke release")
            self.assertNotIn("first", results)
            state.release_events["r1"].set()
            first.join(2)
            self.assertFalse(first.is_alive())
            self.assertEqual(results["first"][:2], (200, "r1"))

            second = threading.Thread(target=poll, args=("second",), daemon=True)
            second.start()
            deadline = time.monotonic() + 2
            while state.next_count != 2 and time.monotonic() < deadline:
                time.sleep(0.005)
            self.assertEqual(state.next_count, 2)
            time.sleep(0.05)
            self.assertTrue(second.is_alive(), "next request escaped before its own invoke release")
            self.assertNotIn("second", results)
            state.release_events["r2"].set()
            second.join(2)
            self.assertFalse(second.is_alive())
            self.assertEqual(results["second"][:2], (200, "r2"))
        finally:
            server.shutdown()
            server.server_close()
            serving.join(2)


if __name__ == "__main__":
    unittest.main()
