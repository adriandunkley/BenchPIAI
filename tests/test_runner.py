from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread
import unittest

from case_io import parse_json
from role_bench import ROOT, review_criteria, stage_result


class RepositoryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.role = parse_json(ROOT / "role-bank.json")
        cls.stages = cls.role["stages"]
        cls.stage_id = cls.stages[0]["id"]

    def invoke(self, script, *args, env=None):
        return subprocess.run([sys.executable, str(ROOT / script), *map(str, args)],
                              capture_output=True, text=True, env=env)

    def test_both_reference_runs_pass(self):
        for script, key in (("role_bench.py", "stages"), ("benchmark.py", "results")):
            result = self.invoke(script, "demo")
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["result_type"], "reference_fixture_check")
            self.assertTrue(report[key])
            self.assertTrue(all(row["status"] == "passed" for row in report[key]))

    def test_workflow_requires_human_review(self):
        stage = self.stages[0]
        candidate = {key: rule["expected"] for key, rule in stage["checks"].items()}
        candidate["work_product"] = stage["baseline"]
        self.assertEqual(stage_result(stage, candidate, {})["status"], "human_review_pending")
        self.assertEqual(stage_result(stage, candidate, dict.fromkeys(review_criteria(stage), True))["status"], "passed")

    def test_candidate_packet_keeps_keys_out(self):
        result = self.invoke("role_bench.py", "packet", "--stage", self.stage_id)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue({"baseline", "checks", "rubric"}.isdisjoint(json.loads(result.stdout)["stages"][0]))

    def exercise_http(self, folder, simulate_failure=False):
        captured = []

        class Endpoint(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                prompt = json.loads(data["messages"][1]["content"])
                captured.append(prompt)
                if simulate_failure and len(captured) == 2:
                    self.send_response(429)
                    self.end_headers()
                    return
                case_id = prompt["stage"]["stage"]
                body = json.dumps({
                    "id": "test-response", "model": "test-model",
                    "choices": [{"message": {"content": json.dumps({"cases": {case_id: {"work_product": "Example."}}})},
                                 "finish_reason": "stop"}],
                }).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        bank = {**self.role, "stages": self.stages[:2]}
        bank_path = folder / "two_stages.json"
        bank_path.write_text(json.dumps(bank), encoding="utf-8")
        output = folder / "output"
        with HTTPServer(("127.0.0.1", 0), Endpoint) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                endpoint = f"http://127.0.0.1:{server.server_port}/v1/chat/completions"
                result = self.invoke("run_model.py", "--endpoint", endpoint, "--model", "test-model",
                                     "--out-dir", output, "--bank", bank_path, "--api-key-env", "LOCAL_TEST_KEY",
                                     env={**os.environ, "LOCAL_TEST_KEY": ""})
            finally:
                server.shutdown()
                thread.join()
        return result, output, captured

    def test_linked_runner_sends_earlier_submission(self):
        with tempfile.TemporaryDirectory() as directory:
            run, output, requests = self.exercise_http(Path(directory))
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(len(requests), 2)
            self.assertEqual(requests[0]["previous_submissions"], [])
            self.assertEqual(requests[1]["previous_submissions"][0]["stage_id"], self.stage_id)
            self.assertNotIn("checks", requests[1]["stage"])
            self.assertEqual(len(parse_json(output / "answers.json")["cases"]), 2)
            self.assertEqual(parse_json(output / "run.json")["run_status"], "complete")

    def test_transport_failure_preserves_completed_work(self):
        with tempfile.TemporaryDirectory() as directory:
            run, output, requests = self.exercise_http(Path(directory), simulate_failure=True)
            self.assertEqual(run.returncode, 2, run.stderr)
            self.assertEqual(len(requests), 2)
            self.assertEqual(list(parse_json(output / "answers.json")["cases"]), [self.stage_id])
            manifest = parse_json(output / "run.json")
            self.assertEqual(manifest["run_status"], "incomplete")
            self.assertEqual(manifest["provider_error"], "Provider returned HTTP 429")
